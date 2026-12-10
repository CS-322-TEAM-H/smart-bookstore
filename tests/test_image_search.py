"""Run with: python -m unittest discover -s tests -v

The tests use temporary SQLite databases and images; real data is untouched.
"""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

import database as db
import image_search


class TestBookImageSearch(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        db_path = root / "test.sqlite3"
        img_dir = root / "book_images"
        self.db_patch = patch.object(db, "DB_PATH", db_path)
        self.img_patch = patch.object(db, "IMAGE_DIR", img_dir)
        self.db_patch.start()
        self.img_patch.start()
        self.addCleanup(self.db_patch.stop)
        self.addCleanup(self.img_patch.stop)
        db.init_db()
        self.su = db.create_user("demo_superuser", "SU")
        self.rc = db.create_user("demo_customer", "RC")
        self.books = list(db.books())
        self.book_a = self.books[0]["id"]
        self.book_b = self.books[1]["id"]
        self.sample_a = root / "a.png"
        self.sample_b = root / "b.png"
        self.figure = root / "figure.png"
        self._sample(self.sample_a, seed=11)
        self._sample(self.sample_b, seed=73)
        self._sample(self.figure, seed=123)

    @staticmethod
    def _sample(path, seed):
        rng = np.random.default_rng(seed)
        # Many unique visual features for photographic/local image matching.
        img = rng.integers(15, 245, size=(400, 280, 3), dtype=np.uint8)
        cv2.rectangle(img, (15, 15), (266, 385), (10, 20, 190), 5)
        cv2.putText(img, f"Book {seed}", (27, 190), cv2.FONT_HERSHEY_SIMPLEX,
                    1.1, (252, 252, 252), 3)
        ok, encoded = cv2.imencode(".png", img)
        assert ok
        path.write_bytes(encoded.tobytes())

    def test_upload_saves_file_and_metadata(self):
        image_id = db.add_book_image(self.su, self.book_a, "Cover", self.sample_a, "Front cover")
        stored = db.list_book_images(self.book_a)
        self.assertEqual(len(stored), 1)
        self.assertEqual(stored[0]["id"], image_id)
        self.assertEqual(stored[0]["kind"], "Cover")
        self.assertEqual(stored[0]["caption"], "Front cover")
        self.assertTrue(db.image_path(stored[0]["stored_filename"]).exists())
        self.assertNotEqual(stored[0]["stored_filename"], self.sample_a.name)

    def test_superuser_only_upload_and_remove(self):
        with self.assertRaises(ValueError):
            db.add_book_image(self.rc, self.book_a, "Cover", self.sample_a)
        self.assertEqual(db.list_book_images(), [])
        image_id = db.add_book_image(self.su, self.book_a, "Cover", self.sample_a)
        with self.assertRaises(ValueError):
            db.remove_book_image(self.rc, image_id)
        self.assertEqual(len(db.list_book_images()), 1)

    def test_identical_cover_is_found(self):
        db.add_book_image(self.su, self.book_a, "Cover", self.sample_a)
        found = db.search_book_images(self.sample_a)
        self.assertEqual(found[0]["book_id"], self.book_a)
        self.assertEqual(found[0]["kind"], "Cover")
        self.assertGreaterEqual(found[0]["similarity"], 90)

    def test_resize_and_jpeg_still_match(self):
        db.add_book_image(self.su, self.book_a, "Cover", self.sample_a)
        img = image_search.read_image(self.sample_a)
        resized = cv2.resize(img, (220, 315), interpolation=cv2.INTER_AREA)
        jpeg = self.sample_a.parent / "query.jpeg"
        ok, encoded = cv2.imencode(".jpg", resized, [cv2.IMWRITE_JPEG_QUALITY, 85])
        self.assertTrue(ok)
        jpeg.write_bytes(encoded.tobytes())
        matches = db.search_book_images(jpeg)
        self.assertTrue(matches)
        self.assertEqual(matches[0]["book_id"], self.book_a)

    def test_figure_image_is_searchable(self):
        db.add_book_image(self.su, self.book_b, "Figure", self.figure, "Laboratory illustration")
        result = db.search_book_images(self.figure)
        self.assertEqual(result[0]["book_id"], self.book_b)
        self.assertEqual(result[0]["kind"], "Figure")

    def test_unknown_image_is_not_mistaken_for_known_cover(self):
        db.add_book_image(self.su, self.book_a, "Cover", self.sample_a)
        self.assertEqual(db.search_book_images(self.sample_b), [])

    def test_no_reference_returns_empty_matches(self):
        self.assertEqual(db.search_book_images(self.sample_a), [])

    def test_deletion_removes_reference_and_file(self):
        image_id = db.add_book_image(self.su, self.book_a, "Cover", self.sample_a)
        image = db.list_book_images(self.book_a)[0]
        filepath = db.image_path(image["stored_filename"])
        db.remove_book_image(self.su, image_id)
        self.assertFalse(filepath.exists())
        self.assertEqual(db.search_book_images(self.sample_a), [])

    def test_invalid_files_and_kinds_are_rejected(self):
        textfile = self.sample_a.parent / "bad.png"
        textfile.write_text("not an image")
        with self.assertRaises(ValueError):
            db.add_book_image(self.su, self.book_a, "Cover", textfile)
        with self.assertRaises(ValueError):
            db.add_book_image(self.su, self.book_a, "Poster", self.sample_a)
        with self.assertRaises(ValueError):
            db.add_book_image(self.su, self.book_a, "Cover", self.sample_a, "x" * 181)

    def test_filename_traversal_rejected(self):
        for bad in ("../passwd", "evil.png", "a" * 30 + "z!.png"):
            with self.assertRaises(ValueError):
                db.image_path(bad)

    def test_same_book_multiple_images_lists_once(self):
        db.add_book_image(self.su, self.book_a, "Cover", self.sample_a)
        db.add_book_image(self.su, self.book_a, "Figure", self.sample_a)
        self.assertEqual(len(db.search_book_images(self.sample_a)), 1)

    def test_restarting_database_does_not_erase_images_or_journeys(self):
        db.add_book_image(self.su, self.book_a, "Cover", self.sample_a)
        db.purchase(self.rc, self.book_a)
        db.add_to_reading_journey(self.rc, self.book_a)
        db.init_db()
        self.assertEqual(len(db.list_book_images(self.book_a)), 1)
        self.assertEqual(len(db.reading_journey(self.rc)), 1)

    def test_thumbnail_returns_png_for_tkinter(self):
        import base64
        encoded = image_search.preview_png_base64(self.sample_a, 100, 100)
        png_data = base64.b64decode(encoded)
        self.assertTrue(png_data.startswith(b"\x89PNG\r\n\x1a\n"))


if __name__ == "__main__":
    unittest.main()
