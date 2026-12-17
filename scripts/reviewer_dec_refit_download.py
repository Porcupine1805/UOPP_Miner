"""Resume the REFIT files without changing the registered evaluation code."""

import argparse
import shutil
import subprocess
import time
from pathlib import Path

from reviewer_benchmark import exclusive
from reviewer_dec_refit import HOUSES, RECORD, md5, raw_file

RETRYABLE_CURL = {5, 6, 7, 16, 18, 28, 52, 55, 56, 92, 95, 96}
RETRYABLE_HTTP = {408, 429, 500, 502, 503, 504}
MAX_STALLED_ATTEMPTS = 4


def download_file(curl, url, file, digest):
    if file.exists():
        if md5(file) != digest:
            raise ValueError(f"Publisher MD5 mismatch: {file}. Restore the verified file.")
        print(f"Verified existing {file.name}; download skipped.", flush=True)
        return

    part = file.with_suffix(".csv.part")
    if not (part.is_file() and md5(part) == digest):
        stalled = 0
        while True:
            before = part.stat().st_size if part.is_file() else 0
            print(f"{file.name}: continuing from {before:,} bytes.", flush=True)
            result = subprocess.run([curl, "--disable", "--fail", "--location", "--connect-timeout", "30",
                                     "--speed-limit", "1", "--speed-time", "90", "--continue-at", "-",
                                     "--output", str(part), "--write-out", "%{http_code}", url],
                                    stdout=subprocess.PIPE, text=True, check=False)
            status = int(result.stdout.strip() or 0)
            after = part.stat().st_size if part.is_file() else 0
            if result.returncode == 0 or status == 416:
                if part.is_file() and md5(part) == digest:
                    break
                raise ValueError(f"The publisher MD5 does not match {part} (HTTP {status}). The partial file was kept.")
            if result.returncode not in RETRYABLE_CURL and status not in RETRYABLE_HTTP:
                raise ValueError(f"curl {result.returncode}, HTTP {status} for {file.name}. Kept {after:,} bytes in {part}.")
            stalled = 0 if after > before else stalled + 1
            if stalled >= MAX_STALLED_ATTEMPTS:
                raise ValueError(f"No download progress in {stalled} attempts (curl {result.returncode}, HTTP {status}). "
                                 f"Kept {after:,} bytes in {part}. Run the same command again when the connection recovers.")
            delay = 2 ** max(1, stalled)
            print(f"Transfer interrupted (curl {result.returncode}, HTTP {status}). Kept {after:,} bytes. "
                  f"Retrying in {delay}s.", flush=True)
            time.sleep(delay)

    if file.exists():
        raise ValueError(f"A file appeared during download: {file}. Both files were kept.")
    part.replace(file)
    print(f"Verified publisher MD5: {file.name}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rawdir", type=Path, required=True)
    args = parser.parse_args()
    curl = shutil.which("curl.exe") or shutil.which("curl")
    if not curl:
        parser.error("Install curl or place the verified CSVs in --rawdir.")
    raw = args.rawdir.resolve()
    try:
        with exclusive(raw):
            for house, digest in HOUSES.items():
                file = raw_file(raw, house)
                download_file(curl, f"{RECORD}/files/{file.name}?download=1", file, digest)
    except (OSError, ValueError) as error:
        parser.exit(2, f"ERROR: {error}\n")
    except KeyboardInterrupt:
        parser.exit(130, "Download interrupted. Rerun the same command to continue from the saved bytes.\n")
    print("REFIT download verification complete for Houses 1, 2 and 3.", flush=True)


if __name__ == "__main__":
    main()
