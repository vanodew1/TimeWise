"""Auto-schedule rules: booking a Task into the earliest free gap before its deadline, inside working hours.

Run from the repo root: python app/test_scheduler.py
"""
import sys
import unittest
from datetime import datetime as dt, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from scheduler import find_blocks  # noqa: E402

MON = dt(2026, 10, 19, 9, 0)  # a Monday, 9 AM
NINE_TO_FIVE = (time(9), time(17))
WEEKEND = {6, 7}


def plan(duration, deadline, busy=(), now=MON, buffer=0, split=True, days_off=WEEKEND, hours=NINE_TO_FIVE):
    return find_blocks(now=now, deadline=deadline, duration_minutes=duration, busy=list(busy),
                       work_hours=hours, days_off=days_off, buffer_minutes=buffer, allow_split=split)


class AutoSchedule(unittest.TestCase):
    def test_an_empty_calendar_books_the_task_right_away(self):
        self.assertEqual(plan(60, dt(2026, 10, 20, 18)), [(MON, dt(2026, 10, 19, 10))])

    def test_it_books_after_items_already_on_the_calendar(self):
        busy = [(dt(2026, 10, 19, 9), dt(2026, 10, 19, 11))]
        self.assertEqual(plan(60, dt(2026, 10, 20, 18), busy),
                         [(dt(2026, 10, 19, 11), dt(2026, 10, 19, 12))])

    def test_it_keeps_the_buffer_free_around_other_items(self):
        busy = [(dt(2026, 10, 19, 9), dt(2026, 10, 19, 11))]
        self.assertEqual(plan(60, dt(2026, 10, 20, 18), busy, buffer=15),
                         [(dt(2026, 10, 19, 11, 15), dt(2026, 10, 19, 12, 15))])

    def test_it_skips_time_outside_working_hours_and_days_off(self):
        friday_late = dt(2026, 10, 23, 16, 30)
        self.assertEqual(plan(60, dt(2026, 10, 27, 18), now=friday_late),
                         [(dt(2026, 10, 26, 9), dt(2026, 10, 26, 10))])

    def test_a_task_longer_than_the_time_left_has_no_room(self):
        self.assertIsNone(plan(9 * 60, dt(2026, 10, 19, 17)))

    def test_a_task_that_fits_no_single_gap_is_split_across_the_earliest_gaps(self):
        busy = [(dt(2026, 10, 19, 11), dt(2026, 10, 19, 17)),  # Mon and Tue each have only 9-11 free
                (dt(2026, 10, 20, 11), dt(2026, 10, 20, 17))]
        self.assertEqual(plan(4 * 60, dt(2026, 10, 20, 18), busy),
                         [(MON, dt(2026, 10, 19, 11)), (dt(2026, 10, 20, 9), dt(2026, 10, 20, 11))])

    def test_without_splitting_it_waits_for_one_gap_long_enough(self):
        busy = [(dt(2026, 10, 19, 11), dt(2026, 10, 19, 17))]
        self.assertEqual(plan(4 * 60, dt(2026, 10, 20, 18), busy, split=False),
                         [(dt(2026, 10, 20, 9), dt(2026, 10, 20, 13))])

    def test_split_blocks_are_never_shorter_than_30_minutes(self):
        # Mon has 20 free minutes, too short to use; Tue has 50, not enough for 60.
        busy = [(dt(2026, 10, 19, 9, 20), dt(2026, 10, 19, 17))]
        self.assertIsNone(plan(60, dt(2026, 10, 20, 9, 50), busy))

    def test_splitting_leaves_at_least_30_minutes_for_the_last_block(self):
        # Mon and Tue each have 50 free minutes. 50 + 20 would leave a 20-minute block, so it books 40 + 30.
        busy = [(dt(2026, 10, 19, 9, 50), dt(2026, 10, 19, 17))]
        self.assertEqual(plan(70, dt(2026, 10, 20, 9, 50), busy),
                         [(MON, dt(2026, 10, 19, 9, 40)), (dt(2026, 10, 20, 9), dt(2026, 10, 20, 9, 30))])


if __name__ == "__main__":
    unittest.main()
