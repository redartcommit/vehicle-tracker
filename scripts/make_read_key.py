import secrets
import hashlib


def make_read_key() -> tuple[str, str]:
    key = secrets.token_urlsafe(32)
    key_hash = hashlib.sha256(key.encode("utf-8")).hexdigest()
    return key, key_hash


if __name__ == "__main__":
    key, key_hash = make_read_key()
    print(f"Read key (save in password manager): {key}")
    print(f"READ_KEY_HASH (for Terraform): {key_hash}")