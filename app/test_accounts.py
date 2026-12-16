"""Module 1, Accounts, against a real SQL Server database.

Run from the repo root: TIMEWISE_TEST_CONN="..." python app/test_accounts.py   (see testdb.py)
"""
import sys
import unittest
from datetime import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import accounts  # noqa: E402
from accounts import AccountError  # noqa: E402
from testdb import fresh_db, needs_db  # noqa: E402

PASSWORD = "TimeWise1!"


@needs_db
class Accounts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_db()

    def test_each_role_logs_in_with_the_sample_password(self):
        self.assertEqual(accounts.log_in(self.conn, "admin@timewise.com", PASSWORD).role, "Admin")
        sara = accounts.log_in(self.conn, " Sara@Example.com ", PASSWORD)
        self.assertTrue(sara.is_power_user)
        ali = accounts.log_in(self.conn, "ali@example.com", PASSWORD)
        self.assertEqual((ali.name, ali.role, ali.is_power_user), ("Ali Raza", "General", False))

    def test_a_wrong_password_is_refused(self):
        with self.assertRaisesRegex(AccountError, "don't match"):
            accounts.log_in(self.conn, "ali@example.com", "wrong password")

    def test_suspended_and_unverified_accounts_cannot_log_in(self):
        with self.assertRaisesRegex(AccountError, "suspended"):
            accounts.log_in(self.conn, "hamza@example.com", PASSWORD)
        with self.assertRaisesRegex(AccountError, "Verify your email"):
            accounts.log_in(self.conn, "maryam@example.com", PASSWORD)

    def test_sign_up_verify_then_log_in_as_a_general_user(self):
        code = accounts.register(self.conn, "Nida Hassan", "nida@example.com", "goodpass1", "goodpass1")
        with self.assertRaisesRegex(AccountError, "Verify your email"):
            accounts.log_in(self.conn, "nida@example.com", "goodpass1")
        accounts.verify_email(self.conn, "nida@example.com", code)
        user = accounts.log_in(self.conn, "nida@example.com", "goodpass1")
        self.assertEqual((user.name, user.role), ("Nida Hassan", "General"))

    def test_a_wrong_or_used_code_does_not_verify(self):
        code = accounts.register(self.conn, "Kamran Ali", "kamran@example.com", "goodpass1", "goodpass1")
        wrong = "000000" if code != "000000" else "111111"
        with self.assertRaisesRegex(AccountError, "code is wrong"):
            accounts.verify_email(self.conn, "kamran@example.com", wrong)
        accounts.verify_email(self.conn, "kamran@example.com", code)
        with self.assertRaisesRegex(AccountError, "code is wrong"):
            accounts.verify_email(self.conn, "kamran@example.com", code)

    def test_register_checks_its_input(self):
        cases = [("", "x@example.com", "goodpass1", "goodpass1", "full name"),
                 ("A B", "not-an-email", "goodpass1", "goodpass1", "email address"),
                 ("A B", "ab@example.com", "short", "short", "8 characters"),
                 ("A B", "ab@example.com", "goodpass1", "goodpass2", "don't match"),
                 ("A B", "ALI@example.com", "goodpass1", "goodpass1", "already has an account")]
        for name, email, pw, confirm, message in cases:
            with self.subTest(message), self.assertRaisesRegex(AccountError, message):
                accounts.register(self.conn, name, email, pw, confirm)

    def test_forgot_password_sets_a_new_one(self):
        code = accounts.request_reset(self.conn, "bilal@example.com")
        accounts.reset_password(self.conn, "bilal@example.com", code, "brandnew99", "brandnew99")
        self.assertEqual(accounts.log_in(self.conn, "bilal@example.com", "brandnew99").name, "Bilal Ahmed")
        with self.assertRaises(AccountError):
            accounts.log_in(self.conn, "bilal@example.com", PASSWORD)

    def test_a_verify_code_cannot_reset_a_password(self):
        code = accounts.resend_code(self.conn, "zainab@example.com", "Verify")
        with self.assertRaisesRegex(AccountError, "code is wrong"):
            accounts.reset_password(self.conn, "zainab@example.com", code, "brandnew99", "brandnew99")


@needs_db
class PersonalSettings(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.conn = fresh_db()

    def test_a_user_without_settings_follows_the_admin_defaults(self):
        rules = accounts.work_rules(self.conn, 3)  # Sara
        self.assertEqual((rules.work_start, rules.work_end, rules.buffer_minutes, rules.days_off),
                         (time(9), time(17), 10, {6, 7}))

    def test_saved_settings_replace_the_defaults_and_blank_goes_back(self):
        accounts.save_settings(self.conn, 6, time(7), time(15), 0, {5, 6, 7})
        rules = accounts.work_rules(self.conn, 6)
        self.assertEqual((rules.work_start, rules.work_end, rules.buffer_minutes, rules.days_off),
                         (time(7), time(15), 0, {5, 6, 7}))
        accounts.save_settings(self.conn, 6, None, None, None, None)
        rules = accounts.work_rules(self.conn, 6)
        self.assertEqual((rules.work_start, rules.buffer_minutes, rules.days_off), (time(9), 10, {6, 7}))

    def test_bad_settings_are_refused_and_nothing_changes(self):
        for args, message in [((time(17), time(9), 10, None), "before work end"),
                              ((time(9), None, 10, None), "both"),
                              ((None, None, 500, None), "between 0 and 120"),
                              ((None, None, None, set(range(1, 8))), "working day")]:
            with self.subTest(message), self.assertRaisesRegex(AccountError, message):
                accounts.save_settings(self.conn, 2, *args)
        self.assertEqual(accounts.work_rules(self.conn, 2).work_start, time(8))


if __name__ == "__main__":
    unittest.main()
