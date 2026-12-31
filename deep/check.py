"""Exact comparisons with replayable stream digests."""

import hashlib
import json
from dataclasses import fields, is_dataclass


def compare(left, right):
    if type(left) is not type(right) or left != right:
        raise AssertionError((left, right))
    if isinstance(left, (tuple, list)):
        for a, b in zip(left, right, strict=True):
            compare(a, b)
    elif isinstance(left, dict):
        for k in left:
            peer = next(item for item in right if item == k)
            compare(k, peer)
            compare(left[k], right[k])
    elif is_dataclass(left) and not isinstance(left, type):
        for field in fields(left):
            compare(getattr(left, field.name), getattr(right, field.name))


def mutant(expected, wrong):
    try:
        compare(expected, wrong)
    except AssertionError:
        return
    raise AssertionError("mutant escaped")


def record(label, rows):
    data = json.dumps(rows, sort_keys=True, separators=(",", ":"))
    print(label, len(rows), hashlib.sha256(data.encode()).hexdigest())


def shrink(events, fails):
    budget = 64
    while budget:
        if not events:
            break
        for i in range(len(events)):
            if budget == 0:
                return events
            budget -= 1
            smaller = events[:i] + events[i + 1 :]
            if fails(smaller):
                events = smaller
                break
        else:
            break
    return events
