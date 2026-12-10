"""ReadingJourneyMixin: existing application methods, separated by responsibility."""
from __future__ import annotations
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from pathlib import Path
import database as db
import image_search
import chatbot
from face_auth import FaceAuthError, enroll, verify
from ui_common import BASE_DIR, FACE_DIR, BG, WHITE, TEXT, MUTED, BLUE, GREEN, TEAL, DARK, review_date, purchase_date, to_cents

class ReadingJourneyMixin:
    def _add_to_journey(self, book_id):
        """Add only a purchased book, without charging the customer again."""
        user = self.user()
        if not user or user["role"] not in ("RC", "VC"):
            messagebox.showinfo("Sign in", "Log in as a customer first.", parent=self)
            return
        try:
            added = db.add_to_reading_journey(user["id"], book_id)
        except ValueError as exc:
            messagebox.showerror("Reading Journey", str(exc), parent=self)
            return
        if added:
            messagebox.showinfo("Reading Journey", "Purchased book added to your journey.", parent=self)
        else:
            messagebox.showinfo("Reading Journey", "This book is already in your journey.", parent=self)
        self.show_reading_journey()


    def show_reading_journey(self):
        """Customer-only reading progress screen. Other roles cannot open it."""
        user = self.user()
        if not user or user["role"] not in ("RC", "VC") or user["suspended"]:
            messagebox.showerror("Access denied", "An active customer account is required.", parent=self)
            self.show_home()
            return
        try:
            items = db.reading_journey(user["id"])
            summary = db.reading_summary(user["id"])
        except ValueError as exc:
            messagebox.showerror("Reading Journey", str(exc), parent=self)
            self.show_home()
            return

        self.clear()
        self.title_label(self.body, "My Reading Journey",
                         "Track the books you purchased, your progress, and completed reads.")
        self.label(
            self.body,
            f"Books: {summary['total']}   |   Not Started: {summary['not_started']}   |   "
            f"Reading: {summary['reading']}   |   Completed: {summary['completed']}   |   "
            f"Average progress: {summary['average_progress']:.0f}%",
            11, True, fg=DARK,
        ).pack(pady=(0, 15))

        table_frame = tk.Frame(self.body, bg=BG)
        table_frame.pack(fill="both", expand=True, padx=22)
        columns = ("book", "status", "progress", "completed")
        tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=9,
                            style="Lumina.Treeview", selectmode="browse")
        for key, heading, width in [
            ("book", "Book Title", 320), ("status", "Status", 135),
            ("progress", "Progress", 105), ("completed", "Completed On", 165),
        ]:
            tree.heading(key, text=heading)
            tree.column(key, width=width, anchor="w" if key == "book" else "center")
        for item in items:
            completed_at = item["completed_at"]
            tree.insert("", "end", iid=str(item["book_id"]), values=(
                item["title"], item["status"], f"{item['progress_percent']}%",
                review_date(completed_at) if completed_at else "—",
            ))
        tree.pack(side="left", fill="both", expand=True)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.journey_tree = tree

        if not items:
            self.label(self.body, "Your journey is empty. Purchase a book, open its details, "
                       "and click Add to Journey.", 10, fg=MUTED).pack(pady=(8, 0))

        actions = tk.Frame(self.body, bg=BG)
        actions.pack(pady=(15, 6))
        self.button(actions, "Start Reading", lambda: self._journey_update(1),
                    BLUE, width=14).pack(side="left", padx=4)
        self.button(actions, "Update Progress", self._journey_update_dialog,
                    TEAL, width=14).pack(side="left", padx=4)
        self.button(actions, "Mark Completed", lambda: self._journey_update(100),
                    GREEN, width=14).pack(side="left", padx=4)
        self.button(actions, "Reset to 0%", lambda: self._journey_update(0),
                    DARK, width=12).pack(side="left", padx=4)
        navigation = tk.Frame(self.body, bg=BG)
        navigation.pack(pady=(0, 7))
        self.button(navigation, "Browse Books", self.show_catalog, BLUE, width=15).pack(side="left", padx=5)
        self.button(navigation, "My Account", self.show_account, DARK, width=15).pack(side="left", padx=5)


    def _journey_selected_book(self):
        selected = self.journey_tree.selection()
        if not selected:
            messagebox.showinfo("Select a book", "Select a book in your Reading Journey first.", parent=self)
            return None
        return int(selected[0])


    def _journey_update_dialog(self):
        book_id = self._journey_selected_book()
        if book_id is None:
            return
        current = db.reading_journey(self.user_id)
        item = next((row for row in current if row["book_id"] == book_id), None)
        percent = simpledialog.askinteger(
            "Update Reading Progress", "Progress percentage (0–100):",
            parent=self, minvalue=0, maxvalue=100,
            initialvalue=item["progress_percent"] if item else 0,
        )
        if percent is not None:
            self._journey_update(percent, book_id)


    def _journey_update(self, percent, book_id=None):
        if book_id is None:
            book_id = self._journey_selected_book()
        if book_id is None:
            return
        try:
            db.update_reading_progress(self.user_id, book_id, percent)
        except ValueError as exc:
            messagebox.showerror("Reading Journey", str(exc), parent=self)
            return
        self.show_reading_journey()
        if str(book_id) in self.journey_tree.get_children():
            self.journey_tree.selection_set(str(book_id))
            self.journey_tree.focus(str(book_id))


