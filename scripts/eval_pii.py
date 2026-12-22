"""Precision and recall of the PII detectors on eval/pii_samples.jsonl.

A detection counts as correct only if its type and exact text match a label.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

from tracelens.masking.detectors import find_pii_spans

SAMPLES = Path(__file__).resolve().parents[1] / "eval" / "pii_samples.jsonl"
TYPES = ["EMAIL", "MOBILE", "PAN", "AADHAAR", "CARD", "IPV4"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--show", type=int, default=3, help="examples of each mistake to print")
    args = parser.parse_args()

    tp, fp, fn = Counter(), Counter(), Counter()
    misses, false_alarms = {}, {}
    lines = SAMPLES.read_text().splitlines()
    for line in lines:
        sample = json.loads(line)
        expected = Counter((label["type"], label["value"]) for label in sample["pii"])
        found = Counter(
            (span.type_name, sample["text"][span.start : span.end])
            for span in find_pii_spans(sample["text"])
        )
        for (type_name, _value), n in (expected & found).items():
            tp[type_name] += n
        for (type_name, value), n in (found - expected).items():
            fp[type_name] += n
            false_alarms.setdefault(type_name, []).append(value)
        for (type_name, value), n in (expected - found).items():
            fn[type_name] += n
            misses.setdefault(type_name, []).append(value)

    print(f"{len(lines)} samples, {sum((tp + fn).values())} labelled values\n")
    print("| Type | Labelled | Found correctly | False alarms | Precision | Recall |")
    print("|---|---:|---:|---:|---:|---:|")
    for type_name in [*TYPES, "All"]:
        if type_name == "All":
            t, f, n = sum(tp.values()), sum(fp.values()), sum(fn.values())
        else:
            t, f, n = tp[type_name], fp[type_name], fn[type_name]
        precision = f"{t / (t + f):.2f}" if t + f else "n/a"
        recall = f"{t / (t + n):.2f}" if t + n else "n/a"
        print(f"| {type_name} | {t + n} | {t} | {f} | {precision} | {recall} |")
    for title, examples in (("Missed", misses), ("False alarms", false_alarms)):
        print(f"\n{title}:")
        for type_name in TYPES:
            if examples.get(type_name):
                print(f"  {type_name}: {', '.join(examples[type_name][: args.show])}")


if __name__ == "__main__":
    main()
