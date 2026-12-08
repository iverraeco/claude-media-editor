"""Integration checks with generated media and real FFmpeg exports."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

EDITOR = Path(__file__).resolve().parents[1] / "scripts" / "media_edit.py"


class MediaEditingTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.folder = Path(directory.name)
        self.source = self.folder / "voice and video.mp4"
        subprocess.run([
            "ffmpeg", "-hide_banner", "-nostdin", "-v", "error",
            "-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25:duration=4",
            "-f", "lavfi", "-i",
            "aevalsrc=0.25*sin(2*PI*440*t)*not(between(t\\,1\\,2)):s=48000:d=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac",
            "-threads", "2", str(self.source),
        ], check=True, capture_output=True)

    def edit(self, *args, check=True):
        return subprocess.run(
            [sys.executable, str(EDITOR), *map(str, args)],
            text=True, capture_output=True, check=check,
        )

    def probe(self, output):
        return json.loads(self.edit("probe", output).stdout)

    def test_detect_silence_and_render_synced_vertical_video(self):
        analysis = json.loads(self.edit("analyze", self.source, "--for-video").stdout)
        self.assertEqual(len(analysis["silences"]), 1)
        self.assertAlmostEqual(analysis["silences"][0][0], 1, delta=0.05)
        self.assertAlmostEqual(analysis["silences"][0][1], 2, delta=0.05)

        output = self.folder / "vertical.mp4"
        captions = self.folder / "final captions.srt"
        captions.write_text("1\n00:00:00,200 --> 00:00:01,000\nExample caption\n", encoding="utf-8")
        self.edit("video", self.source, output, "--remove-silence", "--aspect", "9:16",
                  "--normalize", "--subtitles", captions)
        streams = {s["codec_type"]: s for s in self.probe(output)["streams"]}
        self.assertEqual(streams["video"]["codec_name"], "h264")
        self.assertLess(abs(streams["video"]["width"] - 180 * 9 / 16), 2)
        self.assertEqual(streams["video"]["height"], 180)
        self.assertEqual(streams["audio"]["codec_name"], "aac")
        self.assertEqual(streams["subtitle"]["codec_name"], "mov_text")
        self.assertAlmostEqual(float(streams["video"]["duration"]), 3.3, delta=0.12)
        self.assertAlmostEqual(float(streams["video"]["duration"]),
                               float(streams["audio"]["duration"]), delta=0.08)

    def test_voice_ranges_follow_requested_order_and_export_formats(self):
        for extension, codec in (("wav", "pcm_s24le"), ("mp3", "mp3")):
            with self.subTest(extension=extension):
                output = self.folder / f"voice.{extension}"
                report = self.edit("voice", self.source, output, "--denoise", "8",
                                   "--keep", "00:00:02.5", "3", "--keep", "0", "0.5")
                self.assertEqual(json.loads(report.stdout)["kept_ranges"], [[2.5, 3], [0, 0.5]])
                metadata = self.probe(output)
                self.assertEqual([s["codec_name"] for s in metadata["streams"]], [codec])
                self.assertAlmostEqual(float(metadata["format"]["duration"]), 1, delta=0.07)

    def test_existing_export_is_preserved_and_invalid_ranges_fail(self):
        existing = self.folder / "existing.mp4"
        existing.write_bytes(b"existing export")
        result = self.edit("video", self.source, existing, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(existing.read_bytes(), b"existing export")

        output = self.folder / "invalid.mp4"
        result = self.edit("video", self.source, output, "--keep", "3", "8", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Invalid keep range", result.stderr)
        self.assertFalse(output.exists())


    def test_video_with_no_audio_and_voice_with_no_speech(self):
        silent_video = self.folder / "no audio.mp4"
        silent_voice = self.folder / "no speech.wav"
        for codec_options, output in (
            (["-i", str(self.source), "-an", "-c:v", "copy"], silent_video),
            (["-f", "lavfi", "-i", "anullsrc=r=48000:cl=mono", "-t", "2"], silent_voice),
        ):
            subprocess.run(
                ["ffmpeg", "-nostdin", "-v", "error", *codec_options, str(output)],
                check=True, capture_output=True,
            )
        output = self.folder / "trimmed.mp4"
        self.edit("video", silent_video, output, "--keep", "0.4", "1.4")
        self.assertEqual([s["codec_type"] for s in self.probe(output)["streams"]], ["video"])

        output = self.folder / "rejected.wav"
        result = self.edit("voice", silent_voice, output, "--remove-silence", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("remove the entire input", result.stderr)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
