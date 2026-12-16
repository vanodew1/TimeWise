"""Auto-schedule: finding where a Task fits. Pure Python, no database, so the rules are easy to test.

The database side (saving the Task and its Time blocks as one transaction) is in items.py.
"""
from datetime import datetime, timedelta


def free_gaps(now, deadline, busy, work_hours, days_off, buffer_minutes):
    """The free (start, end) gaps from `now` to `deadline`, inside working hours, in time order."""
    gaps = []
    day = now.date()
    while day <= deadline.date():
        if day.isoweekday() not in days_off:
            start = max(datetime.combine(day, work_hours[0]), now)
            end = min(datetime.combine(day, work_hours[1]), deadline)
            if start < end:
                gaps.append((start, end))
        day += timedelta(days=1)
    pad = timedelta(minutes=buffer_minutes)
    for b_start, b_end in sorted(busy):
        b_start, b_end = b_start - pad, b_end + pad
        gaps = [piece for g_start, g_end in gaps
                for piece in ((g_start, min(g_end, b_start)), (max(g_start, b_end), g_end))
                if piece[0] < piece[1]]
    return gaps


def find_blocks(now, deadline, duration_minutes, busy, work_hours, days_off, buffer_minutes,
                allow_split, min_block_minutes=30):
    """Where the Task fits, as a list of (start, end) Time blocks, or None if there is no room.

    It takes the earliest single gap that fits the whole Task. If none does and splitting is
    allowed, it fills the earliest gaps in order, with no block shorter than `min_block_minutes`.
    """
    need = timedelta(minutes=duration_minutes)
    gaps = free_gaps(now, deadline, busy, work_hours, days_off, buffer_minutes)
    for start, end in gaps:
        if end - start >= need:
            return [(start, start + need)]
    if not allow_split:
        return None
    least = timedelta(minutes=min_block_minutes)
    blocks, left = [], need
    for start, end in gaps:
        take = min(end - start, left)
        if timedelta(0) < left - take < least:  # leave enough for a last block of the least size
            take = left - least
        if take < least:
            continue
        blocks.append((start, start + take))
        left -= take
        if not left:
            return blocks
    return None
