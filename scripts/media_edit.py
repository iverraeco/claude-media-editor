#!/usr/bin/env python3
"""Inspect, cut, and render local media with FFmpeg."""
import argparse
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def run(command):
    result = subprocess.run(command, capture_output=True, text=True, errors="replace")
    if result.returncode:
        details = "\n".join(result.stderr.strip().splitlines()[-14:])
        raise ValueError(f"{command[0]} failed ({result.returncode})\n{details}")
    return result


def local_file(value):
    path = Path(value).expanduser().resolve(strict=True)
    if not path.is_file():
        raise ValueError(f"Expected a local file: {path}")
    return path


def positive_duration(value):
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return None
    return seconds if math.isfinite(seconds) and seconds > 0 else None


def probe(path):
    data = json.loads(run([
        "ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
        "-show_format", "-show_streams", "-of", "json", str(path),
    ]).stdout)
    streams = data.get("streams", [])
    if not any(s["codec_type"] in {"audio", "video"} for s in streams):
        raise ValueError("The input has no audio or video streams.")
    return data


def select_stream(data, kind):
    candidates = [
        stream for stream in data["streams"]
        if stream["codec_type"] == kind
        and not stream.get("disposition", {}).get("attached_pic")
    ]
    return next((s for s in candidates if s.get("disposition", {}).get("default")),
                candidates[0] if candidates else None)


def media_duration(data, stream):
    duration = positive_duration(stream.get("duration")) or positive_duration(
        data.get("format", {}).get("duration")
    )
    if duration is None:
        raise ValueError("FFprobe could not determine the input duration.")
    return duration


def silence_ranges(path, stream, threshold, minimum, duration):
    result = run([
        "ffmpeg", "-hide_banner", "-nostdin", "-v", "info", "-protocol_whitelist",
        "file,pipe", "-i", str(path), "-map", f"0:{stream['index']}",
        "-af", f"asetpts=PTS-STARTPTS,silencedetect=noise={threshold}dB:d={minimum}",
        "-vn", "-sn", "-dn", "-f", "null", "-",
    ])
    start = None
    ranges = []
    for kind, value in re.findall(r"silence_(start|end):\s*([-+\d.eE]+)", result.stderr):
        value = max(0.0, min(float(value), duration))
        if kind == "start":
            start = value
        elif start is not None:
            if value > start:
                ranges.append((start, value))
            start = None
    if start is not None and start < duration:
        ranges.append((start, duration))
    return ranges


def suggested_keeps(silences, duration, padding):
    ranges = []
    cursor = 0.0
    for start, end in silences:
        cut_start = start + padding if start > 0 else 0
        cut_end = end - padding if end < duration - 0.001 else duration
        if cut_end <= cut_start:
            continue
        if cut_start > cursor:
            ranges.append((cursor, cut_start))
        cursor = max(cursor, cut_end)
    if cursor < duration:
        ranges.append((cursor, duration))
    return ranges


def timestamp(value):
    parts = value.split(":")
    if len(parts) > 3 or not all(re.fullmatch(r"\d+(?:\.\d+)?", p) for p in parts):
        raise ValueError(f"Invalid timestamp: {value}. Use seconds or HH:MM:SS.sss.")
    if len(parts) > 1 and (
        any("." in p for p in parts[:-1]) or any(float(p) >= 60 for p in parts[1:])
    ):
        raise ValueError(f"Invalid clock timestamp: {value}")
    seconds = sum(float(p) * 60**i for i, p in enumerate(reversed(parts)))
    if not math.isfinite(seconds):
        raise ValueError(f"Invalid timestamp: {value}")
    return seconds


def select_ranges(args, silences, duration):
    if args.keep:
        ranges = [(timestamp(start), timestamp(end)) for start, end in args.keep]
    elif args.remove_silence:
        ranges = suggested_keeps(silences, duration, args.padding)
        if not ranges:
            raise ValueError("Silence detection would remove the entire input. Use a lower threshold or explicit --keep ranges.")
    else:
        ranges = [(0.0, duration)]

    for start, end in ranges:
        if start >= end or end > duration + 0.001 or start >= duration:
            raise ValueError(f"Invalid keep range {start:g} to {end:g}. Input duration is {duration:.6f} seconds.")
    return [(start, min(end, duration)) for start, end in ranges]


def filter_graph(video, audio, ranges, aspect, normalize, denoise, lufs):
    graph = []
    inputs = []
    for i, (start, end) in enumerate(ranges):
        if video:
            graph.append(
                f"[0:{video['index']}]setpts=PTS-STARTPTS,"
                f"trim=start={start:.9f}:end={end:.9f},setpts=PTS-STARTPTS[v{i}]"
            )
            inputs.append(f"[v{i}]")
        if audio:
            graph.append(
                f"[0:{audio['index']}]asetpts=PTS-STARTPTS,"
                f"atrim=start={start:.9f}:end={end:.9f},asetpts=PTS-STARTPTS,"
                f"apad=whole_dur={end - start:.9f},"
                f"atrim=duration={end - start:.9f}[a{i}]"
            )
            inputs.append(f"[a{i}]")

    outputs = ("[vcat]" if video else "") + ("[acat]" if audio else "")
    graph.append(f"{''.join(inputs)}concat=n={len(ranges)}:v={int(bool(video))}:a={int(bool(audio))}{outputs}")
    if video:
        # Convert anamorphic input to square pixels before computing the center crop.
        filters = ["scale=w='max(2,trunc(iw*sar/2)*2)':h='max(2,trunc(ih/2)*2)'", "setsar=1"]
        if aspect != "source":
            width, height = map(int, aspect.split(":"))
            filters.append(
                f"crop=w='max(2,trunc(min(iw,ih*{width}/{height})/2)*2)':"
                f"h='max(2,trunc(min(ih,iw*{height}/{width})/2)*2)'"
            )
        filters.append("format=yuv420p")
        graph.append(f"[vcat]{','.join(filters)}[vout]")
    if audio:
        filters = []
        if normalize or denoise:
            filters.append("highpass=f=75")
        if denoise:
            filters.append(f"afftdn=nr={denoise}:tn=1")
        if normalize:
            filters.extend([f"loudnorm=I={lufs}:TP=-1.5:LRA=11", "aresample=48000"])
        duration = sum(end - start for start, end in ranges)
        filters.append(f"atrim=duration={duration:.9f}")
        graph.append(f"[acat]{','.join(filters)}[aout]")
    return ";".join(graph)


def render(args, path, video, audio, ranges):
    output = Path(args.output).expanduser().resolve()
    if output.exists():
        raise ValueError(f"Output already exists: {output}")
    extensions = {".mp4"} if video else {".wav", ".mp3"}
    if output.suffix.lower() not in extensions:
        raise ValueError(f"Output extension must be one of: {', '.join(sorted(extensions))}")
    subtitles = local_file(args.subtitles) if args.subtitles else None
    if subtitles and subtitles.suffix.lower() != ".srt":
        raise ValueError("Subtitles must be an SRT file timed to the finished edit.")

    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error",
           "-protocol_whitelist", "file,pipe", "-i", str(path)]
    if subtitles:
        cmd += ["-protocol_whitelist", "file,pipe", "-f", "srt", "-i", str(subtitles)]
    cmd += ["-filter_complex", filter_graph(
        video, audio, ranges, args.aspect, args.normalize, args.denoise, args.lufs,
    ), "-map_metadata", "-1", "-map_chapters", "-1"]
    if video:
        cmd += ["-map", "[vout]", "-c:v", "libx264", "-crf", "20",
                "-preset", "fast", "-fps_mode", "vfr", "-movflags", "+faststart"]
    if audio:
        cmd += ["-map", "[aout]"]
        if video:
            cmd += ["-c:a", "aac", "-b:a", "192k"]
        elif output.suffix.lower() == ".mp3":
            cmd += ["-c:a", "libmp3lame", "-q:a", "2", "-ac", str(min(audio["channels"], 2))]
        else:
            cmd += ["-c:a", "pcm_s24le"]
        if args.normalize:
            cmd += ["-ar", "48000"]
    if subtitles:
        cmd += ["-map", "1:s:0", "-c:s", "mov_text"]

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".media-edit-", dir=output.parent) as folder:
        temporary = Path(folder) / f"render{output.suffix.lower()}"
        run(cmd + ["-y", str(temporary)])
        rendered = probe(temporary)
        expected = {
            kind for kind, stream in (("video", video), ("audio", audio), ("subtitle", subtitles))
            if stream
        }
        actual = {stream["codec_type"] for stream in rendered["streams"]}
        if expected != actual:
            raise ValueError("The render is missing an expected stream. Check the selected time ranges.")
        # Publish atomically and fail if another edit created the destination first.
        output.hardlink_to(temporary)
    return output


def bounded_number(minimum, maximum):
    def parse(value):
        number = float(value)
        if not minimum <= number <= maximum:
            raise argparse.ArgumentTypeError(f"Expected a number from {minimum} to {maximum}.")
        return number
    return parse


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    commands = root.add_subparsers(dest="command", required=True)
    commands.add_parser("probe", help="Print FFprobe stream information as JSON.").add_argument("input")
    analyze = commands.add_parser("analyze", help="Find silence and suggest keep ranges as JSON.")
    analyze.add_argument("--for-video", action="store_true", help="Use the video duration when planning cuts for a video export.")
    video = commands.add_parser("video", help="Render H.264 MP4.")
    voice = commands.add_parser("voice", help="Render cleaned WAV or MP3.")
    for command in (analyze, video, voice):
        command.add_argument("input")
        command.add_argument("--threshold", type=bounded_number(-90, -1), default=-40, help="Silence threshold in dBFS (default: -40).")
        command.add_argument("--min-silence", type=bounded_number(0.05, 60), default=0.6, help="Minimum silence in seconds (default: 0.6).")
        command.add_argument("--padding", type=bounded_number(0, 5), default=0.15, help="Keep this many seconds next to detected speech (default: 0.15).")
    for command in (video, voice):
        command.add_argument("output")
        selection = command.add_mutually_exclusive_group()
        selection.add_argument("--keep", nargs=2, metavar=("START", "END"), action="append", help="Keep a source range. Repeat to join ranges in the order provided.")
        selection.add_argument("--remove-silence", action="store_true", help="Apply the suggested silence cuts.")
        command.add_argument("--normalize", action=argparse.BooleanOptionalAction, default=command is voice, help="Apply a high-pass filter and loudness normalization (on by default for voice).")
        command.add_argument("--denoise", type=bounded_number(0, 30), default=0, metavar="DB", help="Apply FFT noise reduction (default: 0, disabled).")
        command.add_argument("--lufs", type=bounded_number(-30, -10), default=-16, help="Normalization target in LUFS (default: -16).")
        command.set_defaults(aspect="source", subtitles=None)
    video.add_argument("--aspect", choices=["source", "16:9", "9:16", "1:1"], default="source", help="Center crop to the selected aspect ratio.")
    video.add_argument("--subtitles", metavar="FINISHED_EDIT.srt", help="Embed optional selectable captions timed to the finished edit.")
    return root


def main():
    args = parser().parse_args()
    try:
        required = ["ffprobe"] if args.command == "probe" else ["ffprobe", "ffmpeg"]
        for executable in required:
            if shutil.which(executable) is None:
                raise ValueError(f"Install {executable} and make it available on PATH.")
        path = local_file(args.input)
        data = probe(path)
        if args.command == "probe":
            print(json.dumps(data, indent=2))
            return 0

        audio = select_stream(data, "audio")
        video_timeline = args.command == "video" or (args.command == "analyze" and args.for_video)
        video = select_stream(data, "video") if video_timeline else None
        if video_timeline and video is None:
            raise ValueError("Video editing requires a video stream.")
        detect = args.command == "analyze" or args.remove_silence
        if audio is None and (detect or args.command == "voice" or args.normalize or args.denoise):
            raise ValueError("This operation requires an audio stream.")
        duration = media_duration(data, video or audio)
        silences = silence_ranges(path, audio, args.threshold, args.min_silence, duration) if detect else []
        if args.command == "analyze":
            print(json.dumps({
                "duration": duration,
                "silences": silences,
                "suggested_keep": suggested_keeps(silences, duration, args.padding),
            }, indent=2))
        else:
            ranges = select_ranges(args, silences, duration)
            output = render(args, path, video, audio, ranges)
            print(json.dumps({
                "output": str(output),
                "kept_ranges": ranges,
                "planned_duration": round(sum(end - start for start, end in ranges), 6),
            }, indent=2))
        return 0
    except (OSError, ValueError, RuntimeError) as error:
        print(f"media-edit: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
