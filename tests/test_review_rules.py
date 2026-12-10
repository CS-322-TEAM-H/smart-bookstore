"""New moderation and ordering-rule tests for Lumina Smart Bookstore."""
import tempfile
import unittest
from pathlib import Path
import database as db


class TestReviewRules(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous_db, self.previous_data = db.DB_PATH, db.DATA_DIR
        db.DATA_DIR = Path(self.temp.name)
        db.DB_PATH = db.DATA_DIR / "review_rules.sqlite3"
        db.init_db()
        self.book_id = db.books("Frankenstein")[0]["id"]

    def tearDown(self):
        db.DB_PATH, db.DATA_DIR = self.previous_db, self.previous_data
        self.temp.cleanup()

    def test_superuser_adds_and_removes_taboo_word(self):
        admin = db.create_user("MyAdmin", "SU")
        db.add_taboo_word(admin, "rude")
        self.assertIn("rude", db.list_taboo_words())
        self.assertFalse(db.add_review(self.book_id, None, "Guest", 3, "Rude, but the ending was good!"))
        self.assertEqual(db.reviews_for_book(self.book_id)[0]["body"], "****, but the ending was good!")
        db.remove_taboo_word(admin, "rude")
        db.init_db()  # A restart must not bring deleted words back.
        self.assertNotIn("rude", db.list_taboo_words())

    def test_regular_customer_cannot_edit_taboo_words(self):
        customer = db.create_user("CustomerA")
        with self.assertRaises(ValueError):
            db.add_taboo_word(customer, "rude")
        with self.assertRaises(ValueError):
            db.remove_taboo_word(customer, "spam")

    def test_four_occurrences_block_comment_but_three_get_masked(self):
        self.assertFalse(db.add_review(self.book_id, None, "A", 5, "Spam, SCAM! idiot?"))
        self.assertEqual(db.reviews_for_book(self.book_id)[0]["body"], "****, ****! *****?")
        self.assertTrue(db.add_review(self.book_id, None, "A", 5, "spam, scam! idiot? spam."))
        self.assertEqual(db.avg_rating(self.book_id)[1], 1)  # blocked is not rated

    def test_guest_warning_count_ignores_nickname_case(self):
        for nickname in ("Reader", "reader"):
            self.assertTrue(db.add_review(self.book_id, None, nickname, 1, "spam scam idiot spam"))
        self.assertEqual(db.get_guest_warning_count("READER"), 2)

    def test_four_high_reviews_add_book_to_to_order(self):
        for i in range(4):
            db.add_review(self.book_id, None, f"A{i}", 5, "Great book")
        decision = db.book_order_status(self.book_id)
        self.assertEqual(decision["status"], "to_order")
        self.assertEqual(decision["review_count"], 4)
        self.assertIn(self.book_id, [b["book_id"] for b in db.book_order_lists()["to_order"]])

    def test_four_low_reviews_add_book_to_no_order(self):
        for i in range(4):
            db.add_review(self.book_id, None, f"L{i}", 1, "Poor story")
        self.assertEqual(db.book_order_status(self.book_id)["status"], "no_order")
        self.assertIn(self.book_id, [b["book_id"] for b in db.book_order_lists()["no_order"]])

    def test_order_threshold_is_strict_and_requires_four_reviews(self):
        for i in range(3):
            db.add_review(self.book_id, None, f"H{i}", 5, "Good")
        self.assertEqual(db.book_order_status(self.book_id)["status"], "undecided")
        db.add_review(self.book_id, None, "H3", 4, "Good")
        self.assertEqual(db.book_order_status(self.book_id)["status"], "to_order")
        # Equal to 4.0 does not qualify (>4 is required).
        other = db.books("Pride and Prejudice")[0]["id"]
        for i in range(4):
            db.add_review(other, None, f"M{i}", 4, "Fine")
        self.assertEqual(db.book_order_status(other)["status"], "undecided")

    def test_blocked_review_demotes_vip(self):
        customer = db.create_user("VIPdemote")
        db.deposit(customer, 10000)
        for _ in range(4):
            db.purchase(customer, self.book_id)
        self.assertEqual(db.get_user(user_id=customer)["role"], "VC")
        self.assertTrue(db.add_review(self.book_id, customer, "", 5, "spam scam idiot spam"))
        user = db.get_user(user_id=customer)
        self.assertEqual(user["role"], "RC")
        self.assertEqual(user["warning_count"], 1)

    def test_suspended_customer_cannot_post_review(self):
        customer = db.create_user("Suspended")
        for _ in range(3):
            db.add_review(self.book_id, customer, "", 5, "spam scam idiot spam")
        with self.assertRaises(ValueError):
            db.add_review(self.book_id, customer, "", 5, "Good")


if __name__ == "__main__":
    unittest.main()
