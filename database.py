"""Local SQLite storage for the Lumina desktop GUI prototype.

This module is intentionally self-contained so the team can later replace its
functions with calls to the main smart-bookstore backend.
"""
from __future__ import annotations

import sqlite3
import re
from uuid import uuid4

import image_search
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "lumina_demo.sqlite3"
IMAGE_DIR = DATA_DIR / "book_images"


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connection():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init_db():
    with connection() as con:
        # Only seed defaults the first time this table is created. Deleted words stay deleted.
        taboo_table_exists = bool(con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='taboo_words'"
        ).fetchone())
        con.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                role TEXT NOT NULL CHECK(role IN ('RC','VC','SU')),
                balance_cents INTEGER NOT NULL DEFAULT 2000,
                suspended INTEGER NOT NULL DEFAULT 0,
                warning_count INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS face_profiles (
                user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
                profile_path TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS books (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL, author TEXT NOT NULL,
                category TEXT NOT NULL, year INTEGER NOT NULL,
                price_cents INTEGER NOT NULL CHECK(price_cents >= 0),
                stock INTEGER NOT NULL CHECK(stock >= 0),
                description TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS views (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id INTEGER NOT NULL REFERENCES books(id),
                user_id INTEGER REFERENCES users(id),
                viewed_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS purchases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id INTEGER NOT NULL REFERENCES books(id),
                user_id INTEGER NOT NULL REFERENCES users(id),
                paid_cents INTEGER NOT NULL,
                fine_cents INTEGER NOT NULL,
                purchased_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id INTEGER NOT NULL REFERENCES books(id),
                user_id INTEGER REFERENCES users(id),
                guest_name TEXT,
                stars INTEGER NOT NULL CHECK(stars BETWEEN 1 AND 5),
                body TEXT NOT NULL,
                verified INTEGER NOT NULL,
                blocked INTEGER NOT NULL,
                created_at TEXT NOT NULL
            );
            -- Admin-uploaded local covers and book illustrations.
            -- New installs and existing SQLite databases both get this table.
            CREATE TABLE IF NOT EXISTS book_images (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                book_id INTEGER NOT NULL REFERENCES books(id) ON DELETE CASCADE,
                kind TEXT NOT NULL CHECK(kind IN ('Cover','Figure')),
                stored_filename TEXT NOT NULL UNIQUE,
                original_filename TEXT NOT NULL,
                caption TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_book_images_book ON book_images(book_id);

            CREATE TABLE IF NOT EXISTS taboo_words (
                word TEXT PRIMARY KEY COLLATE NOCASE,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS guest_warnings (
                nickname TEXT PRIMARY KEY COLLATE NOCASE,
                warning_count INTEGER NOT NULL DEFAULT 0
            );
            -- Each customer has at most one reading journey; existing customers
            -- are migrated automatically when they first add a purchased book.
            CREATE TABLE IF NOT EXISTS reading_journeys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS reading_journey_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                journey_id INTEGER NOT NULL REFERENCES reading_journeys(id) ON DELETE CASCADE,
                book_id INTEGER NOT NULL REFERENCES books(id),
                status TEXT NOT NULL DEFAULT 'Not Started'
                    CHECK(status IN ('Not Started', 'Reading', 'Completed')),
                progress_percent INTEGER NOT NULL DEFAULT 0
                    CHECK(progress_percent BETWEEN 0 AND 100),
                added_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                started_at TEXT,
                completed_at TEXT,
                UNIQUE(journey_id, book_id)
            );
        """)
        if "archived" not in {r[1] for r in con.execute("PRAGMA table_info(books)")}:
            con.execute("ALTER TABLE books ADD COLUMN archived INTEGER NOT NULL DEFAULT 0")
        if not taboo_table_exists:
            con.executemany(
                "INSERT INTO taboo_words(word,created_at) VALUES(?,?)",
                [(word, timestamp()) for word in ("spam", "scam", "idiot")],
            )
        count = con.execute("SELECT COUNT(*) FROM books").fetchone()[0]
        if not count and not con.execute("SELECT 1 FROM sqlite_sequence WHERE name='books'").fetchone():
            con.executemany(
                "INSERT INTO books(title, author, category, year, price_cents, stock, description) "
                "VALUES(?,?,?,?,?,?,?)",
                SAMPLE_BOOKS,
            )


SAMPLE_BOOKS = [
    ("Pride and Prejudice", "Jane Austen", "Literature", 1813, 950, 8, "A classic novel about family, pride, and first impressions."),
    ("Frankenstein", "Mary Shelley", "Science Fiction", 1818, 1100, 7, "A scientist creates life and confronts the consequences."),
    ("Alice's Adventures in Wonderland", "Lewis Carroll", "Fantasy", 1865, 800, 10, "Alice discovers a curious world of unusual characters."),
    ("The Adventures of Sherlock Holmes", "Arthur Conan Doyle", "Mystery", 1892, 1250, 6, "Short detective stories starring Sherlock Holmes."),
    ("A Tale of Two Cities", "Charles Dickens", "Literature", 1859, 1050, 9, "A historical novel set in London and Paris."),
    ("The Time Machine", "H. G. Wells", "Science Fiction", 1895, 900, 6, "An inventor travels into a distant future."),
    ("Little Women", "Louisa May Alcott", "Literature", 1868, 900, 6, "Four sisters come of age during the American Civil War."),
    ("The Wonderful Wizard of Oz", "L. Frank Baum", "Fantasy", 1900, 850, 8, "Dorothy journeys through the magical Land of Oz."),
]


def create_user(username, role="RC"):
    username = username.strip()
    if not 3 <= len(username) <= 32:
        raise ValueError("Username must be 3–32 characters.")
    if role not in ("RC", "SU"):
        raise ValueError("Invalid registration role.")
    try:
        with connection() as con:
            cur = con.execute(
                "INSERT INTO users(username,role,created_at) VALUES(?,?,?)",
                (username, role, timestamp()),
            )
            return cur.lastrowid
    except sqlite3.IntegrityError as exc:
        raise ValueError("Username already exists.") from exc


def delete_pending_user(user_id):
    with connection() as con:
        if not con.execute("SELECT 1 FROM face_profiles WHERE user_id=?", (user_id,)).fetchone():
            con.execute("DELETE FROM users WHERE id=?", (user_id,))


def set_face_profile(user_id, profile_path):
    with connection() as con:
        con.execute(
            "INSERT INTO face_profiles(user_id,profile_path) VALUES(?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET profile_path=excluded.profile_path",
            (user_id, str(profile_path)),
        )


def get_user(username=None, user_id=None):
    if username is None and user_id is None:
        return None
    sql = "SELECT * FROM users WHERE username=?" if username is not None else "SELECT * FROM users WHERE id=?"
    value = username if username is not None else user_id
    with connection() as con:
        return con.execute(sql, (value,)).fetchone()


def get_face_profile(user_id):
    with connection() as con:
        row = con.execute("SELECT profile_path FROM face_profiles WHERE user_id=?", (user_id,)).fetchone()
        return row["profile_path"] if row else None


def admin_exists():
    with connection() as con:
        return bool(con.execute("SELECT 1 FROM users WHERE role='SU' LIMIT 1").fetchone())


def books(search="", category="All", include_archived=False):
    with connection() as con:
        return con.execute(
            "SELECT * FROM books WHERE (title LIKE ? OR author LIKE ?) "
            "AND (?='All' OR category=?) AND (? OR archived=0) ORDER BY title",
            (f"%{search}%", f"%{search}%", category, category, int(include_archived)),
        ).fetchall()


def categories():
    with connection() as con:
        return ["All"] + [r[0] for r in con.execute("SELECT DISTINCT category FROM books WHERE archived=0 ORDER BY category")]


def get_book(book_id):
    with connection() as con:
        return con.execute("SELECT * FROM books WHERE id=?", (book_id,)).fetchone()


def record_view(book_id, user_id=None):
    with connection() as con:
        con.execute("INSERT INTO views(book_id,user_id,viewed_at) VALUES(?,?,?)", (book_id, user_id, timestamp()))


def avg_rating(book_id):
    with connection() as con:
        row = con.execute(
            "SELECT COALESCE(SUM(stars * CASE WHEN verified=1 THEN 2 ELSE 1 END)*1.0 / "
            "NULLIF(SUM(CASE WHEN verified=1 THEN 2 ELSE 1 END),0),0) avg, COUNT(*) n "
            "FROM reviews WHERE book_id=? AND blocked=0", (book_id,),
        ).fetchone()
        return float(row["avg"]), int(row["n"])


def top_books(user_id=None, count=3):
    with connection() as con:
        user = con.execute("SELECT role FROM users WHERE id=?", (user_id,)).fetchone() if user_id else None
        preference = None
        if user and user["role"] in ("RC", "VC"):
            preference = con.execute(
                "SELECT b.category, COUNT(*) n FROM books b "
                "JOIN views v ON v.book_id=b.id WHERE v.user_id=? "
                "GROUP BY b.category ORDER BY n DESC LIMIT 1", (user_id,),
            ).fetchone()
        return con.execute(
            "SELECT b.*, (SELECT COUNT(*) FROM views v WHERE v.book_id=b.id) AS views_count, "
            "(SELECT COUNT(*) FROM purchases p WHERE p.book_id=b.id) AS sales_count "
            "FROM books b WHERE b.archived=0 ORDER BY "
            "CASE WHEN ? IS NOT NULL AND b.category=? THEN 1 ELSE 0 END DESC, "
            "(views_count + sales_count * 3) DESC, b.id ASC LIMIT ?",
            (preference["category"] if preference else None, preference["category"] if preference else None, count),
        ).fetchall()


def purchase(user_id, book_id):
    """Demo interpretation: insufficient funds completes sale, adds $1 fine, and may suspend."""
    with connection() as con:
        user = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        book = con.execute("SELECT * FROM books WHERE id=?", (book_id,)).fetchone()
        if not user or user["role"] not in ("RC", "VC") or user["suspended"] or user["balance_cents"] < 0:
            raise ValueError("An active customer account is required.")
        if not book or book["archived"] or book["stock"] < 1:
            raise ValueError("This book is out of stock.")
        price = (book["price_cents"] * 90 + 50) // 100 if user["role"] == "VC" else book["price_cents"]
        fine = 100 if user["balance_cents"] < price else 0
        new_balance = user["balance_cents"] - price - fine
        con.execute("UPDATE books SET stock=stock-1 WHERE id=? AND stock>0", (book_id,))
        con.execute("UPDATE users SET balance_cents=?, suspended=? WHERE id=?", (new_balance, int(new_balance < 0), user_id))
        con.execute(
            "INSERT INTO purchases(user_id,book_id,paid_cents,fine_cents,purchased_at) VALUES(?,?,?,?,?)",
            (user_id, book_id, price, fine, timestamp()),
        )
        counts = con.execute(
            "SELECT COUNT(*) AS n, COALESCE(SUM(paid_cents),0) AS total FROM purchases WHERE user_id=?", (user_id,),
        ).fetchone()
        if user["role"] == "RC" and (counts["n"] > 3 or counts["total"] > 20000):
            con.execute("UPDATE users SET role='VC' WHERE id=?", (user_id,))
        return {"price_cents": price, "fine_cents": fine, "balance_cents": new_balance, "suspended": new_balance < 0}


def deposit(user_id, amount_cents):
    if amount_cents <= 0:
        raise ValueError("Deposit must be positive.")
    with connection() as con:
        user = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if not user or user["role"] not in ("RC", "VC") or user["suspended"]:
            raise ValueError("This account requires super-user assistance.")
        con.execute("UPDATE users SET balance_cents=balance_cents+? WHERE id=?", (amount_cents, user_id))


def purchase_history(user_id):
    with connection() as con:
        return con.execute(
            "SELECT p.book_id, p.purchased_at, b.title, p.paid_cents, p.fine_cents FROM purchases p "
            "JOIN books b ON p.book_id=b.id WHERE p.user_id=? ORDER BY p.id DESC",
            (user_id,),
        ).fetchall()



def _require_active_reader(con, user_id):
    """Ensure journey operations are restricted to the logged-in customer's ID."""
    user = con.execute(
        "SELECT role, suspended FROM users WHERE id=?", (user_id,)
    ).fetchone()
    if not user or user["role"] not in ("RC", "VC") or user["suspended"]:
        raise ValueError("An active customer account is required for Reading Journey.")


def add_to_reading_journey(user_id, book_id):
    """Add an owned book to the customer's journey; return False if already added.

    Existing purchases are the proof of ownership. No money is charged here.
    """
    with connection() as con:
        _require_active_reader(con, user_id)
        owned = con.execute(
            "SELECT 1 FROM purchases WHERE user_id=? AND book_id=? LIMIT 1",
            (user_id, book_id),
        ).fetchone()
        if not owned:
            raise ValueError("Purchase this book before adding it to Reading Journey.")
        now = timestamp()
        con.execute(
            "INSERT INTO reading_journeys(user_id,created_at) VALUES(?,?) "
            "ON CONFLICT(user_id) DO NOTHING",
            (user_id, now),
        )
        journey_id = con.execute(
            "SELECT id FROM reading_journeys WHERE user_id=?", (user_id,)
        ).fetchone()["id"]
        result = con.execute(
            "INSERT INTO reading_journey_items(journey_id,book_id,added_at,updated_at) "
            "VALUES(?,?,?,?) ON CONFLICT(journey_id,book_id) DO NOTHING",
            (journey_id, book_id, now, now),
        )
        return result.rowcount == 1


def reading_journey(user_id):
    """Read only this customer's journey, including completed-book dates."""
    with connection() as con:
        _require_active_reader(con, user_id)
        return con.execute(
            "SELECT b.id AS book_id, b.title, b.author, "
            "i.status, i.progress_percent, i.added_at, i.updated_at, "
            "i.started_at, i.completed_at "
            "FROM reading_journey_items i "
            "JOIN reading_journeys j ON j.id=i.journey_id "
            "JOIN books b ON b.id=i.book_id "
            "WHERE j.user_id=? ORDER BY i.added_at DESC, i.id DESC",
            (user_id,),
        ).fetchall()


def update_reading_progress(user_id, book_id, progress_percent):
    """Update 0..100% progress, deriving a consistent reading status.

    0 = Not Started; 1..99 = Reading; 100 = Completed.
    The completion timestamp is retained if a completed book stays completed.
    """
    if type(progress_percent) is not int or not 0 <= progress_percent <= 100:
        raise ValueError("Reading progress must be an integer from 0 to 100.")
    status = (
        "Not Started" if progress_percent == 0
        else "Completed" if progress_percent == 100
        else "Reading"
    )
    now = timestamp()
    with connection() as con:
        _require_active_reader(con, user_id)
        result = con.execute(
            "UPDATE reading_journey_items "
            "SET status=?, progress_percent=?, updated_at=?, "
            "started_at=CASE WHEN ? > 0 THEN COALESCE(started_at, ?) ELSE NULL END, "
            "completed_at=CASE WHEN ? = 100 THEN COALESCE(completed_at, ?) ELSE NULL END "
            "WHERE book_id=? AND journey_id IN "
            "(SELECT id FROM reading_journeys WHERE user_id=?)",
            (status, progress_percent, now, progress_percent, now,
             progress_percent, now, book_id, user_id),
        )
        if result.rowcount != 1:
            raise ValueError("Add this purchased book to your Reading Journey first.")
    return status


def reading_summary(user_id):
    """Return progress totals for one customer (including an empty journey)."""
    with connection() as con:
        _require_active_reader(con, user_id)
        r = con.execute(
            "SELECT COUNT(*) AS total, "
            "COALESCE(SUM(CASE WHEN i.status='Not Started' THEN 1 ELSE 0 END),0) AS not_started, "
            "COALESCE(SUM(CASE WHEN i.status='Reading' THEN 1 ELSE 0 END),0) AS reading, "
            "COALESCE(SUM(CASE WHEN i.status='Completed' THEN 1 ELSE 0 END),0) AS completed, "
            "COALESCE(AVG(i.progress_percent),0) AS average_progress "
            "FROM reading_journeys j "
            "JOIN reading_journey_items i ON i.journey_id=j.id "
            "WHERE j.user_id=?",
            (user_id,),
        ).fetchone()
        return {
            "total": int(r["total"]),
            "not_started": int(r["not_started"]),
            "reading": int(r["reading"]),
            "completed": int(r["completed"]),
            "average_progress": float(r["average_progress"]),
        }


def _require_superuser(con, admin_id):
    admin = con.execute("SELECT role,suspended FROM users WHERE id=?", (admin_id,)).fetchone()
    if not admin or admin["role"] != "SU" or admin["suspended"]:
        raise ValueError("Only an active super-user can perform this action.")


def list_taboo_words():
    """Return words in the super-user's editable moderation list."""
    with connection() as con:
        return [r["word"] for r in con.execute("SELECT word FROM taboo_words ORDER BY word")]


def add_taboo_word(admin_id, word):
    """Add one taboo word; only the super-user is authorized."""
    word = word.strip().lower()
    if not re.fullmatch(r"[a-z]+(?:[-'][a-z]+)*", word):
        raise ValueError("Enter one word using letters, apostrophes or hyphens.")
    with connection() as con:
        _require_superuser(con, admin_id)
        try:
            con.execute("INSERT INTO taboo_words(word,created_at) VALUES(?,?)", (word, timestamp()))
        except sqlite3.IntegrityError as exc:
            raise ValueError("This taboo word is already in the list.") from exc


def remove_taboo_word(admin_id, word):
    """Remove one word; deletion persists across app restarts."""
    with connection() as con:
        _require_superuser(con, admin_id)
        result = con.execute("DELETE FROM taboo_words WHERE word=?", (word.strip(),))
        if result.rowcount == 0:
            raise ValueError("That taboo word was not found.")


def get_guest_warning_count(guest_name):
    """Guest warnings use nicknames; they do not identify the same person reliably."""
    with connection() as con:
        row = con.execute(
            "SELECT warning_count FROM guest_warnings WHERE nickname=?",
            (guest_name.strip(),),
        ).fetchone()
        return row["warning_count"] if row else 0


def add_review(book_id, user_id, guest_name, stars, text, edit_id=None):
    """Post a review, mask up to 3 taboo-word occurrences, block 4+, and warn."""
    stars = int(stars)
    guest_name = (guest_name or "").strip()
    text = (text or "").strip()
    if stars not in range(1, 6):
        raise ValueError("Please choose 1–5 stars.")
    if not text:
        raise ValueError("Please enter a short comment.")
    if not user_id and not guest_name:
        raise ValueError("Visitors must enter a nickname.")

    with connection() as con:
        if not con.execute("SELECT 1 FROM books WHERE id=? AND archived=0", (book_id,)).fetchone():
            raise ValueError("Book not found.")
        if user_id:
            user = con.execute(
                "SELECT role,warning_count,suspended FROM users WHERE id=?", (user_id,)
            ).fetchone()
            if not user or user["suspended"]:
                raise ValueError("An active account is required to post a review.")

        taboo = {r["word"].lower() for r in con.execute("SELECT word FROM taboo_words")}
        # Match whole words, ignoring case, while preserving original punctuation/spacing.
        matches = list(re.finditer(r"\b[\w'-]+\b", text))
        hits = sum(match.group(0).lower() in taboo for match in matches)
        masked = re.sub(
            r"\b[\w'-]+\b",
            lambda match: ("*" * len(match.group(0)))
            if match.group(0).lower() in taboo else match.group(0),
            text,
        )
        blocked = hits > 3
        verified = bool(user_id and con.execute(
            "SELECT 1 FROM purchases WHERE user_id=? AND book_id=? LIMIT 1", (user_id, book_id)
        ).fetchone())
        if edit_id is not None:
            if not user_id or not con.execute("SELECT 1 FROM reviews WHERE id=? AND book_id=? AND user_id=? AND blocked=0", (edit_id, book_id, user_id)).fetchone():
                raise ValueError("You can only edit your own published review.")
            if not blocked:
                con.execute("UPDATE reviews SET stars=?,body=?,verified=?,created_at=? WHERE id=?", (stars, masked, int(verified), timestamp(), edit_id))
                return False
        con.execute(
            "INSERT INTO reviews(book_id,user_id,guest_name,stars,body,verified,blocked,created_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (book_id, user_id, guest_name or None, stars, masked,
             int(verified), int(blocked), timestamp()),
        )
        if blocked and user_id:
            warnings = user["warning_count"] + 1
            new_role = "RC" if user["role"] == "VC" else user["role"]
            suspend = int(user["role"] == "RC" and warnings > 2)
            con.execute(
                "UPDATE users SET warning_count=?, role=?, suspended=MAX(suspended,?) WHERE id=?",
                (warnings, new_role, suspend, user_id),
            )
        elif blocked:
            con.execute(
                "INSERT INTO guest_warnings(nickname,warning_count) VALUES(?,1) "
                "ON CONFLICT(nickname) DO UPDATE SET warning_count=warning_count+1",
                (guest_name,),
            )
    return blocked


def book_order_status(book_id):
    """Return a decision based on >3 published reviews and weighted rating.

    'no_order': weighted mean <2; 'to_order': weighted mean >4;
    'undecided': neither threshold is reached. Blocked reviews are excluded.
    """
    if get_book(book_id) is None:
        raise ValueError("Book not found.")
    average, count = avg_rating(book_id)
    if count > 3 and average < 2:
        status = "no_order"
    elif count > 3 and average > 4:
        status = "to_order"
    else:
        status = "undecided"
    return {"status": status, "weighted_average": average, "review_count": count}


def book_order_lists():
    """Build the automatic no-order/to-order lists for the admin panel."""
    result = {"no_order": [], "to_order": []}
    for book in books():
        decision = book_order_status(book["id"])
        if decision["status"] in result:
            result[decision["status"]].append({
                "book_id": book["id"], "title": book["title"], **decision
            })
    return result


def reviews_for_book(book_id):
    with connection() as con:
        return con.execute(
            "SELECT COALESCE(u.username, r.guest_name, 'Visitor') reviewer, stars, body, r.verified, r.created_at, r.id, r.user_id "
            "FROM reviews r LEFT JOIN users u ON u.id=r.user_id "
            "WHERE book_id=? AND blocked=0 ORDER BY r.id DESC",
            (book_id,),
        ).fetchall()


def list_users():
    with connection() as con:
        return con.execute("SELECT id,username,role,balance_cents,suspended FROM users WHERE role!='SU' ORDER BY username").fetchall()


def admin_reopen(user_id, amount_cents):
    with connection() as con:
        user = con.execute("SELECT * FROM users WHERE id=? AND role!='SU'", (user_id,)).fetchone()
        if not user or not user["suspended"]:
            raise ValueError("Select a suspended customer.")
        if amount_cents < 0 or user["balance_cents"] + amount_cents <= 0:
            raise ValueError("Deposit must make the new balance positive.")
        con.execute("UPDATE users SET balance_cents=balance_cents+?, suspended=0 WHERE id=?", (amount_cents,user_id))


def add_book(title, author, category, year, price_cents, stock):
    if not all([title.strip(), author.strip(), category.strip()]) or not (0 < year <= 2100) or price_cents < 0 or stock < 0:
        raise ValueError("Please enter valid book details.")
    with connection() as con:
        con.execute("INSERT INTO books(title,author,category,year,price_cents,stock) VALUES(?,?,?,?,?,?)",
                    (title.strip(),author.strip(),category.strip(),year,price_cents,stock))


def add_book_image(admin_id, book_id, kind, source_path, caption=""):
    """Superuser uploads a cover or figure for a catalog book.

    Store a re-encoded PNG under data/book_images/; source is not modified.
    """
    if kind not in ("Cover", "Figure"):
        raise ValueError("Choose Cover or Figure.")
    caption = (caption or "").strip()
    if len(caption) > 180:
        raise ValueError("Image description must be 180 characters or fewer.")
    source = Path(source_path)
    # Validate the source before doing anything with persistent files.
    image_search.read_image(source)
    with connection() as con:
        _require_superuser(con, admin_id)
        if not con.execute("SELECT 1 FROM books WHERE id=? AND archived=0", (book_id,)).fetchone():
            raise ValueError("Select an existing book.")
        filename = f"{uuid4().hex}.png"
        destination = IMAGE_DIR / filename
        try:
            image_search.save_catalog_image(source, destination)
            cur = con.execute(
                "INSERT INTO book_images(book_id,kind,stored_filename,original_filename,caption,created_at) "
                "VALUES(?,?,?,?,?,?)",
                (book_id, kind, filename, source.name, caption, timestamp()),
            )
        except Exception:
            destination.unlink(missing_ok=True)
            raise
        return cur.lastrowid


def list_book_images(book_id=None):
    """List local book images; covers and figures are available to every role."""
    with connection() as con:
        return con.execute(
            "SELECT i.*, b.title, b.author FROM book_images i "
            "JOIN books b ON b.id=i.book_id "
            "WHERE (? IS NULL OR i.book_id=?) AND b.archived=0 "
            "ORDER BY b.title, CASE i.kind WHEN 'Cover' THEN 0 ELSE 1 END, i.id",
            (book_id, book_id),
        ).fetchall()


def image_path(stored_filename):
    """Convert a database-generated image name into its local file path."""
    if not re.fullmatch(r"[a-f0-9]{32}\.png", stored_filename):
        raise ValueError("Invalid catalog image filename.")
    return IMAGE_DIR / stored_filename


def remove_book_image(admin_id, image_id):
    with connection() as con:
        _require_superuser(con, admin_id)
        row = con.execute("SELECT stored_filename FROM book_images WHERE id=?", (image_id,)).fetchone()
        if row is None:
            raise ValueError("Select an existing book image.")
        con.execute("DELETE FROM book_images WHERE id=?", (image_id,))
    image_path(row["stored_filename"]).unlink(missing_ok=True)


def search_book_images(source_path, limit=12):
    """Find visually similar *admin-uploaded* covers and figures.

    This cannot identify an arbitrary cover from the internet or recognize a
    book if no matching reference was uploaded by the superuser.
    """
    query = image_search.read_image(source_path)
    matches = {}
    for row in list_book_images():
        try:
            reference = image_search.read_image(image_path(row["stored_filename"]))
            similarity = image_search.compare_images(query, reference)
        except (ValueError, OSError):
            continue  # A missing or unreadable catalog image is not a match.
        if similarity is None:
            continue
        result = {"book_id": row["book_id"], "title": row["title"],
                  "author": row["author"], "kind": row["kind"],
                  "caption": row["caption"], "similarity": similarity}
        if row["book_id"] not in matches or matches[row["book_id"]]["similarity"] < similarity:
            matches[row["book_id"]] = result
    return sorted(matches.values(), key=lambda r: (-r["similarity"], r["title"]))[:limit]


def money(cents):
    return f"${cents / 100:,.2f}"


def update_inventory(admin_id, book_id, stock, price_cents):
    """Set the current stock and price of an existing book."""
    if type(stock) is not int or not 0 <= stock <= 2147483647:
        raise ValueError("Stock must be a nonnegative whole number (maximum 2147483647).")
    if type(price_cents) is not int or not 0 < price_cents <= 2147483647:
        raise ValueError("Price must be positive and within the supported range.")
    with connection() as con:
        _require_superuser(con, admin_id)
        result = con.execute("UPDATE books SET stock=?, price_cents=? WHERE id=?", (stock, price_cents, book_id))
        if result.rowcount != 1:
            raise ValueError("Book not found.")


def set_book_archived(admin_id, book_id, archived=True):
    with connection() as con:
        _require_superuser(con, admin_id)
        if con.execute("UPDATE books SET archived=? WHERE id=?", (int(bool(archived)), book_id)).rowcount != 1:
            raise ValueError("Book not found.")


def delete_book(admin_id, book_id):
    with connection() as con:
        _require_superuser(con, admin_id)
        con.execute("BEGIN IMMEDIATE")
        if not con.execute("SELECT 1 FROM books WHERE id=?", (book_id,)).fetchone():
            raise ValueError("Book not found.")
        for table in ("purchases", "reviews", "reading_journey_items"):
            if con.execute(f"SELECT 1 FROM {table} WHERE book_id=? LIMIT 1", (book_id,)).fetchone():
                raise ValueError("This book has historical records. Archive it instead.")
        con.execute("DELETE FROM views WHERE book_id=?", (book_id,))
        con.execute("DELETE FROM books WHERE id=?", (book_id,))
