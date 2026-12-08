[SKILL.md](https://github.com/user-attachments/files/36060294/SKILL.md)
---
name: video-edit
description: Edit a local video with FFmpeg. Use for trimming, joining ranges, removing dead air, cropping to social formats, cleaning dialogue, or embedding finished SRT captions.
argument-hint: "[input video] [editing instructions]"
---

# Video edit

Use `python3 scripts/media_edit.py` from the project root. Treat these arguments as the editing request.

$ARGUMENTS

1. Locate the input from the request and run `python3 scripts/media_edit.py probe "<input>"`. If several files could be the intended source, ask which to edit. Use an unused output path under `exports/` unless the user specified a destination.
2. For dead-air removal, inspect `python3 scripts/media_edit.py analyze "<input>" --for-video`. The JSON reports seconds and suggested keep ranges. Use the same detection settings for the render. The defaults are `--threshold -40 --min-silence 0.6 --padding 0.15`. Keep silence when the brief calls for original timing. On a music bed or a noisy recording, prefer explicit cuts when the audio levels cannot identify pauses reliably.
3. For editorial cuts, use source timestamps from the user or a supplied timed transcript. Pass one `--keep START END` for each range in the order it should play. Use `--remove-silence` for automatic cuts, or pass the suggested ranges with any manual adjustments. If the request depends on speech content and no reliable timecodes are available, ask for a timed transcript or specific timecodes.
4. Render with a command such as:

   ```sh
   python3 scripts/media_edit.py video "media/interview.mp4" "exports/interview.mp4" \
     --remove-silence --normalize
   ```

   Use `--aspect 9:16`, `--aspect 1:1`, or `--aspect 16:9` if requested. These crops are centered. Use `--denoise 8` for mild noise reduction when requested or appropriate for the recording. Use `--subtitles "captions.srt"` for selectable subtitles timed to the finished edit. When only source-timed captions are available, map the cues to the retained ranges and write a separate finished-edit SRT before embedding it.
5. Probe the output and confirm it has the expected streams, dimensions, and duration. If a crop is important and you can inspect images, extract a few frames and check framing. Report the output path, actual duration, and edits applied. State whether any review was limited to metadata.
