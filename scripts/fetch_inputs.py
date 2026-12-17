"""Fetch official inputs and check their uncompressed SHA-256 fingerprints."""

import argparse
import json
import shutil
import urllib.request
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from check_artifact import ROOT, digest


def fetch(entry, target):
    target.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="input-", dir=target.parent) as temporary:
        work = Path(temporary)
        candidate = work / "payload"
        archive_member = entry.get("member")
        received = work / "download.zip" if archive_member else candidate
        request = urllib.request.Request(entry["url"], headers={"User-Agent": "UOPP reproducibility artifact"})
        with urllib.request.urlopen(request, timeout=90) as remote, received.open("xb") as local:
            shutil.copyfileobj(remote, local)
        if archive_member:
            with ZipFile(received) as archive:
                matches = [item for item in archive.infolist() if PurePosixPath(item.filename).name == archive_member]
                if len(matches) != 1 or matches[0].file_size != entry["bytes"]:
                    raise ValueError(f"Unexpected archive member for {target.name}")
                with archive.open(matches[0]) as source, candidate.open("xb") as local:
                    shutil.copyfileobj(source, local)
        if not matches_source(candidate, entry):
            raise ValueError(f"Publisher download differs from the recorded input: {target.name}")
        if target.exists():
            raise ValueError(f"A file appeared while downloading: {target}")
        candidate.replace(target)


def matches_source(path, entry):
    return path.is_file() and path.stat().st_size == entry["bytes"] and digest(path) == entry["sha256"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=("mining", "appliances", "refit"))
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if args.group == "refit" and not args.verify_only:
        parser.error("Use reviewer_dec_refit_download.py for resumable REFIT downloads, then verify-only here.")
    manifest = json.loads((ROOT / "data/input_sources.json").read_text(encoding="utf-8"))
    try:
        for entry in manifest[args.group]:
            target = ROOT / entry["file"]
            if not target.exists() and not args.verify_only:
                print(f"Downloading {target.name}", flush=True)
                fetch(entry, target)
            if not matches_source(target, entry):
                raise ValueError(f"Missing or changed input: {target.relative_to(ROOT)}. See docs/DATA_SOURCES.md.")
            print(f"Verified {target.relative_to(ROOT)}", flush=True)
    except (OSError, ValueError, EOFError, BadZipFile) as error:
        parser.exit(2, f"ERROR: {error}\n")


if __name__ == "__main__":
    main()
