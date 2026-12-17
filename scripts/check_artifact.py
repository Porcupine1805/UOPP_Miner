"""Verify the release contents against the bundled SHA-256 manifest."""

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def main():
    manifest = ROOT / "SHA256SUMS.txt"
    files = manifest.read_text(encoding="utf-8").splitlines()
    for line in files:
        expected, name = line.split("  ", 1)
        path = (ROOT / name).resolve()
        if not path.is_relative_to(ROOT) or not path.is_file() or digest(path) != expected:
            raise SystemExit(f"Missing or changed file: {name}")
    print(f"Verified {len(files)} files.")


if __name__ == "__main__":
    main()
