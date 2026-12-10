"""TransactionsMixin: existing application methods, separated by responsibility."""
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

class TransactionsMixin:
    def _buy(self, book_id):
        user = self.user()
        if not user or user["role"] not in ("RC", "VC"):
            messagebox.showinfo("Login required", "Please log in as a customer to purchase books.", parent=self)
            return
        book = db.get_book(book_id)
        price = (book["price_cents"]*90+50)//100 if user["role"] == "VC" else book["price_cents"]
        fine_note = "\nYour balance is insufficient. A $1 fine applies and your account may be suspended." if user["balance_cents"] < price else ""
        if not messagebox.askyesno("Confirm purchase", f"Buy {book['title']} for {db.money(price)}?{fine_note}", parent=self):
            return
        try:
            result = db.purchase(user["id"], book_id)
        except ValueError as exc:
            messagebox.showerror("Purchase error", str(exc), parent=self)
            return
        text = f"Purchase recorded.\nPrice: {db.money(result['price_cents'])}\nFine: {db.money(result['fine_cents'])}\nBalance: {db.money(result['balance_cents'])}"
        if result["suspended"]:
            text += "\n\nAccount suspended. Contact your super-user."
            self.user_id = None
        messagebox.showinfo("Purchase result", text, parent=self)
        self.show_home() if result["suspended"] else self.show_book(book_id)


    def show_account(self):
        user = self.user()
        if not user:
            self.show_login()
            return
        if user["role"] == "SU":
            self.show_admin()
            return
        self.clear()
        self.title_label(self.body, "My Account", f"{user['username']}  •  {'VIP Customer' if user['role']=='VC' else 'Registered Customer'}")
        self.label(self.body, f"Wallet Balance: {db.money(user['balance_cents'])}", 17, True).pack(pady=(10, 12))
        quick_actions = tk.Frame(self.body, bg=BG)
        quick_actions.pack(pady=7)
        self.button(quick_actions, "Deposit Demo Money", self._deposit, GREEN,
                    width=20).pack(side="left", padx=7)
        self.button(quick_actions, "Reading Journey", self.show_reading_journey, TEAL,
                    width=20).pack(side="left", padx=7)
        self.label(self.body, "Purchase History", 13, True, fg=DARK).pack(pady=(18, 10))
        rows = db.purchase_history(user["id"])
        history = ttk.Treeview(self.body, columns=("date", "title", "price", "fine"), show="headings", height=8, style="Lumina.Treeview")
        for col, display, wid in [("date","Date",220),("title","Book",310),("price","Paid",90),("fine","Fine",90)]:
            history.heading(col, text=display)
            history.column(col, width=wid)
        # Each purchase row retains its book ID, so the button works even
        # when two purchases have the same title or a book was bought twice.
        purchase_book_ids = {}
        for item in rows:
            row_id = history.insert("", "end", values=(
                purchase_date(item["purchased_at"]),
                item["title"], db.money(item["paid_cents"]), db.money(item["fine_cents"]),
            ))
            purchase_book_ids[row_id] = item["book_id"]
        history.pack(fill="x", padx=35, pady=5)

        def add_selected_purchase_to_journey():
            selected = history.selection()
            if not selected:
                messagebox.showinfo(
                    "Select a book", "Select a purchased book from the list first.",
                    parent=self,
                )
                return
            self._add_to_journey(purchase_book_ids[selected[0]])

        history.bind("<Double-1>", lambda _event: add_selected_purchase_to_journey())
        account_actions = tk.Frame(self.body, bg=BG)
        account_actions.pack(pady=16)
        self.button(account_actions, "Add Selected to Journey",
                    add_selected_purchase_to_journey, GREEN, width=23).pack(side="left", padx=7)
        self.button(account_actions, "Back", self.show_home,
                    DARK, width=14).pack(side="left", padx=7)


    def _deposit(self):
        user = self.user()
        amount = simpledialog.askstring("Demo Wallet", "Deposit amount ($):", parent=self)
        if amount is None:
            return
        try:
            db.deposit(user["id"], to_cents(amount))
        except ValueError as exc:
            messagebox.showerror("Deposit error", str(exc), parent=self)
            return
        messagebox.showinfo("Deposit", "Demo money added successfully.", parent=self)
        self.show_account()


