"""Timed lyrics, including Enhanced LRC."""

import pytest

from pikaraoke.lib.karaoke_creator import lrc_to_ass, render


def test_repeat_offset_and_blank_line():
    result = lrc_to_ass("[ar:Test]\n[offset:+200]\n[00:01.125][00:04.50]A\n[00:03.00]\n[00:05]B")
    assert result.count("Dialogue:") == 4
    assert "0:00:00.92,0:00:02.80" in result
    assert "0:00:04.30,0:00:04.80" in result


def test_word_sync():
    result = lrc_to_ass("[00:01.00]<00:01.00>One <00:01.50>two<00:02.25>")
    assert r"{\kf50}One {\kf75}two" in result


@pytest.mark.parametrize("text", ["[ar:No cues]", "[00:02.00]<00:01.00>Bad", "[00:61]Bad"])
def test_invalid_lrc(text):
    with pytest.raises(ValueError):
        lrc_to_ass(text)


@pytest.mark.parametrize("ext", [".srt", ".ass", ".lrc", ".txt"])
def test_empty_lyrics(tmp_path, ext):
    with pytest.raises(ValueError):
        render(tmp_path, ".wav", ext, b"")


def test_alternating_rows_preview_next_line():
    result = lrc_to_ass("[00:01]One\n[00:03]Two\n[00:05]Three\n[00:07]Four", duration=9)
    rows = [s for s in result.splitlines() if s.startswith("Dialogue:")]
    assert len(rows) == 7
    assert [s.split("pos(640,")[1][:3] for s in rows] == [
        "346", "374", "374", "346", "346", "374", "374"
    ]
    assert "0:00:03.00,0:00:05.00" in rows[3]
    assert rows[3].endswith(r"{\1c&HFFFFFF&}Three")
    assert rows[4].endswith(r"{\kf200}Three")
    assert rows[-1].endswith(r"{\kf200}Four")
