"""Immutable plans and durable, hash-checked checkpoints for the December revision."""

from pathlib import Path
from uuid import uuid4

from publication_benchmark import sha256, write_rows
from reviewer_benchmark import publish, read_json


def frozen_plan(out, identity, make_plan):
    path = out / "protocol.json"
    if path.exists():
        plan = read_json(path)
        changed = [key for key in sorted(identity.keys() | plan["identity"].keys())
                   if identity.get(key) != plan["identity"].get(key)]
        if changed:
            raise ValueError(f"Frozen fields changed: {', '.join(changed)}. Keep {out}; use a new --outdir.")
        return plan
    if any(item.name not in {".lock", "work"} and not item.name.startswith(".protocol.json-")
           for item in out.iterdir()):
        raise ValueError(f"Choose an empty output directory for the new plan: {out}")
    plan = dict(identity=identity, **make_plan())
    publish(path, plan)
    return plan


def hash_files(folder):
    return {p.relative_to(folder).as_posix(): sha256(p) for p in sorted(folder.rglob("*")) if p.is_file()}


def checkpoint(out, key):
    marker = out / "checkpoints" / f"{key}.json"
    if not marker.exists():
        return None
    record = read_json(marker)
    if record["protocol_sha256"] != sha256(out / "protocol.json") or record["key"] != key:
        raise ValueError(f"Checkpoint belongs to another protocol or block: {marker}")
    folder = (out / record["attempt"]).resolve()
    if folder.parent != out / "attempts" / key or not folder.is_dir():
        raise ValueError(f"Missing or invalid checkpoint attempt: {folder}")
    actual = hash_files(folder)
    if actual != record["files"]:
        changed = [name for name in sorted(actual.keys() | record["files"].keys())
                   if actual.get(name) != record["files"].get(name)]
        raise ValueError(f"Restore changed checkpoint artifacts in {folder}: {', '.join(changed)}")
    return folder


def attempt(out, key):
    folder = out / "attempts" / key / uuid4().hex[:12]
    folder.mkdir(parents=True)
    return folder


def commit(out, key, folder):
    dest = out / "checkpoints"
    dest.mkdir(exist_ok=True)
    publish(dest / f"{key}.json", dict(key=key, protocol_sha256=sha256(out / "protocol.json"),
                                       attempt=folder.relative_to(out).as_posix(), files=hash_files(folder)))


def atomic_rows(path, rows):
    if not rows:
        raise ValueError(f"No rows for {path}")
    tmp = path.with_name(f".{path.name}-{uuid4().hex}")
    write_rows(tmp, rows)
    tmp.replace(path)
