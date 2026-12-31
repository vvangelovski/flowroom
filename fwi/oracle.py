"""Fixed business expectation. No imports from adapters or engines."""

from hashlib import sha256

DIGEST = sha256(b"alpha").hexdigest()
FACTS = {
    "tenant": "east",
    "key": "case-7",
    "request": "r1",
    "actor": "A",
    "text": "alpha",
    "expected": 0,
    "source": None,
}
BODY = {"actor": "A", "digest": DIGEST, "size": 5, "source": None, "expected": 0}
DOC = ("east", "case-7", 1, "r1", "A", None, b"alpha", DIGEST)
EVENT = ("east", "case-7", 1, "r1", "published", BODY)


def exact(actual: object, expected: object) -> bool:
    if type(actual) is not type(expected):
        return False
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(
            exact(actual[k], expected[k]) for k in actual
        )
    if isinstance(actual, (tuple, list)) and isinstance(expected, (tuple, list)):
        return len(actual) == len(expected) and all(
            exact(x, y) for x, y in zip(actual, expected, strict=True)
        )
    return actual == expected


def classify(
    status: str, facts: object, docs: list[tuple[object, ...]], events: list[tuple[object, ...]]
) -> str:
    if (
        not exact(facts, FACTS)
        or (docs and not exact(docs, [DOC]))
        or (events and not exact(events, [EVENT]))
    ):
        return "quarantine"
    if events and not docs:
        return "quarantine"
    if status == "completed":
        return "visible" if events else "quarantine"
    if status != "running":
        return "quarantine"
    return "settle" if events else "append" if docs else "publish"
