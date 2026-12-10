"""ReviewsMixin: existing application methods, separated by responsibility."""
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

class ReviewsMixin:
    def _show_reviews(self, book_id, parent, expanded=False, bind_scroll=None):
        average, count = db.avg_rating(book_id)
        tk.Label(parent, text="Customer reviews", bg=BG, fg=DARK,
                 font=self.section_font).pack(anchor="w")
        tk.Label(parent, text=f"{average:.1f}/5 weighted rating • {count} reviews", bg=BG,
                 fg=TEXT, font=("Segoe UI", 13, "bold")).pack(anchor="w", pady=5)
        distribution = tk.Frame(parent, bg=BG)
        distribution.pack(fill="x", pady=(2, 8))
        all_rows = list(db.reviews_for_book(book_id))
        bars = []
        for stars in range(5, 0, -1):
            n = sum(1 for r in all_rows if r["stars"] == stars)
            fraction = n / len(all_rows) if all_rows else 0
            line = tk.Frame(distribution, bg=BG)
            line.pack(fill="x", pady=2)
            tk.Label(line, text=f"{stars} ★", bg=BG, fg=TEXT, width=5).pack(side="left")
            tk.Label(line, text=f"{fraction:.0%} ({n})", bg=BG, fg=MUTED, width=12, anchor="e").pack(side="right")
            bar = tk.Canvas(line, width=650, height=9, bg="#dedede", highlightthickness=0)
            bar.pack(side="left", fill="x", expand=True, padx=6)
            def draw_bar(event, widget=bar, ratio=fraction):
                widget.delete("all")
                if ratio:
                    widget.create_rectangle(0, 0, event.width * ratio, event.height, fill="#D49A16", outline="")
            bar.bind("<Configure>", draw_bar)
            bars.append(bar)
        tk.Label(distribution, text="Distribution by review count (unweighted)", bg=BG, fg=MUTED).pack(anchor="w", pady=(3, 0))
        def resize_bars(event=None):
            available = max(100, min(650, parent.master.winfo_width() - 220))
            for bar in bars:
                bar.configure(width=available)
        parent.master.bind("<Configure>", resize_bars, add="+")
        resize_bars()
        sort = ttk.Combobox(parent, values=("Most recent", "Highest rated", "Lowest rated"), state="readonly")
        sort.set("Most recent")
        sort.pack(anchor="w", pady=5)
        area = tk.Frame(parent, bg=BG)
        area.pack(fill="x")
        show_all = tk.BooleanVar(value=expanded)
        def refresh(event=None):
            rows = list(db.reviews_for_book(book_id))
            if sort.get() != "Most recent":
                rows.sort(key=lambda r: r['stars'], reverse=sort.get()=="Highest rated")
            for child in area.winfo_children():
                child.destroy()
            if not rows:
                tk.Label(area, text="No reviews yet.", bg=BG, fg=MUTED).pack(anchor="w")
            for r in (rows if show_all.get() else rows[:2]):
                card = tk.Frame(area, bg=WHITE, padx=12, pady=6, highlightbackground="#dddddd", highlightthickness=1)
                card.pack(fill="x", pady=3)
                header = tk.Frame(card, bg=WHITE)
                header.pack(fill="x")
                tk.Label(header, text=r['reviewer'], bg=WHITE, fg=TEXT, font=("Segoe UI", 11, "bold")).pack(side="left")
                if r['verified']:
                    tk.Label(header, text="Verified purchase", bg=WHITE, fg=GREEN).pack(side="left", padx=10)
                tk.Label(header, text=review_date(r['created_at']), bg=WHITE, fg=MUTED).pack(side="right")
                tk.Label(card, text="★"*r['stars']+"☆"*(5-r['stars']), bg=WHITE, fg="#B77900", font=("Segoe UI", 14)).pack(anchor="w")
                comment = tk.Label(card, text=r['body'], bg=WHITE, fg=TEXT, justify="left", anchor="w", wraplength=600)
                comment.pack(fill="x", anchor="w")
                card.bind("<Configure>", lambda e, label=comment: label.configure(wraplength=max(100, e.width-30)))
            toggle.configure(text="Show fewer reviews" if show_all.get() else f"Show all {count} reviews")
            if bind_scroll:
                bind_scroll(area)
        def toggle_reviews():
            show_all.set(not show_all.get())
            refresh()
        toggle = self.button(parent, "Show all reviews", toggle_reviews, TEAL, width=17)
        toggle.configure(pady=6)
        if count > 2:
            toggle.pack(pady=8)
        sort.bind("<<ComboboxSelected>>", refresh)
        refresh()


    def _review(self, book_id, win):
        user = self.user()
        existing = next((r for r in db.reviews_for_book(book_id) if user and r['user_id']==self.user_id), None)
        for child in win.winfo_children():
            child.destroy()
        def close_form():
            win.pack_forget()
            for child in win.winfo_children():
                child.destroy()
        tk.Label(win, text="Edit your review" if existing else "Write a review", bg=WHITE,
                 fg=TEXT, font=("Segoe UI", 19, "bold")).pack(pady=(10, 3))
        tk.Label(win, text=db.get_book(book_id)['title'], bg=WHITE, fg=MUTED, wraplength=480).pack()
        rating = tk.IntVar(value=existing['stars'] if existing else 0)
        stars = tk.Frame(win, bg=WHITE)
        stars.pack(pady=3)
        buttons = []
        status = tk.Label(win, bg=WHITE, fg=MUTED)
        def choose(n):
            rating.set(n)
            for i, button in enumerate(buttons, 1):
                button.configure(text="★" if i<=n else "☆", fg="#B77900" if i<=n else MUTED)
            status.configure(text=f"{n}/5 — { ['', 'Poor', 'Fair', 'Average', 'Very good', 'Excellent'][n]}" if n else "Select a rating")
        for n in range(1, 6):
            button = tk.Button(stars, text="☆", font=("Segoe UI", 21), bg=WHITE, relief="flat", command=lambda n=n: choose(n))
            button.pack(side="left")
            buttons.append(button)
        status.pack()
        choose(rating.get())
        nickname = tk.StringVar()
        if not user:
            tk.Label(win, text="Visitor nickname", bg=WHITE, fg=TEXT).pack(anchor="w", padx=18, pady=(6, 2))
            nick_frame = tk.Frame(win, bg=WHITE, highlightbackground="#AAB2BA",
                                  highlightcolor=TEAL, highlightthickness=1, padx=9, pady=7)
            nick_frame.pack(fill="x", padx=18)
            nick_entry = tk.Entry(nick_frame, textvariable=nickname, font=self.font,
                                  bg=WHITE, fg=TEXT, relief="flat", bd=0)
            nick_entry.pack(fill="x")
            nick_entry.bind("<FocusIn>", lambda e: nick_frame.configure(highlightbackground=TEAL))
            nick_entry.bind("<FocusOut>", lambda e: nick_frame.configure(highlightbackground="#AAB2BA"))
            tk.Label(win, text="Enter your nickname", bg=WHITE, fg=MUTED).pack(anchor="w", padx=18, pady=(2, 0))
        tk.Label(win, text="Your review", bg=WHITE, fg=TEXT).pack(anchor="w", padx=18, pady=(8, 2))
        body = tk.Text(win, height=4, width=58, wrap="word", font=self.font,
                       bg=WHITE, fg=TEXT, relief="flat", bd=0, padx=9, pady=8,
                       highlightthickness=1, highlightbackground="#AAB2BA", highlightcolor=TEAL)
        body.pack(fill="x", padx=18)
        tk.Label(win, text="Share your thoughts about this book.", bg=WHITE, fg=MUTED).pack(anchor="w", padx=18, pady=(2, 0))
        if existing:
            body.insert("1.0", existing['body'])
        counter = tk.Label(win, bg=WHITE, fg=MUTED)
        counter.pack(anchor="e", padx=18, pady=(2, 0))
        def update_counter(event=None):
            length = len(body.get("1.0", "end-1c"))
            counter.configure(text=f"{length}/500 characters", fg="#B91C1C" if length > 500 else MUTED)
            body.edit_modified(False)
        body.bind("<<Modified>>", update_counter)
        update_counter()
        def submit():
            comment = body.get("1.0", "end-1c").strip()
            if len(body.get("1.0", "end-1c"))>500:
                messagebox.showerror("Review error", "Please use 500 characters or fewer.", parent=self)
                return
            try:
                blocked = db.add_review(book_id, self.user_id, nickname.get(), rating.get(), comment,
                                        edit_id=existing['id'] if existing else None)
            except ValueError as exc:
                messagebox.showerror("Review error", str(exc), parent=self)
                return
            updated = self.user()
            close_form()
            if blocked:
                warnings = updated['warning_count'] if updated else db.get_guest_warning_count(nickname.get())
                msg = f"Your review contains too many prohibited words and was blocked.\nWarnings: {warnings}."
                if updated and updated['suspended']:
                    msg += "\nYour account is suspended. Contact the super-user."
                elif user and user['role']=='VC' and updated and updated['role']=='RC':
                    msg += "\nYour VIP status has been removed."
                messagebox.showwarning("Review blocked", msg, parent=self)
            else:
                messagebox.showinfo("Review posted", "Your review has been saved.", parent=self)
            if updated and updated['suspended']:
                self.user_id = None
                self.show_home()
            else:
                self.show_book(book_id, record_view=False, show_reviews=True)
        actions = tk.Frame(win, bg=WHITE)
        actions.pack(anchor="e", padx=18, pady=(5, 10))
        self.button(actions, "Cancel", close_form, DARK, width=9).pack(side="left", padx=(0, 6))
        self.button(actions, "Submit Review", submit, TEAL, width=13).pack(side="left")


    def show_taboo_manager(self):
        """Super-user can add and remove individual taboo words."""
        if self.role() != "SU":
            messagebox.showerror("Access denied", "Super-user access required.", parent=self)
            return
        self.clear()
        self.title_label(self.body, "Taboo Word Management", "Words are masked in comments; comments with 4+ occurrences are blocked.")

        area = tk.Frame(self.body, bg=BG)
        area.pack(padx=65, pady=(20, 5), fill="both", expand=True)
        left = tk.Frame(area, bg=BG)
        left.pack(side="left", fill="both", expand=True, padx=(0, 26))
        self.label(left, "Current taboo words", 12, True).pack(anchor="w", pady=(0, 8))
        self.taboo_listbox = tk.Listbox(left, font=self.font, height=12, selectmode="browse")
        self.taboo_listbox.pack(fill="both", expand=True)

        right = tk.Frame(area, bg=BG)
        right.pack(side="left", anchor="n")
        self.label(right, "Add one word", 11, True).pack(anchor="w", pady=(0, 8))
        self.taboo_entry = tk.Entry(right, font=self.font, width=23)
        self.taboo_entry.pack(ipady=7, pady=(0, 9))
        self.taboo_entry.bind("<Return>", lambda _event: self._admin_add_taboo_word())
        self.button(right, "Add Word", self._admin_add_taboo_word, GREEN, width=17).pack(pady=5)
        self.button(right, "Remove Selected", self._admin_remove_taboo_word, TEAL, width=17).pack(pady=5)
        self.button(right, "Back to Admin", self.show_admin, DARK, width=17).pack(pady=(22, 5))
        self._refresh_taboo_words()


    def _refresh_taboo_words(self):
        self.taboo_listbox.delete(0, tk.END)
        for word in db.list_taboo_words():
            self.taboo_listbox.insert(tk.END, word)


    def _admin_add_taboo_word(self):
        if self.role() != "SU":
            return
        try:
            db.add_taboo_word(self.user_id, self.taboo_entry.get())
        except ValueError as exc:
            messagebox.showerror("Cannot add word", str(exc), parent=self)
            return
        self.taboo_entry.delete(0, tk.END)
        self._refresh_taboo_words()
        messagebox.showinfo("Saved", "Taboo word added.", parent=self)


    def _admin_remove_taboo_word(self):
        if self.role() != "SU":
            return
        selection = self.taboo_listbox.curselection()
        if not selection:
            messagebox.showinfo("Select a word", "Select a taboo word to remove.", parent=self)
            return
        word = self.taboo_listbox.get(selection[0])
        if not messagebox.askyesno("Remove taboo word", f"Remove '{word}'?", parent=self):
            return
        try:
            db.remove_taboo_word(self.user_id, word)
        except ValueError as exc:
            messagebox.showerror("Cannot remove word", str(exc), parent=self)
            return
        self._refresh_taboo_words()


    def show_order_lists(self):
        """Show books qualifying for automatic ordering decisions."""
        if self.role() != "SU":
            messagebox.showerror("Access denied", "Super-user access required.", parent=self)
            return
        self.clear()
        self.title_label(self.body, "Automatic Book Order Lists", "More than 3 published reviews are required; verified ratings count twice.")
        decisions = db.book_order_lists()
        tabs = ttk.Notebook(self.body)
        tabs.pack(fill="both", expand=True, padx=33, pady=(15, 12))
        for key, tab_title, rule in [
            ("to_order", "To Order", "Weighted average greater than 4"),
            ("no_order", "No Order", "Weighted average less than 2"),
        ]:
            pane = tk.Frame(tabs, bg=BG)
            tabs.add(pane, text=f"{tab_title} ({len(decisions[key])})")
            self.label(pane, rule, 10, fg=MUTED).pack(pady=12)
            table = ttk.Treeview(pane, columns=("book", "rating", "reviews"),
                                 show="headings", style="Lumina.Treeview", height=9)
            for col, heading, width in [
                ("book", "Book Title", 420),
                ("rating", "Weighted Rating", 140),
                ("reviews", "Published Reviews", 140),
            ]:
                table.heading(col, text=heading)
                table.column(col, width=width, anchor="w" if col == "book" else "center")
            for item in decisions[key]:
                table.insert("", "end", values=(item["title"],
                    f"{item['weighted_average']:.2f} / 5", item["review_count"]))
            table.pack(fill="both", expand=True, padx=15, pady=(0, 12))
            if not decisions[key]:
                self.label(pane, "No books currently meet this rule.", 10, fg=MUTED).pack(pady=(0, 8))
        self.button(self.body, "Back to Admin", self.show_admin, DARK, width=17).pack(pady=9)


    def show_review_warnings(self):
        """List customer warning counts; look up visitor warnings by nickname."""
        if self.role() != "SU":
            messagebox.showerror("Access denied", "Super-user access required.", parent=self)
            return
        self.clear()
        self.title_label(self.body, "Review Warnings", "Blocked comments increment warnings; customer status and VIP role may change.")
        self.label(self.body, "Registered Customer Warnings", 12, True).pack(pady=(10, 8))
        table = ttk.Treeview(self.body, columns=("id", "name", "role", "warnings", "status"),
                             show="headings", style="Lumina.Treeview", height=8)
        for col, heading, width in [
            ("id", "ID", 55), ("name", "Customer", 250), ("role", "Role", 100),
            ("warnings", "Warnings", 130), ("status", "Status", 150),
        ]:
            table.heading(col, text=heading)
            table.column(col, width=width, anchor="w" if col == "name" else "center")
        for customer in db.list_users():
            full_customer = db.get_user(user_id=customer["id"])
            table.insert("", "end", values=(
                customer["id"], customer["username"], customer["role"],
                full_customer["warning_count"],
                "Suspended" if customer["suspended"] else "Active",
            ))
        table.pack(fill="x", padx=46)

        guest = tk.Frame(self.body, bg=BG)
        guest.pack(pady=(28, 0))
        self.label(guest, "Visitor warnings (nickname)", 11, True).pack(pady=(0, 7))
        guest_search = tk.Frame(guest, bg=BG)
        guest_search.pack()
        self.guest_warning_name = tk.Entry(guest_search, font=self.font, width=25)
        self.guest_warning_name.pack(side="left", padx=8, ipady=5)
        self.button(guest_search, "Look Up", self._admin_lookup_guest_warnings,
                    BLUE, width=10).pack(side="left", padx=8)
        self.guest_warning_result = self.label(guest, "Enter a visitor nickname to check its warning count.", 10, fg=MUTED)
        self.guest_warning_result.pack(pady=9)
        self.label(guest, "Nicknames do not reliably identify an individual visitor.", 9, fg=MUTED).pack()
        self.button(self.body, "Back to Admin", self.show_admin, DARK, width=17).pack(pady=18)


    def _admin_lookup_guest_warnings(self):
        if self.role() != "SU":
            return
        nickname = self.guest_warning_name.get().strip()
        if not nickname:
            messagebox.showinfo("Nickname needed", "Enter a visitor nickname.", parent=self)
            return
        count = db.get_guest_warning_count(nickname)
        self.guest_warning_result.configure(text=f"{nickname}: {count} blocked-comment warning(s)")


