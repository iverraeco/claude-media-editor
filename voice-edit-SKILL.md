[SKILL.md](https://github.com/user-attachments/files/36060314/SKILL.md)
---
name: voice-edit
description: Edit a local voice recording or extract dialogue from a video. Use for podcast and voiceover cleanup, removing long pauses, cutting timed retakes, normalizing loudness, denoising, or exporting WAV and MP3.
argument-hint: "[input audio or video] [editing instructions]"
---

# Voice edit

Use `python3 scripts/media_edit.py` from the project root. Treat these arguments as the editing request.

$ARGUMENTS

1. Locate the source and run `python3 scripts/media_edit.py probe "<input>"`. If several files could be the intended source, ask which to edit. Use an unused output path under `exports/` unless the user specified a destination. Default to WAV for further editing. Use MP3 when the user requests a smaller listening copy.
2. For pause removal, run `python3 scripts/media_edit.py analyze "<input>"` and inspect the suggested keep ranges. Keep some space around phrases. Try a lower `--threshold` when quiet speech risks getting cut, or increase `--min-silence` to keep more natural pauses. Pass the chosen settings to the render. For retakes or content-based edits, use explicit `--keep START END` ranges based on supplied timestamps or a timed transcript. Ask for timecodes or a timed transcript if the request depends on speech content and neither is available.
3. Render with a command such as:

   ```sh
   python3 scripts/media_edit.py voice "media/voice.wav" "exports/voice.wav" \
     --remove-silence --denoise 8
   ```

   Voice exports apply a high-pass filter and target −16 LUFS by default. Use `--lufs` for a requested delivery target or `--no-normalize` to disable loudness processing. Add modest `--denoise` only when needed. Keep the original duration for cleanup requests that do not call for cuts.
4. Probe the output and verify the audio codec, sample rate, and duration. Audition representative edits when audio playback is available. Report the output path, actual duration, and cuts or processing applied. State whether the review was limited to metadata.
