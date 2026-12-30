"""Timed lyrics, including Enhanced LRC."""

import pytest

from pikaraoke.lib.karaoke_creator import lrc_to_ass, render


def test_repeat_offset_and_blank_line():
    result = lrc_to_ass("[ar:Test]\n[offset:+200]\n[00:01.125][00:04.50]A\n[00:03.00]\n[00:05]B")
    assert result.count("Dialogue:") == 3
    assert "0:00:00.92,0:00:02.80" in result
    assert "0:00:04.30,0:00:04.80" in result


def test_word_sync():
    result = lrc_to_ass("[00:01.00]<00:01.00>One <00:01.50>two<00:02.25>")
    assert r"{\k50}One {\k75}two" in result


@pytest.mark.parametrize("text", ["[ar:No cues]", "[00:02.00]<00:01.00>Bad", "[00:61]Bad"])
def test_invalid_lrc(text):
    with pytest.raises(ValueError):
        lrc_to_ass(text)


@pytest.mark.parametrize("ext", [".srt", ".ass", ".lrc", ".txt"])
def test_empty_lyrics(tmp_path, ext):
    with pytest.raises(ValueError):
        render(tmp_path, ".wav", ext, b"")
