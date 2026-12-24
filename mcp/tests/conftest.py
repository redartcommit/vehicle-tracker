import os

# Read when api_client.py is imported. A fake address, so tests never touch the real API.
os.environ.setdefault("API_URL", "https://example.invalid")
