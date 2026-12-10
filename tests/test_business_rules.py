"""Extra tests for Lumina bookstore's existing purchase, wallet, VIP and review rules.
Run from repository root: python -m unittest discover -s tests -v
"""
import tempfile
import unittest
from pathlib import Path
import database as db


class TestBookstoreBusinessRules(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.previous_db = db.DB_PATH
        self.previous_data = db.DATA_DIR
        db.DATA_DIR = Path(self.temp.name)
        db.DB_PATH = db.DATA_DIR / "business_rules.sqlite3"
        db.init_db()

    def tearDown(self):
        db.DB_PATH = self.previous_db
        db.DATA_DIR = self.previous_data
        self.temp.cleanup()

    def test_four_purchases_promote_customer_to_vip(self):
        uid = db.create_user("VipAfterFour")
        db.deposit(uid, 10000)
        book = db.books("Pride and Prejudice")[0]
        for _ in range(3):
            db.purchase(uid, book["id"])
        self.assertEqual(db.get_user(user_id=uid)["role"], "RC")
        db.purchase(uid, book["id"])
        self.assertEqual(db.get_user(user_id=uid)["role"], "VC")

    def test_vip_receives_ten_percent_discount(self):
        uid = db.create_user("VipDiscount")
        db.deposit(uid, 10000)
        book = db.books("Pride and Prejudice")[0]
        for _ in range(4):
            db.purchase(uid, book["id"])
        result = db.purchase(uid, book["id"])
        self.assertEqual(result["price_cents"], 855)
        self.assertEqual(result["fine_cents"], 0)

    def test_insufficient_funds_adds_fine_and_suspends(self):
        uid = db.create_user("FineCheck")
        first = db.books("Sherlock")[0]  # $12.50
        second = db.books("Frankenstein")[0]  # $11.00
        db.purchase(uid, first["id"])
        receipt = db.purchase(uid, second["id"])
        self.assertEqual(receipt["fine_cents"], 100)
        self.assertEqual(receipt["balance_cents"], -450)
        self.assertTrue(receipt["suspended"])
        with self.assertRaises(ValueError):
            db.purchase(uid, first["id"])
        db.admin_reopen(uid, 500)
        self.assertEqual(db.get_user(user_id=uid)["balance_cents"], 50)
        self.assertFalse(db.get_user(user_id=uid)["suspended"])

    def test_out_of_stock_purchase_is_rejected_without_charge(self):
        uid = db.create_user("StockCheck")
        book = db.books("Frankenstein")[0]
        with db.connection() as con:
            con.execute("UPDATE books SET stock=0 WHERE id=?", (book["id"],))
        with self.assertRaises(ValueError):
            db.purchase(uid, book["id"])
        self.assertEqual(db.get_user(user_id=uid)["balance_cents"], 2000)
        self.assertEqual(len(db.purchase_history(uid)), 0)

    def test_verified_rating_counts_twice(self):
        buyer = db.create_user("RatingBuyer")
        book = db.books("Pride and Prejudice")[0]
        db.purchase(buyer, book["id"])
        db.add_review(book["id"], buyer, "", 5, "Loved it")
        db.add_review(book["id"], None, "Guest", 1, "Not for me")
        average, count = db.avg_rating(book["id"])
        self.assertEqual(count, 2)
        self.assertAlmostEqual(average, 11 / 3)

    def test_three_blocked_comments_suspend_registered_customer(self):
        uid = db.create_user("ReviewWarnings")
        book = db.books("Frankenstein")[0]
        for _ in range(3):
            blocked = db.add_review(book["id"], uid, "", 4, "spam spam scam idiot")
            self.assertTrue(blocked)
        user = db.get_user(user_id=uid)
        self.assertEqual(user["warning_count"], 3)
        self.assertTrue(user["suspended"])
        self.assertEqual(db.avg_rating(book["id"]), (0.0, 0))


if __name__ == "__main__":
    unittest.main()
