"""Checks a new edition must pass before it may replace the current one."""
from collections import Counter

from . import config as c


class ValidationError(Exception):
    pass


def check(records, edition, prev_count=None, prev_edition=None):
    """Raise ValidationError with every reason found, or return warnings."""
    errors, warnings, n = [], [], len(records)
    if n < c.MIN_ROWS:
        errors.append(f"Only {n:,} records; at least {c.MIN_ROWS:,} were expected.")
    if edition and prev_edition and edition < prev_edition:
        errors.append(f"Edition {edition} is older than the current edition {prev_edition}.")
    if prev_count and n < prev_count * (1 - c.MAX_DROP):
        errors.append(f"Record count fell from {prev_count:,} to {n:,}, more than {c.MAX_DROP:.0%}.")
    if prev_count and n > prev_count * (1 + c.MAX_GROWTH):
        errors.append(f"Record count rose from {prev_count:,} to {n:,}, more than {c.MAX_GROWTH:.0%}.")
    if n:
        flags = Counter(f for r in records for f in r["flags"])
        if flags["unrecognised_type"] > n * c.MAX_UNKNOWN_TYPES:
            errors.append(f"{flags['unrecognised_type']:,} records have an unrecognised license type.")
        bad = sum(bool(set(r["flags"]) - {"duplicate_license"}) for r in records)
        if bad > n * c.MAX_FLAGGED:
            errors.append(f"{bad:,} records have missing or invalid fields.")
        states = {r["state"] for r in records}
        missing = [s for s in list(c.STATES)[:51] if s not in states]
        if missing:
            errors.append("No records for: " + ", ".join(missing))
        warnings = [f"{v:,} records flagged {k}" for k, v in flags.items()]
    if errors:
        raise ValidationError(" ".join(errors))
    return warnings
