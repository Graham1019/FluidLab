"""Record the Git tree and actual input bytes used for offline device evidence."""
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_receipt(files):
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    hashes = {}
    for path in sorted(set(files)):
        name = path.relative_to(ROOT).as_posix()
        blob = subprocess.check_output(["git", "show", commit + ":" + name], cwd=ROOT)
        hashes[name] = digest(path)
        if hashes[name] != hashlib.sha256(blob).hexdigest():
            raise ValueError("Evidence input differs from " + commit + ": " + name)
    return dict(source_commit=commit, source_sha256=hashes,
                generated_utc=datetime.now(timezone.utc).isoformat())


def check_unchanged(receipt):
    for name, expected in receipt["source_sha256"].items():
        if digest(ROOT / name) != expected:
            raise ValueError("Input changed during evidence capture: " + name)
