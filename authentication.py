"""AuthenticationMixin: existing application methods, separated by responsibility."""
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

class AuthenticationMixin:
    def user(self):
        return db.get_user(user_id=self.user_id) if self.user_id else None


    def role(self):
        user = self.user()
        return user["role"] if user else "VS"


    def _auth_form(self, heading, subtitle, button_text, submit):
        self.clear()
        self.title_label(self.body, heading, subtitle)
        form = tk.Frame(self.body, bg=BG)
        form.pack(pady=(65, 4))
        self.label(form, "Username", 11, True).pack(pady=(0, 10))
        entry = tk.Entry(form, font=("Segoe UI", 12), width=39, relief="solid", bd=1,
                         highlightbackground="#c8ccd0", highlightthickness=1)
        entry.pack(ipady=8, pady=(0, 13))
        entry.focus_set()
        entry.bind("<Return>", lambda e: submit(entry.get()))
        self.label(form, "A webcam scan is required. No password or PIN.", 9, fg=MUTED).pack(pady=(0, 18))
        self.button(form, button_text, lambda: submit(entry.get()), GREEN, width=22).pack(pady=7)
        self.button(form, "Back", self.show_home, DARK, width=16).pack(pady=10)
        return form


    def show_login(self):
        self._auth_form("Login to Lumina", "Sign in using your username and registered face.",
                        "Scan Face & Login", self._login)
        self.label(self.body, "New here? Choose Register from the Home page.", 10, fg=MUTED).pack(pady=12)


    def show_register(self):
        self._auth_form("Register for Lumina", "Create a customer account with a face scan.",
                        "Capture Face & Register", self._register_user)
        self.label(self.body, "Please allow camera access and press Q to cancel the camera scan.", 9, fg=MUTED).pack(pady=12)


    def _register_user(self, username):
        username = username.strip()
        if len(username) < 3:
            messagebox.showerror("Username", "Enter a username of at least 3 characters.", parent=self)
            return
        if not messagebox.askokcancel("Face enrollment", "The camera will capture 12 face samples.\nContinue?", parent=self):
            return
        user_id = None
        try:
            user_id = db.create_user(username, "RC")
            profile = enroll(user_id, FACE_DIR)
            db.set_face_profile(user_id, profile)
        except (ValueError, FaceAuthError) as exc:
            if user_id:
                db.delete_pending_user(user_id)
            messagebox.showerror("Registration failed", str(exc), parent=self)
            return
        except Exception as exc:
            if user_id:
                db.delete_pending_user(user_id)
            messagebox.showerror("Registration failed", f"Unexpected error: {exc}", parent=self)
            return
        self.user_id = user_id
        messagebox.showinfo("Registered", "Your customer account and face profile were saved.", parent=self)
        self.show_home()


    def _login(self, username):
        user = db.get_user(username=username.strip())
        if not user:
            messagebox.showerror("Login failed", "Username not found.", parent=self)
            return
        if user["suspended"] or user["balance_cents"] < 0:
            messagebox.showerror("Account suspended", "Ask the super-user to review and reopen your account. A deposit is required if your balance is not positive.", parent=self)
            return
        profile = db.get_face_profile(user["id"])
        if not profile:
            messagebox.showerror("Login failed", "No face profile is enrolled for this account.", parent=self)
            return
        try:
            match, score = verify(profile)
        except FaceAuthError as exc:
            messagebox.showerror("Camera error", str(exc), parent=self)
            return
        if not match:
            messagebox.showerror("Face not recognized", "Face did not match the enrolled profile. Please try again.", parent=self)
            return
        self.user_id = user["id"]
        messagebox.showinfo("Signed in", f"Welcome, {user['username']}!", parent=self)
        self.show_home()


    def logout(self):
        self.user_id = None
        self.show_home()


    def _admin_reopen(self):
        if self.role() != "SU":
            return
        selected = self.customer_table.selection()
        if not selected:
            messagebox.showinfo("Reopen Account", "Select a suspended customer from the table first.", parent=self)
            return
        identifier = int(self.customer_table.item(selected[0], "values")[0])
        customer = db.get_user(user_id=identifier)
        if not customer or customer["role"] == "SU" or not customer["suspended"]:
            messagebox.showerror("Could not reopen", "Select a suspended customer.", parent=self)
            return
        balance = customer["balance_cents"]
        if balance > 0:
            if not messagebox.askyesno("Reopen Account", f"Reopen {customer['username']}?\nCurrent balance: {db.money(balance)}\nNo additional deposit is required.", parent=self):
                return
            amount_cents = 0
        else:
            amount = simpledialog.askstring("Reopen Account", f"Current balance: {db.money(balance)}\nMinimum deposit: {db.money(1-balance)}\nDeposit amount ($):", parent=self)
            if amount is None:
                return
            try:
                amount_cents = to_cents(amount)
            except ValueError as exc:
                messagebox.showerror("Could not reopen", str(exc), parent=self)
                return
        try:
            db.admin_reopen(identifier, amount_cents)
        except ValueError as exc:
            messagebox.showerror("Could not reopen", str(exc), parent=self)
            return
        messagebox.showinfo("Reopened", "Account balance is positive and suspension cleared.", parent=self)
        self.show_admin()


def create_admin():
    db.init_db()
    if db.admin_exists():
        print("An SU account already exists. Do not enroll a second one with this prototype.")
        return
    username = input("Choose super-user username (no password): ").strip()
    user_id = None
    try:
        user_id = db.create_user(username, "SU")
        print("Opening camera. Look at the camera; press Q to cancel.")
        profile = enroll(user_id, FACE_DIR)
        db.set_face_profile(user_id, profile)
        print(f"Super-user '{username}' enrolled. Run: python app.py")
    except (ValueError, FaceAuthError) as exc:
        if user_id:
            db.delete_pending_user(user_id)
        print(f"Setup failed: {exc}")


