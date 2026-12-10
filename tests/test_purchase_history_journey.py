"""Regression tests for adding a selection from Account > Purchase History."""
import tempfile
import unittest
from pathlib import Path

import database as db


class TestPurchaseHistoryReadingJourney(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.old_db, self.old_data = db.DB_PATH, db.DATA_DIR
        db.DATA_DIR = Path(self.temp.name)
        db.DB_PATH = db.DATA_DIR / "purchase_history.sqlite3"
        db.init_db()
        self.customer = db.create_user("AccountHistoryTester")
        self.book = db.books("Pride and Prejudice")[0]

    def tearDown(self):
        db.DB_PATH, db.DATA_DIR = self.old_db, self.old_data
        self.temp.cleanup()

    def test_purchase_history_provides_book_id_for_journey(self):
        db.purchase(self.customer, self.book["id"])
        history = db.purchase_history(self.customer)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["book_id"], self.book["id"])
        self.assertTrue(db.add_to_reading_journey(self.customer, history[0]["book_id"]))
        self.assertEqual(db.reading_journey(self.customer)[0]["book_id"], self.book["id"])

    def test_repeat_purchase_does_not_duplicate_journey(self):
        db.deposit(self.customer, 10000)
        db.purchase(self.customer, self.book["id"])
        db.purchase(self.customer, self.book["id"])
        history = db.purchase_history(self.customer)
        self.assertEqual(len(history), 2)
        self.assertTrue(all(r["book_id"] == self.book["id"] for r in history))
        self.assertTrue(db.add_to_reading_journey(self.customer, history[0]["book_id"]))
        self.assertFalse(db.add_to_reading_journey(self.customer, history[1]["book_id"]))
        self.assertEqual(len(db.reading_journey(self.customer)), 1)


if __name__ == "__main__":
    unittest.main()
