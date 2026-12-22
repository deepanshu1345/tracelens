"""Reversible masking: placeholder numbering, round-trip, and the streaming
edge case of unmasking text that doesn't yet contain the whole mapping."""

from __future__ import annotations

from tracelens.masking.mask import mask, unmask


def test_masking_replaces_the_value_with_a_placeholder():
    result = mask("email me at bob@example.com please")

    assert "<EMAIL_1>" in result.masked
    assert "bob@example.com" not in result.masked
    assert result.mapping == {"<EMAIL_1>": "bob@example.com"}


def test_a_message_with_no_pii_is_returned_unchanged():
    result = mask("The quarterly report is ready.")

    assert result.masked == "The quarterly report is ready."
    assert result.mapping == {}


def test_two_values_of_the_same_type_are_numbered_in_order_of_appearance():
    result = mask("notify bob@example.com and carol@example.com")

    assert result.mapping == {
        "<EMAIL_1>": "bob@example.com",
        "<EMAIL_2>": "carol@example.com",
    }
    assert result.masked.index("<EMAIL_1>") < result.masked.index("<EMAIL_2>")


def test_counts_reflect_how_many_of_each_type_were_found():
    result = mask("bob@example.com and carol@example.com and 9876543210")

    assert result.counts == {"EMAIL": 2, "MOBILE": 1}


def test_unmask_restores_the_original_value():
    result = mask("email me at bob@example.com please")

    assert unmask(result.masked, result.mapping) == "email me at bob@example.com please"


def test_round_trip_through_mask_then_unmask_is_lossless_for_mixed_pii():
    original = "contact bob@example.com or call 9876543210"
    result = mask(original)

    assert unmask(result.masked, result.mapping) == original


def test_unmask_leaves_an_unknown_placeholder_exactly_as_written():
    """A placeholder the caller's mapping doesn't have is not an error --
    see C4: a streamed response may unmask before it has seen the whole
    mapping yet."""
    assert unmask("value is <EMAIL_1>", {}) == "value is <EMAIL_1>"


def test_unmask_only_replaces_placeholders_actually_in_the_mapping():
    text = "<EMAIL_1> and <EMAIL_2>"
    mapping = {"<EMAIL_1>": "bob@example.com"}

    assert unmask(text, mapping) == "bob@example.com and <EMAIL_2>"


def test_text_that_merely_looks_like_a_placeholder_but_isnt_in_the_mapping_is_untouched():
    assert unmask("rate is <RATE_1> today", {}) == "rate is <RATE_1> today"


def test_masking_a_card_keeps_the_space_after_it():
    masked = mask("card 4111111111111111 was charged")
    assert masked.masked == "card <CARD_1> was charged"
