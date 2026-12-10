"""Local RAG selection and role-permission tests; Ollama is mocked out."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import chatbot
import database as db


class TestChatbot(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original_db = db.DB_PATH
        self.original_dir = db.DATA_DIR
        db.DATA_DIR = Path(self.temp.name)
        db.DB_PATH = db.DATA_DIR / "chatbot.sqlite3"
        db.init_db()
        self.customer = db.create_user("ReaderChat")
        self.admin = db.create_user("SuperChat", "SU")

    def tearDown(self):
        db.DB_PATH, db.DATA_DIR = self.original_db, self.original_dir
        self.temp.cleanup()

    @patch.object(chatbot, "_call_ollama", return_value="A fictional answer")
    def test_catalog_question_is_rag(self, inference):
        result = chatbot.answer("What books are available?", self.customer)
        self.assertIn("RAG", result["label"])
        self.assertIn("Pride and Prejudice", inference.call_args.args[0])

    @patch.object(chatbot, "_call_ollama", return_value="Hello")
    def test_general_question_is_llm(self, inference):
        result = chatbot.answer("Why is reading enjoyable?", self.customer)
        self.assertEqual(result["label"], "[LLM - Ollama local model]")
        self.assertEqual(result["answer"], "Hello")

    @patch.object(chatbot, "_call_ollama")
    def test_guest_cannot_read_financial_totals(self, inference):
        response = chatbot.answer("Show me total sales revenue", None)
        self.assertEqual(response["label"], "[Access control]")
        inference.assert_not_called()

    @patch.object(chatbot, "_call_ollama")
    def test_customer_cannot_read_financial_totals(self, inference):
        response = chatbot.answer("Show me total sales revenue", self.customer)
        self.assertEqual(response["label"], "[Access control]")
        inference.assert_not_called()

    @patch.object(chatbot, "_call_ollama")
    def test_superuser_can_read_financial_totals(self, inference):
        response = chatbot.answer("Show me total sales revenue", self.admin)
        self.assertIn("RAG", response["label"])
        self.assertIn("superuser financial data", response["label"])
        self.assertIn("Total purchase transactions", response["answer"])
        self.assertIn("total customer payments:", response["answer"])
        inference.assert_not_called()

    @patch.object(chatbot, "_call_ollama")
    def test_superuser_exact_revenue_question_returns_database_figures(self, inference):
        response = chatbot.answer("Show me the total revenue of Lumina Smart Bookstore.", self.admin)
        self.assertIn("total customer payments: $0.00", response["answer"])
        self.assertNotIn("not publicly available", response["answer"].lower())
        inference.assert_not_called()

    @patch.object(chatbot, "_call_ollama")
    def test_guest_cannot_read_private_account(self, inference):
        response = chatbot.answer("What is my wallet balance?", None)
        self.assertEqual(response["label"], "[Access control]")
        inference.assert_not_called()

    @patch.object(chatbot, "_call_ollama", return_value="Your balance is $20.00")
    def test_customer_can_see_own_wallet(self, inference):
        response = chatbot.answer("What is my wallet balance?", self.customer)
        self.assertIn("RAG", response["label"])
        self.assertIn("ReaderChat", inference.call_args.args[0])
        self.assertNotIn("SuperChat", inference.call_args.args[0])

    def test_empty_question_is_rejected(self):
        with self.assertRaises(ValueError):
            chatbot.answer("    ")


if __name__ == "__main__":
    unittest.main()
