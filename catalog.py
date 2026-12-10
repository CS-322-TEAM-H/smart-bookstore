"""CatalogMixin: existing application methods, separated by responsibility."""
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
from ui_common import BASE_DIR, FACE_DIR, BG, WHITE, TEXT, MUTED, BLUE, GREEN, TEAL, DARK, review_date, to_cents

class CatalogMixin:
    def show_home(self):
        self.clear()
        user = self.user()
        welcome = f"Welcome back, {user['username']}" if user else "Welcome to Lumina"
        self.title_label(self.body, welcome, "A simple AI-enabled bookstore for exploring, purchasing and reviewing books.")
        panels = tk.Frame(self.body, bg=BG)
        panels.pack(fill="x", padx=25, pady=(20, 28))
        picks = db.top_books(self.user_id, 3)
        names = ("Recommended Book 1", "Recommended Book 2", "Recommended Book 3")
        for i, book in enumerate(picks):
            card = tk.Frame(panels, bg=BG, width=245, height=146)
            card.pack(side="left", expand=True, fill="x", padx=8)
            card.pack_propagate(False)
            self.label(card, names[i], 12, True, fg=DARK).pack(pady=(7, 20))
            self.label(card, book["title"], 11, True, wraplength=220).pack()
            self.label(card, f"{book['author']}  |  {db.money(book['price_cents'])}", 9, fg=MUTED).pack(pady=4)

        actions = tk.Frame(self.body, bg=BG)
        actions.pack(pady=(6, 6))
        self.button(actions, "Browse Books", self.show_catalog, BLUE, width=19).pack(pady=10)
        self.button(actions, "AI Chatbot", self.show_chatbot, TEAL, width=19).pack(pady=10)
        if user:
            self.button(actions, "My Account" if user["role"] != "SU" else "Admin Panel",
                        self.show_account, GREEN, width=19).pack(pady=10)
            self.button(actions, "Logout", self.logout, TEAL, width=19).pack(pady=10)
        else:
            self.button(actions, "Login", self.show_login, GREEN, width=19).pack(pady=10)
            self.button(actions, "Register", self.show_register, TEAL, width=19).pack(pady=10)


    def show_catalog(self):
        self.clear()
        self.title_label(self.body, "Browse Books", "Search by keyword, author, category or publication year.")
        filters = tk.Frame(self.body, bg=BG)
        filters.pack(fill="x", padx=22, pady=(0, 14))
        self.query_var = tk.StringVar()
        search_row = tk.Frame(filters, bg=BG)
        search_row.pack(fill="x", pady=(0, 8))
        self.label(search_row, "Search books", size=10, bold=True).pack(side="left", padx=(0, 8))
        entry = tk.Entry(search_row, textvariable=self.query_var, font=self.font, bd=1, relief="solid")
        entry.pack(side="left", fill="x", expand=True, padx=(0, 10), ipady=5)
        entry.bind("<Return>", lambda e: self._load_catalog())
        self.button(search_row, "Search", self._load_catalog, BLUE, width=8).pack(side="left", padx=(0, 8))
        self.button(search_row, "Clear", self._clear_catalog_filters, DARK, width=10).pack(side="left")
        self.catalog_count = self.label(filters, "", size=10, fg=MUTED)
        self.catalog_count.pack(anchor="w", pady=(7, 0))

        tableframe = tk.Frame(self.body, bg=BG)
        tableframe.pack(fill="both", expand=True, padx=22)
        cols = ("title", "author", "category", "year", "price", "stock")
        tree = ttk.Treeview(tableframe, columns=cols, show="headings", height=9, style="Lumina.Treeview", selectmode="browse")
        for key, text, width in [
            ("title", "Title", 250), ("author", "Author", 180), ("category", "Category", 145),
            ("year", "Year", 65), ("price", "Price", 80), ("stock", "Stock", 65)
        ]:
            tree.heading(key, text=text)
            tree.column(key, width=width, anchor="center" if key in ("year", "price", "stock") else "w")
        scroll = ttk.Scrollbar(tableframe, orient="vertical", command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        tree.bind("<Double-1>", lambda e: self._open_selected_book())
        self.catalog_tree = tree
        controls = tk.Frame(self.body, bg=BG)
        controls.pack(pady=18)
        self.button(controls, "View Book Details", self._open_selected_book, GREEN, width=17).pack(side="left", padx=8)
        self.button(controls, "Search by Image", self.show_image_search, TEAL, width=17).pack(side="left", padx=8)
        self.button(controls, "Back", self.show_home, DARK, width=12).pack(side="left", padx=8)
        self._load_catalog()


    def _clear_catalog_filters(self):
        self.query_var.set("")
        self._load_catalog()


    @staticmethod
    def _filter_catalog_books(books, query):
        terms = query.casefold().split()
        for book in books:
            searchable = " ".join(str(book[k] or "") for k in
                                  ("title", "author", "category", "description", "year")).casefold()
            if all(str(book["year"]) == term if term.isdigit() and len(term) == 4
                   else term in searchable for term in terms):
                yield book


    def _load_catalog(self):
        for item in self.catalog_tree.get_children():
            self.catalog_tree.delete(item)
        books = list(self._filter_catalog_books(
            db.books(), self.query_var.get()))
        for book in books:
            self.catalog_tree.insert("", "end", iid=str(book["id"]),
                                     values=(book["title"], book["author"], book["category"],
                                             book["year"], db.money(book["price_cents"]), book["stock"]))
        self.catalog_count.configure(text=f"{len(books)} book(s) found" if books else "No books match your search.")


    def _open_selected_book(self):
        selected = self.catalog_tree.selection()
        if not selected:
            messagebox.showinfo("Choose a book", "Select a book in the list first.", parent=self)
            return
        self.show_book(int(selected[0]))


    def show_book(self, book_id, record_view=True, show_reviews=False):
        book = db.get_book(book_id)

        if not book:
            messagebox.showerror(
                "Not found",
                "Book no longer exists.",
                parent=self
            )
            self.show_catalog()
            return

        if record_view:
            db.record_view(book_id, self.user_id)

        rating, count = db.avg_rating(book_id)

        images = db.list_book_images(book_id)

        self.clear()

        canvas = tk.Canvas(self.body, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(self.body, orient="vertical", command=canvas.yview)
        scrollbar.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)
        canvas.configure(yscrollcommand=scrollbar.set)
        panel = tk.Frame(canvas, bg=BG)
        window = canvas.create_window((0, 0), window=panel, anchor="nw")
        panel.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(window, width=e.width))
        def scroll(event):
            if getattr(event, "num", None) in (4, 5):
                units = -1 if event.num == 4 else 1
            else:
                units = -1 if event.delta > 0 else 1
            canvas.yview_scroll(units, "units")
            return "break"
        # Bind only widgets on this page, not the entire application.
        def bind_scroll(widget):
            if not isinstance(widget, (tk.Text, ttk.Combobox)):
                for sequence in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                    widget.bind(sequence, scroll)
            for child in widget.winfo_children():
                bind_scroll(child)
        def reveal(widget):
            canvas.update_idletasks()
            if widget.winfo_exists():
                canvas.yview_moveto(widget.winfo_y() / max(panel.winfo_height(), 1))


        # Book cover and information section
        details = tk.Frame(panel, bg=BG)
        details.pack(pady=(5, 12))

        # Left side: book cover
        cover_frame = tk.Frame(
            details,
            bg=WHITE,
            width=190,
            height=250,
            highlightbackground="#dddddd",
            highlightthickness=1
        )

        cover_frame.pack(
            side="left",
            padx=(10, 25),
            anchor="n"
        )

        cover_frame.pack_propagate(False)

        cover_label = tk.Label(
            cover_frame,
            text="No Cover Available",
            bg=WHITE,
            fg=MUTED,
            font=("Segoe UI", 10),
            wraplength=150
        )

        cover_label.pack(fill="both", expand=True)

        # Find the uploaded book cover
        cover = next(
            (image for image in images
             if image["kind"] == "Cover"),
            None
        )

        if cover is not None:
            try:
                path = db.image_path(
                    cover["stored_filename"]
                )

                self._show_image_preview(
                    cover_label,
                    path,
                    180,
                    240
                )

            except (ValueError, OSError):
                cover_label.configure(
                    text="Cover unavailable"
                )

        # Right side: book information
        info = tk.Frame(details, bg=BG)

        info.pack(
            side="left",
            fill="both",
            expand=True,
            anchor="n"
        )

        self.label(
            info,
            book["title"],
            21,
            True,
            wraplength=490
        ).pack(anchor="w", pady=(5, 12))

        self.label(
            info,
            f"By {book['author']}",
            12,
            fg=MUTED
        ).pack(anchor="w", pady=3)

        self.label(
            info,
            f"{book['category']}  |  {book['year']}",
            11,
            fg=MUTED
        ).pack(anchor="w", pady=3)

        self.label(
            info,
            f"Price: {db.money(book['price_cents'])}",
            15,
            True
        ).pack(anchor="w", pady=(12, 5))

        stock_color = GREEN if book["stock"] > 0 else "#cc3333"

        stock_text = (
            f"In stock: {book['stock']}"
            if book["stock"] > 0
            else "Out of stock"
        )

        self.label(
            info,
            stock_text,
            11,
            True,
            fg=stock_color
        ).pack(anchor="w", pady=4)

        self.label(
            info,
            book["description"] or "No description available.",
            10,
            wraplength=460,
            justify="left"
        ).pack(anchor="w", pady=10)

        self.label(
            info,
            f"Weighted rating: {rating:.1f}/5 ({count} reviews)",
            10,
            fg=DARK
        ).pack(anchor="w", pady=4)

        # Book action buttons
        actions = tk.Frame(panel, bg=BG)
        actions.pack(pady=8)

        self.button(
            actions,
            "Buy Book",
            lambda: self._buy(book_id),
            GREEN,
            width=12
        ).pack(side="left", padx=5)

        user = self.user()

        if user and user["role"] in ("RC", "VC"):
            self.button(
                actions,
                "Add to Journey",
                lambda: self._add_to_journey(book_id),
                BLUE,
                width=13
            ).pack(side="left", padx=5)

        self.button(
            actions,
            "Rate / Comment",
            lambda: open_review(),
            TEAL,
            width=13
        ).pack(side="left", padx=5)

        self.button(
            actions,
            "Back to Catalog",
            self.show_catalog,
            DARK,
            width=14
        ).pack(side="left", padx=5)

        # View all covers and illustrations
        image_count = len(images)

        if image_count:
            self.button(
                panel,
                f"View All Book Images ({image_count})",
                lambda: self.show_book_images(book_id),
                BLUE,
                width=24
            ).pack(pady=8)

        form = tk.Frame(panel, bg=WHITE, highlightbackground="#dddddd", highlightthickness=1)
        review_section = tk.Frame(panel, bg=BG)
        review_section.pack(padx=20, pady=(15, 20))
        def open_review():
            if not form.winfo_ismapped():
                form.pack(padx=20, pady=10, before=review_section)
                self._review(book_id, form)
                bind_scroll(form)
            reveal(form)
        self._show_reviews(book_id, review_section, show_reviews, bind_scroll)
        bind_scroll(canvas)
        if show_reviews:
            reveal(review_section)


    def _show_image_preview(self, label, file_path, width=230, height=160):
        """Display JPG/PNG/WebP using Tkinter's PNG display, without Pillow."""
        try:
            data = image_search.preview_png_base64(file_path, width, height)
            photo = tk.PhotoImage(data=data)
        except (ValueError, OSError, tk.TclError):
            label.configure(text="Preview unavailable", image="")
            label.image = None
            return
        label.configure(text="", image=photo)
        label.image = photo  # Tkinter must retain a reference to the image.


    def show_image_search(self):
        """Available to visitors and customers; search only local catalog images."""
        self.clear()
        self.title_label(self.body, "Search Books by Image",
                         "Find visually similar book covers or illustrations uploaded by our bookstore.")
        self.label(self.body,
                   "Choose a JPG, PNG or WebP image. Only images registered in Lumina can match.",
                   10, fg=MUTED).pack(pady=(0, 10))
        self.search_image_path = None
        actions = tk.Frame(self.body, bg=BG)
        actions.pack(pady=(0, 7))
        self.button(actions, "Choose Image", self._choose_search_image, BLUE, width=15).pack(side="left", padx=6)
        self.button(actions, "Find Matching Books", self._find_image_matches, GREEN, width=19).pack(side="left", padx=6)
        self.button(actions, "Back to Catalog", self.show_catalog, DARK, width=17).pack(side="left", padx=6)

        preview_area = tk.Frame(self.body, bg=BG)
        preview_area.pack(fill="x", padx=40, pady=(0, 8))
        self.image_search_preview = tk.Label(preview_area, text="No image selected", bg=BG,
                                             fg=MUTED, height=6, width=28)
        self.image_search_preview.pack(side="left", padx=(8, 20))
        self.image_search_status = self.label(preview_area,
                    "Select an image to compare with the bookstore's uploaded book images.",
                    10, fg=MUTED, wraplength=520)
        self.image_search_status.pack(side="left", anchor="center")

        frame = tk.Frame(self.body, bg=BG)
        frame.pack(fill="both", expand=True, padx=20)
        columns = ("title", "author", "kind", "similarity")
        tree = ttk.Treeview(frame, columns=columns, show="headings", height=7,
                            style="Lumina.Treeview", selectmode="browse")
        for name, title, size in [("title", "Book Title", 300), ("author", "Author", 220),
                                  ("kind", "Matched Image", 130), ("similarity", "Visual Similarity", 125)]:
            tree.heading(name, text=title)
            tree.column(name, width=size, anchor="center" if name in ("kind", "similarity") else "w")
        bar = ttk.Scrollbar(frame, command=tree.yview)
        tree.configure(yscrollcommand=bar.set)
        tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        tree.bind("<Double-1>", lambda _event: self._open_image_match())
        self.image_matches_tree = tree
        self.button(self.body, "View Matching Book", self._open_image_match,
                    TEAL, width=19).pack(pady=(9, 0))


    def _choose_search_image(self):
        path = filedialog.askopenfilename(
            parent=self, title="Choose a cover or illustration to search",
            filetypes=[("Book images", "*.png *.jpg *.jpeg *.webp"), ("All files", "*.*")],
        )
        if not path:
            return
        try:
            image_search.read_image(path)
        except ValueError as exc:
            messagebox.showerror("Invalid image", str(exc), parent=self)
            return
        self.search_image_path = path
        self._show_image_preview(self.image_search_preview, path, 220, 105)
        self.image_search_status.configure(text=f"Selected: {Path(path).name}\nClick Find Matching Books.")
        for item in self.image_matches_tree.get_children():
            self.image_matches_tree.delete(item)


    def _find_image_matches(self):
        if not self.search_image_path:
            messagebox.showinfo("Choose an image", "Select a cover or illustration first.", parent=self)
            return
        self.image_search_status.configure(text="Comparing with locally uploaded book images...")
        self.update_idletasks()
        try:
            results = db.search_book_images(self.search_image_path)
        except ValueError as exc:
            messagebox.showerror("Image Search", str(exc), parent=self)
            return
        for item in self.image_matches_tree.get_children():
            self.image_matches_tree.delete(item)
        for result in results:
            self.image_matches_tree.insert("", "end", iid=str(result["book_id"]), values=(
                result["title"], result["author"], result["kind"],
                f"{result['similarity']} / 100",
            ))
        self.image_search_status.configure(
            text=f"{len(results)} matching book(s) found. Select one and click View Matching Book."
            if results else "No matching book image found. Ask the Superuser to upload a reference cover or figure."
        )


    def _open_image_match(self):
        selected = self.image_matches_tree.selection()
        if selected:
            self.show_book(int(selected[0]))
        else:
            messagebox.showinfo("Choose a match", "Select a matching book first.", parent=self)


    def show_book_images(self, book_id):
        """Let customers and visitors view uploaded book covers and illustrations."""
        book = db.get_book(book_id)
        if book is None:
            self.show_catalog()
            return
        images = db.list_book_images(book_id)
        self.clear()
        self.title_label(self.body, f"Images — {book['title']}",
                         "Book covers and internal figures uploaded by the Superuser.")
        if not images:
            self.label(self.body, "No book images have been uploaded yet.", 11, fg=MUTED).pack(pady=40)
        else:
            index = tk.IntVar(value=0)
            preview = tk.Label(self.body, text="", bg=BG)
            preview.pack(pady=(5, 10), expand=True)
            description = self.label(self.body, "", 10, fg=DARK, wraplength=740)
            description.pack(pady=7)
            counter = self.label(self.body, "", 9, fg=MUTED)
            counter.pack(pady=4)

            def refresh():
                image = images[index.get()]
                path = db.image_path(image["stored_filename"])
                self._show_image_preview(preview, path, 380, 270)
                description.configure(text=f"{image['kind']}: {image['caption'] or image['original_filename']}")
                counter.configure(text=f"Image {index.get() + 1} of {len(images)}")

            def move(delta):
                index.set((index.get() + delta) % len(images))
                refresh()

            navigation = tk.Frame(self.body, bg=BG)
            navigation.pack(pady=7)
            self.button(navigation, "Previous", lambda: move(-1), BLUE, width=12).pack(side="left", padx=8)
            self.button(navigation, "Next", lambda: move(1), TEAL, width=12).pack(side="left", padx=8)
            refresh()
        self.button(self.body, "Back to Book", lambda: self.show_book(book_id),
                    DARK, width=16).pack(pady=15)


