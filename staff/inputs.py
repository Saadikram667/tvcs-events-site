"""Safe parsing of untrusted query/body numbers. str.isdigit() accepts characters such as U+00B2
that int() rejects, and int() refuses digit strings over ~4300 characters: both were HTTP 500s."""


def parse_int(raw, default=None, lo=0, hi=2_147_483_647):
    """ASCII digits (or a plain int) within [lo, hi] -> int, otherwise `default`. Never raises."""
    if isinstance(raw, bool):
        return default
    if isinstance(raw, str):
        raw = raw.strip()
        if not (raw.isascii() and raw.isdecimal() and len(raw) <= 12):
            return default
        raw = int(raw)
    if not isinstance(raw, int):
        return default
    return raw if lo <= raw <= hi else default


def clamp_int(raw, default, lo, hi):
    """Like parse_int but an out-of-range number is clamped instead of rejected (limit, offset, page)."""
    n = parse_int(raw, None, 0, 10**12)
    return default if n is None else min(max(n, lo), hi)
