"""Scan everything in output/ for personal identifiers.

Checks for your Windows username, computer name, home-folder path and any
extra terms you pass (e.g. your email). Nothing is sent anywhere; the scan
runs locally and prints its findings.

Usage:
    python privacy_check.py
    python privacy_check.py --term "your.name@example.com" --term "Your Name"
"""
from __future__ import annotations

import argparse
import getpass
import os
import socket
import sys
import zipfile
from pathlib import Path

import config

MIN_TERM_LENGTH = 4


def default_terms() -> list[str]:
    candidates = [
        _safe(getpass.getuser),
        os.environ.get("USERNAME"),
        os.environ.get("USER"),
        _safe(socket.gethostname),
        os.environ.get("COMPUTERNAME"),
        str(Path.home()),
        str(Path.home()).replace("\\", "/"),
        str(Path.home()).replace("\\", "\\\\"),
    ]
    return _unique(candidates)


def _safe(fn) -> str | None:
    try:
        return fn()
    except Exception:
        return None


def _unique(values) -> list[str]:
    seen, result = set(), []
    for value in values:
        if not value or len(value) < MIN_TERM_LENGTH:
            continue
        key = value.casefold()
        if key not in seen:
            seen.add(key)
            result.append(value)
    return result


def _file_texts(path: Path):
    """Yield (label, text) for a file; .xlsx files are scanned part by part."""
    if path.suffix.lower() == ".xlsx":
        with zipfile.ZipFile(path) as archive:
            for member in archive.namelist():
                yield f"{path.name}:{member}", archive.read(member).decode("utf-8", "ignore")
    else:
        # utf-8 with errors ignored keeps every ASCII byte, so binary files
        # (PNG) are still checked for plain-text identifiers.
        yield path.name, path.read_bytes().decode("utf-8", "ignore")


def scan(root: Path, terms: list[str]) -> list[tuple[str, str, int]]:
    hits: list[tuple[str, str, int]] = []
    lowered_terms = [(t, t.casefold()) for t in terms]
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        rel = path.relative_to(root.parent).as_posix()
        try:
            for label, text in _file_texts(path):
                lowered = text.casefold()
                for original, term in lowered_terms:
                    count = lowered.count(term)
                    if count:
                        where = rel if label == path.name else f"{rel} [{label.split(':', 1)[1]}]"
                        hits.append((where, original, count))
        except (OSError, zipfile.BadZipFile) as exc:
            print(f"  ! could not read {rel}: {exc}")
    return hits


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--term", action="append", default=[], help="extra text to look for (repeatable)")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

    if not config.OUTPUT_DIR.exists():
        print("No output/ folder yet. Run the crawler first.")
        return 0

    terms = _unique(default_terms() + args.term)
    files = [p for p in config.OUTPUT_DIR.rglob("*") if p.is_file()]
    print(f"Scanning {len(files)} file(s) in output/ for {len(terms)} personal term(s):")
    for term in terms:
        print(f"  - {term}")

    hits = scan(config.OUTPUT_DIR, terms)
    if not hits:
        print("\nPASS: none of these terms appear in any output file.")
        return 0
    print(f"\nFOUND {len(hits)} match(es):")
    for where, term, count in hits:
        print(f"  {where}: '{term}' x{count}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
