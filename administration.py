"""AdministrationMixin: existing application methods, separated by responsibility."""
from __future__ import annotations
from decimal import Decimal, InvalidOperation
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk
from pathlib import Path
import database as db
import image_search
import chatbot
from face_auth import FaceAuthError, enroll, verify
from ui_common import BASE_DIR, FACE_DIR, BG, WHITE, TEXT, MUTED, BLUE, GREEN, TEAL, DARK, review_date, to_cents

class AdministrationMixin:
    def show_admin(self):
        if self.role() != "SU":
            messagebox.showerror("Access denied", "Super-user access required.", parent=self)
            self.show_home()
            return
        self.clear()
        self.title_label(self.body, "Super-user Panel", "Manage the catalog, customers, reviews, and book-order lists.")

        row1 = tk.Frame(self.body, bg=BG)
        row1.pack(pady=(2, 8))
        self.button(row1, "Add Book", self._admin_add_book, BLUE, width=15).pack(side="left", padx=6)
        self.button(row1, "Manage Inventory", self.show_inventory, GREEN, width=16).pack(side="left", padx=6)
        self.button(row1, "Reopen Account", self._admin_reopen, GREEN, width=16).pack(side="left", padx=6)
        self.button(row1, "Taboo Words", self.show_taboo_manager, TEAL, width=15).pack(side="left", padx=6)

        row2 = tk.Frame(self.body, bg=BG)
        row2.pack(pady=(0, 14))
        self.button(row2, "Book Order Lists", self.show_order_lists, BLUE, width=17).pack(side="left", padx=6)
        self.button(row2, "Review Warnings", self.show_review_warnings, TEAL, width=17).pack(side="left", padx=6)
        self.button(row2, "Book Images", self.show_book_image_manager, GREEN, width=14).pack(side="left", padx=6)
        self.button(row2, "Back", self.show_home, DARK, width=12).pack(side="left", padx=6)

        self.label(self.body, "Customer Accounts", 12, True).pack(pady=(8, 9))
        table = ttk.Treeview(
            self.body, columns=("id", "name", "role", "balance", "status"),
            show="headings", style="Lumina.Treeview", height=9,
        )
        for col, heading, width in [
            ("id", "ID", 65), ("name", "Username", 210),
            ("role", "Role", 85), ("balance", "Balance", 130),
            ("status", "Status", 150),
        ]:
            table.heading(col, text=heading)
            table.column(col, width=width, anchor="center" if col != "name" else "w")
        for customer in db.list_users():
            table.insert("", "end", values=(
                customer["id"], customer["username"], customer["role"],
                db.money(customer["balance_cents"]),
                "Suspended" if customer["suspended"] else "Active",
            ))
        table.pack(fill="x", padx=35)
        self.customer_table = table


    def show_inventory(self):
        if self.role() != "SU":
            messagebox.showerror("Access denied", "Super-user access required.", parent=self)
            return
        self.clear()
        self.title_label(self.body, "Manage Inventory", "Update, archive, restore or delete a selected book.")
        frame = tk.Frame(self.body, bg=BG)
        frame.pack(fill="both", expand=True)
        tree = ttk.Treeview(frame, columns=("title", "price", "stock", "status"), show="headings",
                            style="Lumina.Treeview", selectmode="browse", height=8)
        for key, heading, width in [("title", "Book Title", 420), ("price", "Price", 110), ("stock", "Stock", 100), ("status", "Status", 100)]:
            tree.heading(key, text=heading)
            tree.column(key, width=width, anchor="w" if key == "title" else "center")
        tree.tag_configure("empty", foreground="#cc3333")
        scroll = ttk.Scrollbar(frame, command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        for book in db.books(include_archived=True):
            tree.insert("", "end", iid=str(book["id"]), values=(book["title"], db.money(book["price_cents"]), book["stock"], "Archived" if book["archived"] else "Active"), tags=("empty",) if book["stock"] == 0 else ())
        form = tk.Frame(self.body, bg=BG)
        form.pack(pady=12)
        stock = tk.StringVar()
        price = tk.StringVar()
        self.label(form, "New stock quantity", 10, True).grid(row=0, column=0, padx=12)
        self.label(form, "New price ($)", 10, True).grid(row=0, column=1, padx=12)
        tk.Entry(form, textvariable=stock, width=18).grid(row=1, column=0, padx=12, pady=5)
        tk.Entry(form, textvariable=price, width=18).grid(row=1, column=1, padx=12, pady=5)

        def select(_event=None):
            selected = tree.selection()
            if selected:
                book = db.get_book(int(selected[0]))
                if book:
                    stock.set(str(book["stock"]))
                    price.set(f"{Decimal(book['price_cents']) / 100:.2f}")

        def save():
            selected = tree.selection()
            if not selected:
                messagebox.showinfo("Choose a book", "Select a book first.", parent=self)
                return
            try:
                quantity = int(stock.get())
                amount = to_cents(price.get())
                db.update_inventory(self.user_id, int(selected[0]), quantity, amount)
            except (ValueError, OverflowError, InvalidOperation) as exc:
                messagebox.showerror("Invalid inventory", str(exc), parent=self)
                return
            messagebox.showinfo("Saved", "Inventory updated successfully.", parent=self)
            self.show_inventory()

        def change_book(action):
            selected = tree.selection()
            if not selected:
                messagebox.showinfo("Choose a book", "Select a book first.", parent=self)
                return
            book_id = int(selected[0])
            book = db.get_book(book_id)
            if not book:
                return
            if not messagebox.askyesno("Confirm", f"{action} {book['title']}?", parent=self):
                return
            try:
                if action == "Delete":
                    db.delete_book(self.user_id, book_id)
                else:
                    db.set_book_archived(self.user_id, book_id, action == "Archive")
            except ValueError as exc:
                messagebox.showerror("Cannot complete action", str(exc), parent=self)
                return
            self.show_inventory()

        tree.bind("<<TreeviewSelect>>", select)
        actions = tk.Frame(self.body, bg=BG)
        actions.pack(pady=8)
        self.button(actions, "Save Changes", save, GREEN).pack(side="left", padx=6)
        for action in ("Archive", "Restore", "Delete"):
            self.button(actions, action + " Book", lambda action=action: change_book(action), DARK).pack(side="left", padx=4)
        self.button(actions, "Back to Admin", self.show_admin, DARK).pack(side="left", padx=6)


    def show_book_image_manager(self):
        """Superuser can attach a front cover or figure to an existing book."""
        if self.role() != "SU":
            messagebox.showerror("Access denied", "Super-user access required.", parent=self)
            return
        self.clear()
        self.title_label(self.body, "Book Cover & Figure Management",
                         "Upload reference pictures so customers can find books by image.")
        catalog = db.books()
        if not catalog:
            self.label(self.body, "Add a book to the catalog first.", 11).pack(pady=20)
            self.button(self.body, "Back to Admin", self.show_admin, DARK).pack()
            return
        self.image_books = list(catalog)
        chooser = tk.Frame(self.body, bg=BG)
        chooser.pack(pady=(0, 10))
        self.label(chooser, "Book:", 11, True).pack(side="left", padx=(0, 9))
        self.image_book_picker = ttk.Combobox(chooser, state="readonly", width=55,
            values=[f"{b['id']}: {b['title']} — {b['author']}" for b in catalog])
        self.image_book_picker.current(0)
        self.image_book_picker.pack(side="left")
        self.image_book_picker.bind("<<ComboboxSelected>>", lambda _event: self._refresh_book_image_manager())

        buttons = tk.Frame(self.body, bg=BG)
        buttons.pack(pady=(2, 12))
        self.button(buttons, "Upload Cover", lambda: self._admin_upload_book_image("Cover"),
                    GREEN, width=15).pack(side="left", padx=4)
        self.button(buttons, "Upload Figure", lambda: self._admin_upload_book_image("Figure"),
                    TEAL, width=15).pack(side="left", padx=4)
        self.button(buttons, "Remove Selected", self._admin_delete_book_image,
                    BLUE, width=16).pack(side="left", padx=4)
        self.button(buttons, "Back to Admin", self.show_admin,
                    DARK, width=15).pack(side="left", padx=4)

        content = tk.Frame(self.body, bg=BG)
        content.pack(fill="both", expand=True, padx=20, pady=(0, 8))

        preview_frame = tk.Frame(content, bg=WHITE, width=235,
                                 highlightbackground="#dddddd", highlightthickness=1)
        preview_frame.pack(side="right", fill="y", padx=(12, 0))
        preview_frame.pack_propagate(False)
        tk.Label(preview_frame, text="Image Preview", bg=WHITE, fg=DARK, font=("Segoe UI", 12, "bold")).pack(pady=(12, 8))
        self.admin_image_preview = tk.Label(
            preview_frame, text="Select an image to preview it.",
            bg=WHITE, fg=MUTED, wraplength=200)
        self.admin_image_preview.pack(fill="both", expand=True, padx=8, pady=8)

        table_frame = tk.Frame(content, bg=BG)
        table_frame.pack(side="left", fill="both", expand=True)
        tree = ttk.Treeview(table_frame, columns=("kind", "file", "caption"), show="headings",
                            height=6, style="Lumina.Treeview", selectmode="browse")
        for col, heading, size, minimum in [("kind", "Image Type", 95, 75),
                                             ("file", "Original Filename", 220, 110),
                                             ("caption", "Description / Keywords", 220, 110)]:
            tree.heading(col, text=heading)
            tree.column(col, width=size, minwidth=minimum, anchor="w")
        scroll = ttk.Scrollbar(table_frame, command=tree.yview)
        horizontal = ttk.Scrollbar(table_frame, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=scroll.set, xscrollcommand=horizontal.set)
        horizontal.pack(side="bottom", fill="x")
        scroll.pack(side="right", fill="y")
        tree.pack(side="left", fill="both", expand=True)
        self.image_manager_tree = tree
        self.image_manager_tree.bind("<<TreeviewSelect>>", lambda _event: self._admin_preview_book_image())
        self._refresh_book_image_manager()


    def _admin_selected_book_for_images(self):
        idx = self.image_book_picker.current()
        return self.image_books[idx]["id"] if idx >= 0 else None


    def _refresh_book_image_manager(self):
        self.image_manager_tree.delete(*self.image_manager_tree.get_children())
        self.admin_image_preview.configure(image="", text="Select an image to preview it.")
        self.admin_image_preview.image = None
        book_id = self._admin_selected_book_for_images()
        if book_id is not None:
            for image in db.list_book_images(book_id):
                self.image_manager_tree.insert("", "end", iid=str(image["id"]), values=(
                    image["kind"], image["original_filename"], image["caption"],
                ))


    def _admin_preview_book_image(self):
        selected = self.image_manager_tree.selection()
        if not selected:
            return
        for image in db.list_book_images(self._admin_selected_book_for_images()):
            if str(image["id"]) == selected[0]:
                self._show_image_preview(self.admin_image_preview,
                                         db.image_path(image["stored_filename"]), 210, 250)
                return


    def _admin_upload_book_image(self, kind):
        if self.role() != "SU":
            return
        book_id = self._admin_selected_book_for_images()
        if book_id is None:
            return
        source = filedialog.askopenfilename(
            parent=self, title=f"Upload {kind.lower()} for selected book",
            filetypes=[("Book images", "*.png *.jpg *.jpeg *.webp"), ("All files", "*.*")],
        )
        if not source:
            return
        caption = simpledialog.askstring(
            "Image description", "Optional short description or keywords (max 180 characters):",
            parent=self,
        )
        if caption is None:
            return
        try:
            db.add_book_image(self.user_id, book_id, kind, source, caption)
        except (ValueError, OSError) as exc:
            messagebox.showerror("Image upload failed", str(exc), parent=self)
            return
        self._refresh_book_image_manager()
        messagebox.showinfo("Image uploaded", f"{kind} registered with the selected book.", parent=self)


    def _admin_delete_book_image(self):
        if self.role() != "SU":
            return
        selected = self.image_manager_tree.selection()
        if not selected:
            messagebox.showinfo("Choose an image", "Select an image to remove first.", parent=self)
            return
        if not messagebox.askyesno("Remove reference", "Remove this catalog image?", parent=self):
            return
        try:
            db.remove_book_image(self.user_id, int(selected[0]))
        except (ValueError, OSError) as exc:
            messagebox.showerror("Unable to remove image", str(exc), parent=self)
            return
        self._refresh_book_image_manager()


    def _admin_add_book(self):
        if self.role() != "SU":
            return
        fields = ["Title", "Author", "Category", "Publication year", "Price ($)", "Stock"]
        values = []
        for field in fields:
            value = simpledialog.askstring("Add Book", field + ":", parent=self)
            if value is None:
                return
            values.append(value)
        try:
            db.add_book(values[0], values[1], values[2], int(values[3]), to_cents(values[4]), int(values[5]))
        except (ValueError, TypeError) as exc:
            messagebox.showerror("Invalid book", str(exc), parent=self)
            return
        messagebox.showinfo("Book added", "The catalog has been updated.", parent=self)
        self.show_admin()


