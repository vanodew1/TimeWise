"""Modules 2 and 3 against a real SQL Server: events, tasks, and the booking transaction.

Run from the repo root: TIMEWISE_TEST_CONN="..." python app/test_items.py   (see testdb.py)
"""
import sys
import unittest
from datetime import date, datetime, time, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import accounts  # noqa: E402
import items  # noqa: E402
from items import ItemError  # noqa: E402
from testdb import fresh_db, needs_db  # noqa: E402

MON = date.today() - timedelta(days=date.today().weekday())  # the sample data is built around this week
NEXT_MON = MON + timedelta(days=7)
ALI, SARA, AHMED = 2, 3, 4


def at(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute))


def titles(conn, owner, monday):
    return [(b.title, b.start_at) for b in items.week(conn, owner, monday)]


@needs_db
class BookingTransaction(unittest.TestCase):
    """The transaction screen: CalendarItem + Task + TimeBlocks saved together, or not at all."""

    def setUp(self):
        self.conn = fresh_db()
        self.ali = accounts.load_user(self.conn, ALI)
        self.sara = accounts.load_user(self.conn, SARA)

    def test_auto_schedule_books_the_earliest_free_time_inside_working_hours(self):
        # Next Monday Ali has the CS355 lecture 11:00-12:30; he works 8-18 with a 15-minute buffer.
        blocks = items.plan_task(self.conn, ALI, at(NEXT_MON, 18), 180, False, start=at(NEXT_MON, 8))
        self.assertEqual(blocks, [(at(NEXT_MON, 12, 45), at(NEXT_MON, 15, 45))])

    def test_a_confirmed_plan_is_committed_and_shows_on_the_calendar(self):
        deadline = at(NEXT_MON + timedelta(days=1), 17)
        blocks = items.plan_task(self.conn, ALI, deadline, 600, True, start=at(NEXT_MON, 8))
        item_id = items.book_task(self.conn, self.ali, ALI, "Write thesis chapter", deadline, 600, "High", 2, blocks)
        task = items.load_task(self.conn, item_id)
        self.assertEqual((task.status, task.created_by, len(task.blocks)), ("Scheduled", "Ali Raza", 3))  # Mon 8-10:45, Mon 12:45-18, Tue 8-10
        self.assertEqual(sum((e - s for _, s, e, _ in task.blocks), timedelta()), timedelta(hours=10))
        self.assertIn(("Write thesis chapter", blocks[0][0]), titles(self.conn, ALI, NEXT_MON))

    def test_a_clashing_block_rolls_back_the_whole_task(self):
        before = titles(self.conn, ALI, NEXT_MON)
        clash = [(at(NEXT_MON, 11, 30), at(NEXT_MON, 12, 30))]  # on top of the CS355 lecture
        with self.assertRaisesRegex(ItemError, "overlaps 'CS355 lecture'.*rolled back"):
            items.book_task(self.conn, self.ali, ALI, "Clashing task", at(NEXT_MON, 18), 60, "Low", 1, clash)
        self.assertEqual(titles(self.conn, ALI, NEXT_MON), before)
        self.assertFalse(any(t == "Clashing task" for t, _ in titles(self.conn, ALI, NEXT_MON)))

    def test_a_failure_after_the_first_good_block_saves_none_of_them(self):
        before = titles(self.conn, ALI, NEXT_MON)
        blocks = [(at(NEXT_MON, 8), at(NEXT_MON, 9)), (at(NEXT_MON, 17), at(NEXT_MON, 18))]  # 2nd is past the deadline
        with self.assertRaisesRegex(ItemError, "Block 2 ends after the deadline"):
            items.book_task(self.conn, self.ali, ALI, "Half good", at(NEXT_MON, 17), 120, "Low", 1, blocks)
        self.assertEqual(titles(self.conn, ALI, NEXT_MON), before)

    def test_a_picked_time_in_the_past_is_refused(self):
        past = datetime.now() - timedelta(days=1)
        with self.assertRaisesRegex(ItemError, "can't start in the past"):
            items.book_task(self.conn, self.ali, ALI, "Yesterday", at(NEXT_MON, 17), 30, "Low", None,
                            [(past, past + timedelta(minutes=30))])

    def test_a_missed_task_can_still_be_renamed(self):
        items.book_task(self.conn, self.ali, ALI, "Expense claim (late)", items.load_task(self.conn, 204).deadline,
                        30, "Low", 1, [], item_id=204)
        self.assertEqual(items.load_task(self.conn, 204).title, "Expense claim (late)")

    def test_a_finished_task_has_nothing_left_to_plan(self):
        with self.assertRaisesRegex(ItemError, "Nothing is left to book"):
            items.plan_task(self.conn, ALI, at(NEXT_MON, 17), 120, True, item_id=202)  # its 2 hours are done

    def test_a_task_that_does_not_fit_is_kept_unscheduled(self):
        deadline = at(NEXT_MON, 12)
        self.assertIsNone(items.plan_task(self.conn, ALI, deadline, 8 * 60, True, start=at(NEXT_MON, 8)))
        item_id = items.book_task(self.conn, self.ali, ALI, "Too big", deadline, 8 * 60, "Medium", None, [])
        self.assertEqual(items.load_task(self.conn, item_id).status, "Unscheduled")

    def test_bad_input_is_refused_before_anything_is_saved(self):
        for args, message in [(("", at(NEXT_MON, 17), 60, "Low"), "title"),
                              (("Old", datetime(2020, 1, 1), 60, "Low"), "already passed"),
                              (("Zero", at(NEXT_MON, 17), 0, "Low"), "more than 0"),
                              (("Odd", at(NEXT_MON, 17), 60, "Urgent"), "priority")]:
            with self.subTest(message), self.assertRaisesRegex(ItemError, message):
                items.book_task(self.conn, self.ali, ALI, *args, None, [])

    def test_only_the_owner_or_an_edit_delegate_can_book_on_a_calendar(self):
        with self.assertRaisesRegex(ItemError, "permission"):
            items.book_task(self.conn, self.ali, AHMED, "Sneaky", at(NEXT_MON, 17), 30, "Low", None, [])
        item_id = items.book_task(self.conn, self.sara, AHMED, "Book flights", at(NEXT_MON, 17), 30, "Low", None, [])
        self.assertEqual(items.load_task(self.conn, item_id).created_by, "Sara Khan")

    def test_rescheduling_keeps_finished_blocks_and_books_the_rest(self):
        # Sample task 201 "Finish quarterly report": 4h, block 1 (2h) done, block 2 not.
        task = items.load_task(self.conn, 201)
        deadline = at(NEXT_MON + timedelta(days=4), 18)
        blocks = items.plan_task(self.conn, ALI, deadline, task.duration_minutes, True,
                                 start=at(NEXT_MON, 8), item_id=201)
        self.assertEqual(sum((e - s for s, e in blocks), timedelta()), timedelta(hours=2))
        items.book_task(self.conn, self.ali, ALI, task.title, deadline, 240, "High", 1, blocks, item_id=201)
        after = items.load_task(self.conn, 201)
        self.assertEqual([(no, done) for no, _, _, done in after.blocks], [(1, True), (2, False)])
        self.assertEqual(after.blocks[1][1], blocks[0][0])


@needs_db
class EventsAndTasks(unittest.TestCase):
    def setUp(self):
        self.conn = fresh_db()
        self.ali = accounts.load_user(self.conn, ALI)

    def test_the_week_lists_the_sample_items_in_time_order(self):
        week = items.week(self.conn, ALI, MON)
        self.assertEqual([b.title for b in week[:3]], ["Team sync", "CS355 lecture", "DB project report"])
        self.assertEqual({b.item_type for b in week}, {"Event", "Task"})

    def test_a_weekly_event_makes_one_event_on_each_chosen_day(self):
        first = items.add_event(self.conn, self.ali, ALI, "Arabic class", NEXT_MON, time(16), time(17), "Room 9", 2,
                                repeat_days={2, 4}, until=NEXT_MON + timedelta(days=13))
        starts = [s for t, s in titles(self.conn, ALI, NEXT_MON) + titles(self.conn, ALI, NEXT_MON + timedelta(7))
                  if t == "Arabic class"]
        self.assertEqual([s.date() for s in starts],
                         [NEXT_MON + timedelta(days=d) for d in (1, 3, 8, 10)])
        self.assertEqual(items.load_event(self.conn, first).repeat_days, {2, 4})

    def test_editing_one_event_of_a_series_leaves_the_others(self):
        first = items.add_event(self.conn, self.ali, ALI, "Swim", NEXT_MON, time(7), time(7, 45), "", 4,
                                repeat_days={1, 3, 5}, until=NEXT_MON + timedelta(days=4))
        items.update_event(self.conn, self.ali, first, "Swim (pool closed)", NEXT_MON, time(7), time(7, 30))
        swims = [t for t, _ in titles(self.conn, ALI, NEXT_MON) if t.startswith("Swim")]
        self.assertEqual(swims, ["Swim (pool closed)", "Swim", "Swim"])
        self.assertEqual(items.load_event(self.conn, first).repeat_days, set())  # it left the series

    def test_editing_and_deleting_this_and_future_events(self):
        first = items.add_event(self.conn, self.ali, ALI, "Standup", NEXT_MON, time(8), time(8, 15), "", 1,
                                repeat_days={1, 2, 3, 4, 5}, until=NEXT_MON + timedelta(days=4))
        wednesday = next(b.item_id for b in items.week(self.conn, ALI, NEXT_MON)
                         if b.title == "Standup" and b.start_at.date() == NEXT_MON + timedelta(days=2))
        items.update_event(self.conn, self.ali, wednesday, "Standup", NEXT_MON + timedelta(days=2),
                           time(8, 30), time(8, 45), future=True)
        times = [s.time() for t, s in titles(self.conn, ALI, NEXT_MON) if t == "Standup"]
        self.assertEqual(times, [time(8), time(8), time(8, 30), time(8, 30), time(8, 30)])
        items.delete_item(self.conn, self.ali, wednesday, future=True)
        self.assertEqual(len([t for t, _ in titles(self.conn, ALI, NEXT_MON) if t == "Standup"]), 2)
        items.delete_item(self.conn, self.ali, first)
        self.assertEqual(len([t for t, _ in titles(self.conn, ALI, NEXT_MON) if t == "Standup"]), 1)

    def test_an_event_must_end_after_it_starts(self):
        with self.assertRaisesRegex(ItemError, "end after it starts"):
            items.add_event(self.conn, self.ali, ALI, "Backwards", NEXT_MON, time(10), time(9))

    def test_clashes_list_what_overlaps(self):
        self.assertEqual([c[0] for c in items.clashes(self.conn, ALI, at(MON, 9, 45), at(MON, 11, 15))],
                         ["Team sync", "CS355 lecture"])

    def test_marking_every_block_done_completes_the_task(self):
        wed = NEXT_MON + timedelta(days=2)
        task_id = items.book_task(self.conn, self.ali, ALI, "Two parts", at(wed, 18), 120, "Low", None,
                                  [(at(wed, 8), at(wed, 9)), (at(wed, 9, 30), at(wed, 10, 30))])
        items.mark_done(self.conn, self.ali, task_id, 1)
        self.assertEqual(items.load_task(self.conn, task_id).status, "Scheduled")
        items.mark_done(self.conn, self.ali, task_id)
        self.assertEqual(items.load_task(self.conn, task_id).status, "Completed")

    def test_splitting_a_block_makes_two_halves(self):
        items.split_block(self.conn, self.ali, 201, 2)  # 2 hours
        blocks = items.load_task(self.conn, 201).blocks
        lengths = sorted(e - s for _, s, e, _ in blocks)
        self.assertEqual(lengths, [timedelta(hours=1), timedelta(hours=1), timedelta(hours=2)])

    def test_status_follows_blocks_and_deadline(self):
        self.assertEqual(items.load_task(self.conn, 203).status, "Unscheduled")
        self.assertEqual(items.load_task(self.conn, 204).status, "Missed")

    def test_overloaded_days_compare_booked_time_with_working_time(self):
        thu = NEXT_MON + timedelta(days=3)  # Ali works 8-18: 10 hours
        items.book_task(self.conn, self.ali, ALI, "Long day", at(thu, 23), 9 * 60, "Low", None, [(at(thu, 8), at(thu, 17))])
        self.assertNotIn(thu, [d for d, _, _ in items.overloaded_days(self.conn, ALI, NEXT_MON)])
        items.add_event(self.conn, self.ali, ALI, "Evening talk", thu, time(19), time(21))
        self.assertIn((thu, 11 * 60, 10 * 60), items.overloaded_days(self.conn, ALI, NEXT_MON))


if __name__ == "__main__":
    unittest.main()
