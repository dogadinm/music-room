"""Fractional indexing: order keys that always leave room between two neighbours.

Moving or inserting an item rewrites a single row (its own key) instead of renumbering the
whole playlist, so concurrent edits on different items never touch the same rows.
Keys compare correctly as plain byte strings (the column uses the "C" collation).
"""

DIGITS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
BASE = len(DIGITS)


def _midpoint(a: str, b: str | None) -> str:
    """A key strictly between ``a`` and ``b``; ``a`` may be "" and ``b`` None (= +infinity).
    Neither input ends with "0", and neither does the result."""
    if b is not None:
        common = 0
        while common < len(b) and (a[common] if common < len(a) else "0") == b[common]:
            common += 1
        if common > 0:
            return b[:common] + _midpoint(a[common:], b[common:])
    digit_a = DIGITS.index(a[0]) if a else 0
    digit_b = DIGITS.index(b[0]) if b is not None else BASE
    if digit_b - digit_a > 1:
        return DIGITS[(digit_a + digit_b) // 2]
    if b is not None and len(b) > 1:
        return b[0]
    return DIGITS[digit_a] + _midpoint(a[1:], None)


def key_between(before: str | None, after: str | None) -> str:
    """Key for an item placed after ``before`` and before ``after`` (None = list edge)."""
    if before is not None and after is not None and not before < after:
        raise ValueError(f"{before!r} must sort before {after!r}")
    return _midpoint(before or "", after)
