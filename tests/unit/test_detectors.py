"""PII span detection: each type, checksum rejection, and precedence."""

from __future__ import annotations

from tracelens.masking.detectors import find_pii_spans

VALID_AADHAAR = "2345 6789 0124"  # Verhoeff-valid, see test_checksums.py
VALID_CARD = "4111111111111111"  # standard published Luhn test card number


def test_an_email_is_found():
    spans = find_pii_spans("contact bob@example.com for details")
    assert [s.type_name for s in spans] == ["EMAIL"]


def test_an_indian_mobile_number_is_found():
    spans = find_pii_spans("call me at 9876543210 tomorrow")
    assert [s.type_name for s in spans] == ["MOBILE"]


def test_an_indian_mobile_number_with_country_code_is_found():
    spans = find_pii_spans("reach +91 9876543210 now")
    assert [s.type_name for s in spans] == ["MOBILE"]


def test_a_pan_is_found():
    spans = find_pii_spans("PAN: ABCDE1234F on file")
    assert [s.type_name for s in spans] == ["PAN"]


def test_an_ipv4_address_is_found():
    spans = find_pii_spans("request came from 192.168.1.1 just now")
    assert [s.type_name for s in spans] == ["IPV4"]


def test_a_valid_aadhaar_number_is_found():
    spans = find_pii_spans(f"aadhaar {VALID_AADHAAR} verified")
    assert [s.type_name for s in spans] == ["AADHAAR"]


def test_a_12_digit_number_that_fails_verhoeff_is_not_flagged_as_aadhaar():
    spans = find_pii_spans("tracking number 1111 1111 1111 for your order")
    assert spans == []


def test_a_valid_card_number_is_found():
    spans = find_pii_spans(f"card {VALID_CARD} charged")
    assert [s.type_name for s in spans] == ["CARD"]


def test_a_16_digit_number_that_fails_luhn_is_not_flagged_as_a_card():
    broken = VALID_CARD[:-1] + str((int(VALID_CARD[-1]) + 1) % 10)
    spans = find_pii_spans(f"reference {broken} noted")
    assert spans == []


def test_multiple_distinct_types_in_one_message_are_all_found():
    text = f"Email bob@example.com, phone 9876543210, card {VALID_CARD}."
    spans = find_pii_spans(text)
    assert {s.type_name for s in spans} == {"EMAIL", "MOBILE", "CARD"}


def test_an_ordinary_sentence_has_no_spans():
    assert find_pii_spans("The quarterly report is ready for review.") == []


def test_spans_are_returned_left_to_right():
    text = f"first {VALID_CARD} then bob@example.com"
    spans = find_pii_spans(text)
    assert [s.type_name for s in spans] == ["CARD", "EMAIL"]
    assert spans[0].start < spans[1].start


def test_mobile_is_not_read_from_the_tail_of_a_longer_number():
    assert find_pii_spans("Ticket 139334037525 was reopened") == []


def test_mobile_in_five_plus_five_grouping_is_found():
    text = "call 98765 43210 or +91 98765 43210 or 09876543210"
    found = [text[s.start : s.end] for s in find_pii_spans(text)]
    assert found == ["98765 43210", "+91 98765 43210", "09876543210"]


def test_card_span_does_not_include_the_following_space():
    text = f"card {VALID_CARD} was charged"
    (span,) = find_pii_spans(text)
    assert text[span.start : span.end] == VALID_CARD


def test_grouped_card_is_found_whole():
    grouped = " ".join(VALID_CARD[i : i + 4] for i in range(0, 16, 4))
    text = f"card {grouped} was charged"
    (span,) = find_pii_spans(text)
    assert (span.type_name, text[span.start : span.end]) == ("CARD", grouped)
