"""Lumina Smart Bookstore: modular application entry point."""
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

import argparse
from authentication import AuthenticationMixin
from catalog import CatalogMixin
from reading_journey import ReadingJourneyMixin
from chatbot_ui import ChatbotMixin
from transactions import TransactionsMixin
from administration import AdministrationMixin
from reviews import ReviewsMixin
from authentication import create_admin

class LuminaApp(AuthenticationMixin, CatalogMixin, ReadingJourneyMixin, ChatbotMixin, TransactionsMixin, AdministrationMixin, ReviewsMixin, tk.Tk):
    def __init__(self):
        super().__init__()
        db.init_db()
        self.user_id = None
        self._chat_request_id = 0
        self.title("Lumina Smart Bookstore - Group H")
        self.geometry("970x675")
        self.minsize(825, 585)
        self.configure(bg=BG)
        self.font = ("Segoe UI", 11)
        self.heading = ("Segoe UI", 23, "bold")
        self.section_font = ("Segoe UI", 13, "bold")
        self._configure_tree()
        self.show_home()


    def _configure_tree(self):
        s = ttk.Style(self)
        s.configure("Lumina.Treeview", font=("Segoe UI", 10), rowheight=29)
        s.configure("Lumina.Treeview.Heading", font=("Segoe UI", 10, "bold"))


    def clear(self):
        self._chat_request_id += 1
        for widget in self.winfo_children():
            widget.destroy()
        self._header()
        self.body = tk.Frame(self, bg=BG)
        self.body.pack(fill="both", expand=True, padx=30, pady=18)


    def _header(self):
        bar = tk.Frame(self, bg=WHITE, height=54, highlightbackground="#e2e2e2", highlightthickness=1)
        bar.pack(fill="x")
        bar.pack_propagate(False)
        tk.Label(bar, text="Lumina  |  Smart Bookstore", font=("Segoe UI", 13, "bold"), bg=WHITE, fg=TEXT).pack(side="left", padx=20)
        right = tk.Frame(bar, bg=WHITE)
        right.pack(side="right", padx=14)
        self._nav_button(right, "Home", self.show_home)
        self._nav_button(right, "Browse Books", self.show_catalog)
        self._nav_button(right, "AI Chatbot", self.show_chatbot)
        user = self.user()
        if user and user["role"] in ("RC", "VC"):
            self._nav_button(right, "Reading Journey", self.show_reading_journey)
        if user:
            self._nav_button(right, "My Account" if user["role"] != "SU" else "Admin", self.show_account)
            self._nav_button(right, "Logout", self.logout)
        else:
            self._nav_button(right, "Login", self.show_login)


    def _nav_button(self, parent, label, action):
        tk.Button(parent, text=label, command=action, relief="flat", bg=WHITE, fg=DARK,
                  activebackground="#edf3f8", activeforeground=TEXT,
                  font=("Segoe UI", 9), padx=10, pady=9, cursor="hand2", bd=0).pack(side="left", padx=1)


    def button(self, parent, label, action, color=BLUE, width=18, **pack):
        b = tk.Button(parent, text=label, command=action, bg=color, fg=WHITE,
                      activebackground=color, activeforeground=WHITE,
                      font=("Segoe UI", 10, "bold"), bd=0, relief="flat",
                      padx=14, pady=10, width=width, cursor="hand2")
        if pack:
            b.pack(**pack)
        return b


    def label(self, parent, text, size=11, bold=False, fg=TEXT, bg=BG, **pack):
        widget = tk.Label(parent, text=text, font=("Segoe UI", size, "bold" if bold else "normal"),
                          fg=fg, bg=bg, **{"justify": "center", **pack})
        return widget


    def title_label(self, parent, heading, subtext=""):
        self.label(parent, heading, 23, True).pack(pady=(11, 9))
        if subtext:
            self.label(parent, subtext, 10, fg=MUTED).pack(pady=(0, 22))


def main():
    parser = argparse.ArgumentParser(description="Lumina Smart Bookstore GUI prototype")
    parser.add_argument("--create-admin", action="store_true", help="Enroll the first SU using the webcam")
    args = parser.parse_args()
    if args.create_admin:
        create_admin()
    else:
        app = LuminaApp()
        app.mainloop()


if __name__ == "__main__":
    main()
