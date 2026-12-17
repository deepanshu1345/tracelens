"""Verhoeff (Aadhaar) and Luhn (card number) checksum validation.

Both exist for the same reason: a 12-digit or a 13-19-digit number is
common enough in ordinary text -- an order id, a phone extension, a
timestamp -- that masking every number of the right *length* would redact
things that are not PII at all. The checksum is what separates "this is
structurally a valid Aadhaar/card number" from "this happens to be 12 or 16
digits," per collab/CONTRACTS.md: a false positive here corrupts a message
body, which costs more than missing a real one.
"""

from __future__ import annotations

# Verhoeff tables: the multiplication table, the permutation table, and the
# inverse table. These are the standard published constants for the
# algorithm, not something to "simplify" -- any change here silently breaks
# every valid number.
_VERHOEFF_MULTIPLICATION = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_VERHOEFF_PERMUTATION = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)


def is_valid_verhoeff(digits: str) -> bool:
    """True if `digits` (as a string of ASCII digits) passes the Verhoeff
    checksum -- the algorithm India's UIDAI uses for Aadhaar numbers."""
    if not digits.isdigit():
        return False
    checksum = 0
    for i, digit in enumerate(reversed(digits)):
        checksum = _VERHOEFF_MULTIPLICATION[checksum][_VERHOEFF_PERMUTATION[i % 8][int(digit)]]
    return checksum == 0


def is_valid_luhn(digits: str) -> bool:
    """True if `digits` passes the Luhn checksum used by card numbers."""
    if not digits.isdigit():
        return False
    total = 0
    for i, digit in enumerate(reversed(digits)):
        value = int(digit)
        if i % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0
