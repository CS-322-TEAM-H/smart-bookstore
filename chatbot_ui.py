"""ChatbotMixin: existing application methods, separated by responsibility."""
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

class ChatbotMixin:
    def show_chatbot(self):
        self.clear()
        self.title_label(self.body, "Lumina AI Chatbot", "Your intelligent bookstore assistant | Local Ollama")
        panel = tk.Frame(self.body, bg="#ffffff", highlightbackground="#dce5df", highlightthickness=1)
        panel.pack(fill="both", expand=True, padx=35, pady=(0, 12))
        controls = tk.Frame(panel, bg="#ffffff", padx=18, pady=12)
        controls.pack(side="bottom", fill="x")
        self.chat_status = tk.Label(controls, text="Ready | Local AI, no cloud API needed", bg="#ffffff", fg=MUTED, font=("Segoe UI", 9))
        self.chat_status.pack(side="bottom", anchor="w", pady=(8, 0))
        entry_row = tk.Frame(controls, bg="#ffffff")
        entry_row.pack(side="bottom", fill="x")
        self.chat_entry = tk.Entry(entry_row, font=self.font, relief="flat", bg="#f4f7f5", fg=TEXT, highlightthickness=1, highlightbackground="#dce5df", highlightcolor=GREEN)
        self.chat_entry.pack(side="left", fill="x", expand=True, ipady=10, padx=(0, 10))
        self.chat_send_btn = self.button(entry_row, "Send", self._chat_send, GREEN, width=10)
        self.chat_send_btn.pack(side="right")
        self.chat_entry.bind("<Return>", lambda event: self._chat_send())
        self._chat_placeholder = "Ask about books, prices, or reading..."
        self.chat_entry.insert(0, self._chat_placeholder)
        self.chat_entry.configure(fg=MUTED)
        def focus_in(event):
            if self.chat_entry.get() == self._chat_placeholder:
                self.chat_entry.delete(0, tk.END)
                self.chat_entry.configure(fg=TEXT)
        def focus_out(event):
            if not self.chat_entry.get():
                self.chat_entry.insert(0, self._chat_placeholder)
                self.chat_entry.configure(fg=MUTED)
        self.chat_entry.bind("<FocusIn>", focus_in)
        self.chat_entry.bind("<FocusOut>", focus_out)
        suggestions = tk.Frame(controls, bg="#ffffff")
        suggestions.pack(side="top", fill="x", pady=(0, 10))
        tk.Label(suggestions, text="Try asking:", bg="#ffffff", fg=MUTED).pack(side="left", padx=(0, 8))
        questions = [("Available books", "What books are available?"), ("Recommendations", "What books do you recommend?")]
        if self.role() == "SU":
            questions.append(("Sales report", "What is the total sales revenue?"))
        elif self.role() in ("RC", "VC"):
            questions.append(("My balance", "What is my account balance?"))
        def suggest(question):
            if str(self.chat_send_btn.cget("state")) == "disabled":
                return
            self.chat_entry.delete(0, tk.END)
            self.chat_entry.configure(fg=TEXT)
            self.chat_entry.insert(0, question)
            self._chat_send()
        for label, question in questions:
            tk.Button(suggestions, text=label, command=lambda q=question: suggest(q), bg="#e8f4ec", fg="#17653b", relief="flat", padx=12, pady=6, cursor="hand2").pack(side="left", padx=(0, 6))
        transcript = tk.Frame(panel, bg="#f5f7f6")
        transcript.pack(fill="both", expand=True)
        self.chat_text = tk.Text(transcript, wrap="word", state="disabled", bg="#f5f7f6", fg=TEXT, font=self.font, relief="flat", bd=0, padx=22, pady=16)
        scrollbar = ttk.Scrollbar(transcript, command=self.chat_text.yview)
        self.chat_text.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side="right", fill="y")
        self.chat_text.pack(side="left", fill="both", expand=True)
        self.chat_text.tag_configure("assistant_name", foreground="#17653b", font=("Segoe UI", 10, "bold"), spacing1=10, spacing3=5)
        self.chat_text.tag_configure("user_name", foreground="#17653b", justify="right", font=("Segoe UI", 10, "bold"), spacing1=10, spacing3=5)
        self.chat_text.tag_configure("assistant_bubble", background="#ffffff", foreground=TEXT, lmargin1=12, lmargin2=12, rmargin=100, spacing1=8, spacing3=8)
        self.chat_text.tag_configure("user_bubble", background="#187a43", foreground="#ffffff", justify="right", lmargin1=100, lmargin2=100, rmargin=12, spacing1=8, spacing3=8)
        self._chat_append("Assistant", "Hello! How can I help you today? Ask about books, prices, authors, or general reading questions.")


    def _chat_append(self, sender, message):
        is_user = sender == "You"
        heading = sender if is_user or sender == "System" else sender.replace("Assistant", "Lumina Assistant", 1)
        self.chat_text.configure(state="normal")
        self.chat_text.insert(tk.END, heading + "\n", "user_name" if is_user else "assistant_name")
        self.chat_text.insert(tk.END, str(message) + "\n", "user_bubble" if is_user else "assistant_bubble")
        self.chat_text.insert(tk.END, "\n")
        self.chat_text.configure(state="disabled")
        self.chat_text.see(tk.END)


    def _chat_send(self):
        if str(self.chat_send_btn.cget("state")) == "disabled":
            return
        question = self.chat_entry.get().strip()
        if not question or question == self._chat_placeholder:
            return
        if len(question) > 600:
            messagebox.showerror("Question too long", "Use 600 characters or fewer.", parent=self)
            return
        self._chat_append("You", question)
        self.chat_entry.delete(0, tk.END)
        self.chat_send_btn.configure(state="disabled")
        self.chat_status.configure(text="Ollama is generating an answer...")
        result_queue = queue.Queue(maxsize=1)
        request_id = self._chat_request_id
        user_id = self.user_id

        def worker():
            try:
                result_queue.put((True, chatbot.answer(question, user_id)))
            except (chatbot.ChatbotError, ValueError) as exc:
                result_queue.put((False, str(exc)))
            except Exception as exc:
                result_queue.put((False, f"Chat error: {exc}"))

        threading.Thread(target=worker, daemon=True).start()
        self.after(100, lambda: self._chat_poll(result_queue, request_id))


    def _chat_poll(self, result_queue, request_id):
        if self._chat_request_id != request_id:
            return  # User navigated away. Do not update destroyed widgets.
        try:
            ok, result = result_queue.get_nowait()
        except queue.Empty:
            self.after(100, lambda: self._chat_poll(result_queue, request_id))
            return
        if ok:
            self._chat_append("Assistant " + result["label"], result["answer"])
            self.chat_status.configure(text="Ready for another question.")
        else:
            self._chat_append("System", result)
            self.chat_status.configure(text="Check the Ollama model and try again.")
        self.chat_send_btn.configure(state="normal")
        self.chat_entry.focus_set()


