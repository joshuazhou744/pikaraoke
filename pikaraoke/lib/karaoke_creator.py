"""Build a standalone black-background karaoke video from local files."""

import json
import logging
import math
import re
import subprocess
import sys
from pathlib import Path

FORMATS = {".wav": "wav", ".flac": "flac", ".mp3": "mp3", ".mp4": "mov", ".mkv": "matroska"}
STAMP = r"(\d{1,4}):([0-5]\d)(?:[.:](\d{1,3}))?"
LINE = re.compile(r"\[" + STAMP + r"\]")
WORD = re.compile("<" + STAMP + ">")
HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Arial,64,&H0000D7FF,&H00FFFFFF,&H00000000,&H00000000,-1,0,0,0,100,100,0,0,1,2,0,5,60,60,30,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def _time(match):
    minutes, seconds, fraction = match.groups()
    return (int(minutes) * 60 + int(seconds)) * 100 + int(((fraction or "") + "00")[:2])


def _stamp(t):
    return f"{t // 360000}:{t // 6000 % 60:02}:{t // 100 % 60:02}.{t % 100:02}"


def _literal(text):
    # LRC text is literal. Keep it out of the ASS override language.
    return text.translate(str.maketrans({"\\": "＼", "{": "｛", "}": "｝"}))


def _words(text, start, end):
    text = _literal(text)
    tags = list(WORD.finditer(text))
    if not tags:
        return rf"{{\kf{end - start}}}" + text
    result = []
    pos = 0
    previous = start
    for tag in tags:
        current = _time(tag)
        if not previous <= current <= end:
            raise ValueError("Word times must increase within each lyric line.")
        if current > previous or tag.start() > pos:
            result.append(rf"{{\kf{current - previous}}}" + text[pos : tag.start()])
        pos, previous = tag.end(), current
    if text[pos:]:
        result.append(rf"{{\kf{end - previous}}}" + text[pos:])
    return "".join(result)


def _event(start, end, row, line):
    # Anchor wrapped lines away from the centre so neither row covers the other.
    anchor = r"{\an2\pos(640,346)}" if row == 0 else r"{\an8\pos(640,374)}"
    return f"Dialogue: 0,{_stamp(start)},{_stamp(end)},Default,,0,0,0,,{anchor}{line}"


def lrc_to_ass(text, duration=None):
    """Convert line and enhanced word timestamps to centiseconds."""
    offset = re.search(r"(?i)\[offset:\s*([+-]?\d{1,9})\s*\]", text)
    shift = round(int(offset[1]) / 10) if offset else 0
    cues = []
    for line in text.splitlines():
        line = line.strip()
        times = []
        pos = 0
        while match := LINE.match(line, pos):
            times.append(_time(match))
            pos = match.end()
        words = line[pos:].strip()
        if len(words) > 4096:
            raise ValueError("Lyric line is too long.")
        if len(times) > 100 or len(cues) + len(times) > 10000:
            raise ValueError("Too many timestamps.")
        cues.extend((t, words) for t in times)
    cues.sort(key=lambda row: row[0])
    timed = []
    following = end = None
    for start, words in reversed(cues):
        if following != start:
            end = following
            following = start
        if end is None:
            last = max((_time(m) for m in WORD.finditer(words)), default=start)
            end = max(start + 800, last + 100)
            if duration is not None:
                end = max(start + 1, last, min(end, round(duration * 100) + shift))
        if end > shift:
            timed.append((start, end, words))

    events = []
    row = 0
    preview = None
    for start, end, words in reversed(timed):
        if not words:
            # A blank timestamp clears both rows during an instrumental break.
            preview = None
            continue
        visible = max(0, start - shift)
        if preview is not None and preview < visible:
            plain = _literal(WORD.sub("", words))
            events.append(_event(preview, visible, row, r"{\1c&HFFFFFF&}" + plain))
        events.append(_event(visible, end - shift, row, _words(words, start, end)))
        preview = visible
        row = 1 - row
    if not events:
        raise ValueError("No timed lyrics found. Use [00:01.00] before each line.")
    return HEADER + "\n".join(events) + "\n"


def render(directory: Path, media_ext: str, lyrics_ext: str, data: bytes) -> Path:
    """Use fixed local filenames and the first audio stream. Ignore source video."""
    if media_ext not in FORMATS or lyrics_ext not in (".lrc", ".ass", ".srt"):
        raise ValueError("Choose MP3, WAV, FLAC, MP4 or MKV with LRC, ASS or SRT lyrics.")
    if len(data) > 1024 * 1024:
        raise ValueError("Lyrics must be 1 MB or smaller.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ValueError("Save your lyrics as UTF-8.") from exc
    if not text.strip():
        raise ValueError("The lyrics file is empty.")
    encoder = "ffmpeg"
    if sys.platform == "darwin":
        from imageio_ffmpeg import get_ffmpeg_exe

        encoder = get_ffmpeg_exe()
    try:
        probe = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-protocol_whitelist",
                "file",
                "-f",
                FORMATS[media_ext],
                "-select_streams",
                "a:0",
                "-show_entries",
                "stream=duration,index:format=duration",
                "-of",
                "json",
                "source",
            ],
            cwd=directory,
            capture_output=True,
            check=False,
            timeout=30,
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Checking the audio track took too long.") from exc
    streams = json.loads(probe.stdout) if probe.returncode == 0 else {}
    if not streams.get("streams"):
        raise ValueError("No readable audio track found.")
    duration = float(
        streams["streams"][0].get("duration") or streams.get("format", {}).get("duration", 0)
    )
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("Could not determine audio length.")
    if lyrics_ext == ".lrc":
        text = lrc_to_ass(text, duration)
        lyrics_ext = ".ass"
    elif lyrics_ext == ".ass" and not re.search(r"(?im)^Dialogue:", text):
        raise ValueError("ASS lyrics need dialogue lines.")
    elif lyrics_ext == ".srt" and not re.search(r"\d\d:\d\d:\d\d[,.]\d+\s*-->", text):
        raise ValueError("No timed SRT subtitles found.")
    (directory / ("lyrics" + lyrics_ext)).write_text(text, encoding="utf-8")
    effect = (
        "ass=lyrics.ass"
        if lyrics_ext == ".ass"
        else ("subtitles=lyrics.srt:force_style='Alignment=5,FontSize=24,Outline=1,Shadow=0'")
    )
    cmd = [
        encoder,
        "-nostdin",
        "-v",
        "error",
        "-protocol_whitelist",
        "file",
        "-f",
        FORMATS[media_ext],
        "-i",
        "source",
        "-f",
        "lavfi",
        "-i",
        "color=black:s=1280x720:r=30",
        "-map",
        "1:v:0",
        "-map",
        "0:a:0",
        "-map_metadata",
        "-1",
        "-vf",
        effect,
        "-af",
        "asetpts=PTS-STARTPTS",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-threads",
        "2",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-t",
        str(duration),
        "-shortest",
        "-movflags",
        "+faststart",
        "output.mp4",
    ]
    try:
        result = subprocess.run(
            cmd, cwd=directory, stderr=subprocess.PIPE, timeout=1800, check=False
        )
    except subprocess.TimeoutExpired as exc:
        raise ValueError("Rendering took longer than 30 minutes.") from exc
    if result.returncode:
        logging.getLogger(__name__).error("Karaoke render failed: %s", result.stderr[-800:])
        if b"No such filter" in result.stderr:
            raise ValueError("Install FFmpeg with libass subtitle support.")
        raise ValueError("Render failed. Check the audio track and lyric timestamps.")
    return directory / "output.mp4"
