#!/usr/bin/env python3
"""Fetch the externally hosted datasets the revision round's E5 needs.

The files themselves are not tracked (see .gitignore); this script plus
data/external/MANIFEST.tsv is the tracked record of what they are. Running it
again is a no-op for files that are already present with the recorded digest.

  uv run python scripts/fetch_external_data.py            # fetch what is missing
  uv run python scripts/fetch_external_data.py --verify   # only check digests
  uv run python scripts/fetch_external_data.py --force    # re-download everything

Two datasets, chosen in the 2026-11-07 survey (REVISE.md, repository notes 6):

  Meltome Atlas Tm        hazemessam/meltome, AFL-3.0
  Tsuboyama mega-scale dG RosettaCommons/MegaScale, config dataset3, CC-BY-4.0

MegaScale's dataset1 is deliberately NOT fetched: it carries no amino-acid
sequence column (only name and dna_seq) and is unfiltered for quality
(categories G0-G11). dataset3_single is also avoided because it repeats each
mutation once per split-membership label, so its 1.84M rows are not 1.84M
distinct mutations.

The Rocklin Lab asks users to register their use of the MegaScale data.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
import sys
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXTERNAL = os.path.join(REPO, "data", "external")
MANIFEST = os.path.join(EXTERNAL, "MANIFEST.tsv")
CHUNK = 1 << 20


def read_manifest() -> list[dict[str, str]]:
    if not os.path.exists(MANIFEST):
        sys.exit(f"missing manifest: {MANIFEST}")
    with open(MANIFEST, encoding="utf-8") as fh:
        return list(csv.DictReader(fh, delimiter="\t"))


def digest(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def download(url: str, dest: str) -> None:
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".part"
    with urllib.request.urlopen(url) as resp, open(tmp, "wb") as out:
        while block := resp.read(CHUNK):
            out.write(block)
    os.replace(tmp, dest)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--verify", action="store_true",
                    help="check digests of present files; download nothing")
    ap.add_argument("--force", action="store_true",
                    help="re-download even if the file is present and matches")
    ap.add_argument("--dataset", action="append", default=None,
                    help="limit to this dataset column value; repeatable")
    args = ap.parse_args()

    rows = read_manifest()
    if args.dataset:
        rows = [r for r in rows if r["dataset"] in args.dataset]
        if not rows:
            sys.exit(f"no manifest rows for dataset(s): {args.dataset}")

    failures: list[str] = []
    for row in rows:
        rel, url, want = row["file"], row["source_url"], row["sha256"]
        dest = os.path.join(EXTERNAL, rel)
        present = os.path.exists(dest)

        if present and not args.force:
            got = digest(dest)
            if got == want:
                print(f"ok       {rel}")
                continue
            print(f"MISMATCH {rel}\n           recorded {want}\n           on disk  {got}")
            if args.verify:
                failures.append(rel)
                continue
            print(f"           re-downloading {rel}")
        elif args.verify:
            print(f"MISSING  {rel}")
            failures.append(rel)
            continue

        print(f"fetching {rel}  <- {url}")
        try:
            download(url, dest)
        except Exception as exc:  # network, 404, disk
            print(f"FAILED   {rel}: {exc}")
            failures.append(rel)
            continue

        got = digest(dest)
        if got == want:
            print(f"ok       {rel}")
        else:
            # Upstream content changed, or the manifest digest is stale. Do not
            # silently accept it: a shifted label table changes every result.
            print(f"MISMATCH {rel} after download\n"
                  f"           recorded {want}\n           on disk  {got}\n"
                  f"           upstream may have changed; update the manifest "
                  f"deliberately, not automatically")
            failures.append(rel)

    if failures:
        print(f"\n{len(failures)} file(s) need attention: {', '.join(failures)}")
        return 1
    print(f"\nall {len(rows)} file(s) match data/external/MANIFEST.tsv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
