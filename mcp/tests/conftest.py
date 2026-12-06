import os

# tracker.py reads these at import time. Fake values, so tests never touch the real API.
os.environ.setdefault("API_URL", "https://example.invalid")
os.environ.setdefault("READ_KEY", "test-read-key")