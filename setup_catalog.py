import json
from pathlib import Path
import database as db

db.init_db()
with db.connection() as con:
    for title, kind, filename, original, caption, created in json.loads((Path(__file__).parent / "catalog_images.json").read_text(encoding="utf-8")):
        book = con.execute("SELECT id FROM books WHERE title=?", (title,)).fetchone()
        if book and db.image_path(filename).is_file() and not con.execute("SELECT 1 FROM book_images WHERE stored_filename=?", (filename,)).fetchone():
            con.execute("INSERT INTO book_images(book_id,kind,stored_filename,original_filename,caption,created_at) VALUES(?,?,?,?,?,?)", (book[0],kind,filename,original,caption,created))
print("Demo catalog initialized.")
