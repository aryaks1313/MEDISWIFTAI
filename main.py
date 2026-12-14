"""Local demo entry point for uvicorn main:app --reload."""

from backend.demo import configure_demo, seed_demo

configure_demo()

from backend.main import app

seed_demo()
