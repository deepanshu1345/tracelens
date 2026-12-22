"""Write eval/pii_samples.jsonl: synthetic support messages with known personal data.

Each line is labelled by how it was built, not by running the detectors. Some
formats are ones the detectors are known not to handle, and some numbers only
look like personal data, so the measured precision and recall can be below 1.
Check digits come from the same checksum functions the detectors use, which
are tested separately against published examples.
"""

from __future__ import annotations

import json
import random
import string
from pathlib import Path

from tracelens.masking.checksums import is_valid_luhn, is_valid_verhoeff

OUT = Path(__file__).resolve().parents[1] / "eval" / "pii_samples.jsonl"
rng = random.Random(20261223)


def digits(n: int, first: str = "123456789") -> str:
    return rng.choice(first) + "".join(rng.choice(string.digits) for _ in range(n - 1))


def with_check_digit(body: str, valid) -> str:
    return next(body + d for d in string.digits if valid(body + d))


def without_check_digit(body: str, valid) -> str:
    return next(body + d for d in string.digits if not valid(body + d))


def group(number: str, size: int, sep: str) -> str:
    return sep.join(number[i : i + size] for i in range(0, len(number), size))


def email():
    user = rng.choice(["asha", "ravi.kumar", "p.singh", "neha+billing", "Dev_Ops", "a.b.c"])
    domain = rng.choice(["example.com", "mail.example.in", "corp.example.co.in", "EXAMPLE.ORG"])
    return f"{user}{rng.randint(1, 99)}@{domain}", True


def mobile():
    number = digits(10, "6789")
    form = rng.choice(["plain", "plain", "+91", "+91-", "+91 ", "spaced", "+91 spaced", "0"])
    text = {
        "plain": number,
        "+91": f"+91{number}",
        "+91-": f"+91-{number}",
        "+91 ": f"+91 {number}",
        "spaced": f"{number[:5]} {number[5:]}",
        "+91 spaced": f"+91 {number[:5]} {number[5:]}",
        "0": f"0{number}",
    }[form]
    return text, True


def pan():
    code = "".join(rng.choice(string.ascii_uppercase) for _ in range(3))
    value = f"{code}{rng.choice('PCHFT')}{rng.choice(string.ascii_uppercase)}{digits(4)}"
    value += rng.choice(string.ascii_uppercase)
    return (value.lower(), True) if rng.random() < 0.15 else (value, True)


def aadhaar():
    number = with_check_digit(digits(11, "23456789"), is_valid_verhoeff)
    return rng.choice(
        [number, group(number, 4, " "), group(number, 4, " "), group(number, 4, "-")]
    ), True


def card():
    if rng.random() < 0.2:
        number = with_check_digit("3" + rng.choice("47") + digits(12), is_valid_luhn)
        return rng.choice([number, f"{number[:4]} {number[4:10]} {number[10:]}"]), True
    number = with_check_digit(rng.choice("45") + digits(14), is_valid_luhn)
    return rng.choice(
        [number, group(number, 4, " "), group(number, 4, " "), group(number, 4, "-")]
    ), True


def ipv4():
    return ".".join(str(rng.randint(1, 254)) for _ in range(4)), True


PII = {"EMAIL": email, "MOBILE": mobile, "PAN": pan, "AADHAAR": aadhaar, "CARD": card, "IPV4": ipv4}

TEMPLATES = {
    "EMAIL": ["Please reply to {}.", "My login email is {} and I am locked out", "cc: {}"],
    "MOBILE": ["Call me on {} after 6pm", "Registered mobile: {}", "OTP did not reach {}."],
    "PAN": ["PAN for the invoice is {}", "Tax ID {} was rejected", "update pan to {} please"],
    "AADHAAR": ["Aadhaar {} is linked to the account", "KYC failed for aadhaar no. {}"],
    "CARD": ["Card {} was charged twice", "Refund to the card ending in my number {}"],
    "IPV4": ["Login attempts came from {}", "Server {} returned 502", "Whitelist {} for us"],
}

# Things that only look like personal data. Labelled as nothing.
DECOYS = [
    lambda: f"Tracking number {without_check_digit(digits(11), is_valid_verhoeff)}",
    lambda: f"Order {without_check_digit(digits(15), is_valid_luhn)} is delayed",
    lambda: f"Ticket {digits(12)} was reopened",
    lambda: f"Order number {digits(16)} shows the wrong address",
    lambda: f"Invoice {digits(10, '6789')} is unpaid",
    lambda: f"Order ref {digits(16)}-{digits(3)} and SKU {digits(8)}",
    lambda: "Installed version " + ".".join(str(rng.randint(0, n)) for n in (9, 20, 99, 999)),
    lambda: (
        f"Paid Rs {rng.randint(1, 99)},{rng.randint(100, 999)} on "
        f"{rng.randint(2020, 2026)}-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}"
    ),
    lambda: "The PDF says SECTION 80C applies; reference CLAUSE12A.",
    lambda: f"Contact support at the help page, ticket #{rng.randint(1000, 99999)}",
]


def sample(kind: str):
    if kind == "decoy":
        return rng.choice(DECOYS)(), []
    types = rng.sample(list(PII), k=rng.choice([1, 1, 1, 2, 3]))
    parts, labels = [], []
    for type_name in types:
        value, _ = PII[type_name]()
        parts.append(rng.choice(TEMPLATES[type_name]).format(value))
        labels.append({"type": type_name, "value": value})
    if rng.random() < 0.3:
        decoy, _ = sample("decoy")
        parts.insert(rng.randrange(len(parts) + 1), decoy + ".")
    return " ".join(parts), labels


def main() -> None:
    kinds = ["pii"] * 130 + ["decoy"] * 70
    rng.shuffle(kinds)
    with OUT.open("w") as out:
        for kind in kinds:
            text, labels = sample(kind)
            out.write(json.dumps({"text": text, "pii": labels}) + "\n")
    print(f"wrote {len(kinds)} samples to {OUT}")


if __name__ == "__main__":
    main()
