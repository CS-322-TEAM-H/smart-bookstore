"""Reading Journey integration and access-control tests (SQLite, no GUI needed)."""
import tempfile
import unittest
from pathlib import Path

import database as db


class TestReadingJourney(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous_db, self.previous_data = db.DB_PATH, db.DATA_DIR
        db.DATA_DIR = Path(self.temp.name)
        db.DB_PATH = db.DATA_DIR / "reading_journey.sqlite3"
        db.init_db()
        self.reader = db.create_user("JourneyReader")
        self.other = db.create_user("OtherReader")
        self.book = db.books("Pride and Prejudice")[0]
        self.other_book = db.books("Frankenstein")[0]

    def tearDown(self):
        db.DB_PATH, db.DATA_DIR = self.previous_db, self.previous_data
        self.temp.cleanup()

    def buy(self, user=None, book=None):
        return db.purchase(user or self.reader, (book or self.book)["id"])

    def test_new_customer_starts_with_empty_journey(self):
        self.assertEqual(db.reading_journey(self.reader), [])
        self.assertEqual(db.reading_summary(self.reader), {
            "total": 0, "not_started": 0, "reading": 0,
            "completed": 0, "average_progress": 0.0,
        })

    def test_customer_must_purchase_book_first(self):
        with self.assertRaisesRegex(ValueError, "Purchase"):
            db.add_to_reading_journey(self.reader, self.book["id"])
        self.assertEqual(db.reading_journey(self.reader), [])

    def test_add_purchased_book_without_extra_charge(self):
        self.buy()
        before = db.get_user(user_id=self.reader)["balance_cents"]
        self.assertTrue(db.add_to_reading_journey(self.reader, self.book["id"]))
        self.assertEqual(before, db.get_user(user_id=self.reader)["balance_cents"])
        item, = db.reading_journey(self.reader)
        self.assertEqual(item["title"], "Pride and Prejudice")
        self.assertEqual(item["status"], "Not Started")
        self.assertEqual(item["progress_percent"], 0)

    def test_readding_same_book_is_idempotent(self):
        self.buy()
        self.assertTrue(db.add_to_reading_journey(self.reader, self.book["id"]))
        self.assertFalse(db.add_to_reading_journey(self.reader, self.book["id"]))
        self.assertEqual(len(db.reading_journey(self.reader)), 1)

    def test_progress_updates_status_and_completion_date(self):
        self.buy()
        db.add_to_reading_journey(self.reader, self.book["id"])
        self.assertEqual(db.update_reading_progress(self.reader, self.book["id"], 43), "Reading")
        item, = db.reading_journey(self.reader)
        self.assertEqual(item["progress_percent"], 43)
        self.assertIsNotNone(item["started_at"])
        self.assertIsNone(item["completed_at"])
        self.assertEqual(db.update_reading_progress(self.reader, self.book["id"], 100), "Completed")
        item, = db.reading_journey(self.reader)
        self.assertEqual(item["status"], "Completed")
        self.assertIsNotNone(item["completed_at"])
        self.assertEqual(db.reading_summary(self.reader)["completed"], 1)

    def test_reset_progress_clears_completion_state(self):
        self.buy()
        db.add_to_reading_journey(self.reader, self.book["id"])
        db.update_reading_progress(self.reader, self.book["id"], 100)
        self.assertEqual(db.update_reading_progress(self.reader, self.book["id"], 0), "Not Started")
        item, = db.reading_journey(self.reader)
        self.assertIsNone(item["started_at"])
        self.assertIsNone(item["completed_at"])
        self.assertEqual(db.reading_summary(self.reader)["completed"], 0)

    def test_invalid_progress_values_rejected(self):
        self.buy()
        db.add_to_reading_journey(self.reader, self.book["id"])
        for invalid in (-1, 101, "100", 1.5, True, None):
            with self.subTest(invalid=invalid):
                with self.assertRaises(ValueError):
                    db.update_reading_progress(self.reader, self.book["id"], invalid)
        self.assertEqual(db.reading_journey(self.reader)[0]["progress_percent"], 0)

    def test_unadded_book_cannot_be_modified(self):
        self.buy()
        with self.assertRaisesRegex(ValueError, "Add"):
            db.update_reading_progress(self.reader, self.book["id"], 50)

    def test_customers_cannot_modify_each_others_journey(self):
        self.buy()
        db.add_to_reading_journey(self.reader, self.book["id"])
        with self.assertRaisesRegex(ValueError, "Add"):
            db.update_reading_progress(self.other, self.book["id"], 100)
        self.assertEqual(db.reading_journey(self.other), [])
        self.assertEqual(db.reading_journey(self.reader)[0]["progress_percent"], 0)

    def test_own_journeys_and_summary_are_separate(self):
        db.deposit(self.reader, 2000)
        self.buy(self.reader, self.book)
        self.buy(self.reader, self.other_book)
        self.buy(self.other, self.book)
        db.add_to_reading_journey(self.reader, self.book["id"])
        db.add_to_reading_journey(self.reader, self.other_book["id"])
        db.add_to_reading_journey(self.other, self.book["id"])
        db.update_reading_progress(self.reader, self.book["id"], 100)
        db.update_reading_progress(self.reader, self.other_book["id"], 50)
        result = db.reading_summary(self.reader)
        self.assertEqual((result["total"], result["completed"], result["reading"]), (2, 1, 1))
        self.assertAlmostEqual(result["average_progress"], 75.0)
        self.assertEqual(db.reading_summary(self.other)["total"], 1)
        self.assertEqual(db.reading_summary(self.other)["average_progress"], 0.0)

    def test_superuser_cannot_create_customer_reading_journey(self):
        admin = db.create_user("JourneyAdmin", "SU")
        with self.assertRaisesRegex(ValueError, "active customer"):
            db.add_to_reading_journey(admin, self.book["id"])
        with self.assertRaisesRegex(ValueError, "active customer"):
            db.reading_summary(admin)

    def test_suspended_customer_cannot_change_progress(self):
        self.buy()
        db.add_to_reading_journey(self.reader, self.book["id"])
        with db.connection() as con:
            con.execute("UPDATE users SET suspended=1 WHERE id=?", (self.reader,))
        with self.assertRaisesRegex(ValueError, "active customer"):
            db.update_reading_progress(self.reader, self.book["id"], 50)
        with self.assertRaisesRegex(ValueError, "active customer"):
            db.reading_journey(self.reader)

    def test_reinitializing_db_preserves_journey_and_purchase(self):
        self.buy()
        db.add_to_reading_journey(self.reader, self.book["id"])
        db.update_reading_progress(self.reader, self.book["id"], 80)
        db.init_db()
        self.assertEqual(db.reading_journey(self.reader)[0]["progress_percent"], 80)
        self.assertEqual(len(db.purchase_history(self.reader)), 1)
        self.assertEqual(db.get_user(user_id=self.reader)["username"], "JourneyReader")


if __name__ == "__main__":
    unittest.main()
