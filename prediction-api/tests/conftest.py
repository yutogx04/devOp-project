"""Test setup: use a local SQLite database before the app is imported."""
import os

os.environ["DATABASE_URL"] = "sqlite:///./test.db"
