"""Streaming unmask: a placeholder split across chunk boundaries, at every
possible split point, plus the "not actually a placeholder" edge cases."""

from __future__ import annotations

import pytest

from tracelens.masking.stream import StreamUnmasker

MAPPING = {"<EMAIL_1>": "bob@example.com"}
WHOLE = "please email <EMAIL_1> today"
EXPECTED = "please email bob@example.com today"


def _run(chunks: list[str]) -> str:
    unmasker = StreamUnmasker(MAPPING)
    output = "".join(unmasker.feed(chunk) for chunk in chunks)
    output += unmasker.flush()
    return output


def test_a_placeholder_delivered_whole_in_one_chunk_is_unmasked():
    assert _run([WHOLE]) == EXPECTED


@pytest.mark.parametrize("split_at", range(1, len(WHOLE)))
def test_a_placeholder_split_at_every_possible_point_still_unmasks_correctly(split_at):
    chunks = [WHOLE[:split_at], WHOLE[split_at:]]
    assert _run(chunks) == EXPECTED


def test_a_placeholder_split_into_many_single_character_chunks():
    assert _run(list(WHOLE)) == EXPECTED


def test_text_with_no_placeholder_passes_through_unheld():
    unmasker = StreamUnmasker(MAPPING)
    assert unmasker.feed("just an ordinary sentence") == "just an ordinary sentence"
    assert unmasker.flush() == ""


def test_a_literal_less_than_sign_that_never_becomes_a_placeholder_is_eventually_flushed():
    unmasker = StreamUnmasker(MAPPING)
    held = unmasker.feed("5 < 10 is true")
    # "< 10 is true" doesn't look like an open placeholder tail (space, digits,
    # lowercase) so nothing should be held back.
    assert held == "5 < 10 is true"
    assert unmasker.flush() == ""


def test_an_unclosed_placeholder_like_tail_at_streams_end_is_flushed_as_is():
    """If the stream ends mid-placeholder, flush() returns it unmasked
    rather than losing it -- it was never in the mapping as a partial key."""
    unmasker = StreamUnmasker(MAPPING)
    held = unmasker.feed("value is <EMA")
    assert held == "value is "
    assert unmasker.flush() == "<EMA"


def test_two_placeholders_back_to_back_across_a_split():
    mapping = {"<EMAIL_1>": "bob@example.com", "<MOBILE_1>": "9876543210"}
    unmasker = StreamUnmasker(mapping)
    text = "<EMAIL_1><MOBILE_1>"
    output = unmasker.feed(text[:10]) + unmasker.feed(text[10:])
    output += unmasker.flush()
    assert output == "bob@example.com9876543210"
