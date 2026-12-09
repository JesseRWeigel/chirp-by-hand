#!/usr/bin/env python3
"""Compare every published result field within the verifier's numeric tolerance."""
import argparse
import json
import math
from pathlib import Path


def reject_constant(token):
    raise ValueError(f"non-finite JSON number: {token}")


def finite_float(token):
    value = float(token)
    if not math.isfinite(value):
        reject_constant(token)
    return value


def distinct_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def read_report(path):
    with path.open(encoding="utf-8") as report:
        return json.load(
            report, parse_constant=reject_constant, parse_float=finite_float,
            object_pairs_hook=distinct_object,
        )


def differences(old, new, path="$"):
    if isinstance(old, dict) and isinstance(new, dict):
        for key in sorted(old.keys() | new.keys()):
            location = f"{path}.{key}"
            if key not in old or key not in new:
                yield f"{location} appeared or vanished"
            else:
                yield from differences(old[key], new[key], location)
        return
    if isinstance(old, list) and isinstance(new, list):
        if len(old) != len(new):
            yield f"{path} changed length {len(old)} -> {len(new)}"
        else:
            for index, (a, b) in enumerate(zip(old, new)):
                yield from differences(a, b, f"{path}[{index}]")
        return
    if type(old) in (int, float) and type(new) in (int, float):
        if old == new:
            return
        if isinstance(old, float) or isinstance(new, float):
            try:
                # Spectral values in the report are as small as 1e-47.
                # A unit-scale absolute floor would accept even zero or a
                # sign change for those values. Scale to the expected value;
                # an expected zero has to reproduce as zero.
                if abs(old - new) <= 1e-9 * abs(old):
                    return
            except OverflowError:
                pass
    elif type(old) is type(new) and old == new:
        return
    yield f"{path}: {old!r} -> {new!r}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("expected", type=Path)
    parser.add_argument("actual", type=Path)
    args = parser.parse_args()
    try:
        differences_found = list(differences(read_report(args.expected), read_report(args.actual)))
    except (OSError, ValueError, RecursionError) as error:
        parser.exit(2, f"Invalid reproduction report: {error}\n")
    if differences_found:
        print(f"{len(differences_found)} value(s) changed on re-run, for example:")
        for difference in differences_found[:6]:
            print("   " + difference)
        return 1
    print("every value in results.json reproduces within the verification tolerance")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
