# Claude Media Editor

Claude Code skills for automatically editing local video and voice recordings. Claude interprets the brief and runs a Python CLI that uses FFmpeg to inspect, cut, and render the media. You can run the same CLI from a terminal or a script. Rendering uses local files and requires no separate media API key.

## Setup

1. Install [Claude Code](https://code.claude.com/docs/en/setup), Python 3.10 or newer, and FFmpeg 5 or newer. Use an FFmpeg build with `ffprobe`, `libx264`, and `libmp3lame`.
2. Clone or unpack this repository. From its root, check the dependencies and start Claude Code.

   ```sh
   python3 --version
   ffmpeg -version
   ffprobe -version
   claude
   ```

3. Add your source files to `media/` or pass an absolute path. Claude Code discovers both skills under [`.claude/skills/`](.claude/skills/). Run either skill:

   ```text
   /video-edit "media/interview.mp4" Remove long pauses, clean up dialogue, and export a vertical MP4.
   /voice-edit "media/voice memo.wav" Cut long pauses, reduce steady fan noise, and export a WAV.
   ```

   Claude may prompt for permission to run the commands, depending on your Claude Code settings. The skills default to exporting under `exports/`. Git ignores both `media/` and `exports/`.

## Run directly

| Task | Command |
| --- | --- |
| Inspect streams and duration | `python3 scripts/media_edit.py probe "media/interview.mp4"` |
| Find silence and preview proposed cuts | `python3 scripts/media_edit.py analyze "media/interview.mp4" --for-video --min-silence 0.8` |
| Remove dead air and normalize dialogue | `python3 scripts/media_edit.py video "media/interview.mp4" "exports/interview.mp4" --remove-silence --min-silence 0.8 --normalize` |
| Join two source ranges in a vertical MP4 | `python3 scripts/media_edit.py video "media/interview.mp4" "exports/short.mp4" --keep 00:00:06 00:00:28 --keep 42.5 75 --aspect 9:16` |
| Clean up and export voice without changing timing | `python3 scripts/media_edit.py voice "media/voice memo.wav" "exports/voice.wav" --denoise 8` |
| Extract a section of dialogue as MP3 | `python3 scripts/media_edit.py voice "media/interview.mp4" "exports/dialogue.mp3" --keep 24 44` |

Use `python3 scripts/media_edit.py <command> --help` for the complete options.

## Editing behavior

- Each render takes one source file. Repeating `--keep START END` joins ranges in the order provided. Times accept seconds or clock notation such as `00:01:12.5`. The editor selects the default audio and video tracks when present and uses each selected stream's first sample or frame as its time origin. Sources with intentionally offset stream starts should be aligned before editing.
- Automatic cuts are based on audio level. By default, the editor detects pauses at or below −40 dBFS lasting at least 0.6 seconds and retains 0.15 seconds alongside adjacent speech. Preview the proposed cuts with `analyze` and reuse its detection settings when rendering. When noise or music masks pauses, use timed ranges to control cuts.
- Voice exports default to a 75 Hz high-pass filter and single-pass normalization targeting −16 LUFS, with a −1.5 dB true-peak target. Use `--denoise 8` for mild noise reduction and `--no-normalize` to disable loudness normalization and its high-pass filter. If denoising is enabled, the high-pass filter still runs.
- Video exports are H.264 MP4 with AAC when audio is present. Presets use a center crop. Pass a finished-edit SRT with `--subtitles` to include a selectable subtitle track. Claude can use a timed transcript you provide for editorial cuts. Automatic transcription and face tracking require separate tooling.
- The renderer preserves source files and refuses to overwrite an existing export. It publishes completed renders using a hard link inside the destination filesystem. Use a local output filesystem that supports hard links.

## Verify and publish

Run the smoke tests with Python and FFmpeg installed. GitHub Actions runs the same checks on pushes to `main` and on pull requests.

```sh
python3 -m unittest discover -s tests -v
```

To publish an unpacked copy, create an empty GitHub repository and run the following from this project's root. Substitute your GitHub account and repository name.

```sh
git init -b main
git add .
git commit -m "Add Claude Code media editing skills"
git remote add origin https://github.com/OWNER/REPO.git
git push -u origin main
```
