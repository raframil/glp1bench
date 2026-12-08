"""Export the D13 ratings from the rater app's Supabase project (plan D13-R). No LLM calls.

EXPLORATORY, post-freeze. Reads the append-only `ratings` table and the `rater_profiles` table
through the Supabase REST API with the project's secret key (.env: SUPABASE_URL and
SUPABASE_SECRET_KEY; the key bypasses row-level security and never leaves this machine).
Rater accounts are replaced by pseudonyms (R1, R2, ... in order of first rating); no e-mail or
account id is written. Writes, in --out:
  ratings.jsonl   every rating row, in insertion order (later rows supersede earlier ones)
  latest.jsonl    the last rating per rater and unit: the rows the analysis uses
  raters.json     each rater's recorded background
  export.json     counts, the items hash the rows were made on, and the SHA-256 of each file
Usage:

    PYTHONPATH=src .venv/bin/python scripts/d13_export_ratings.py \
        --out runs/exploratory/d13-adjudication-2026-10-14/ratings
"""
import argparse
import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAGE = 1000


def headers(key: str) -> dict:
    """A new secret key (sb_secret_...) goes in `apikey` only; a legacy JWT also as Bearer."""
    h = {"apikey": key, "Accept": "application/json"}
    if not key.startswith("sb_"):
        h["Authorization"] = f"Bearer {key}"
    return h


def fetch_all(url: str, key: str, table: str, order: str) -> list[dict]:
    import requests

    rows, offset = [], 0
    while True:
        r = requests.get(f"{url.rstrip('/')}/rest/v1/{table}",
                         params={"select": "*", "order": order, "limit": PAGE, "offset": offset},
                         headers=headers(key), timeout=30)
        r.raise_for_status()
        page = r.json()
        rows += page
        if len(page) < PAGE:
            return rows
        offset += PAGE


def pseudonyms(ratings: list[dict]) -> dict[str, str]:
    order = list(dict.fromkeys(r["user_id"] for r in sorted(ratings, key=lambda r: r["id"])))
    return {u: f"R{n}" for n, u in enumerate(order, 1)}


def anonymise(ratings: list[dict], profiles: list[dict]) -> tuple[list[dict], dict]:
    names = pseudonyms(ratings)
    rows = [{"rater": names[r["user_id"]], **{k: v for k, v in r.items() if k != "user_id"}}
            for r in sorted(ratings, key=lambda r: r["id"])]
    raters = {names[p["user_id"]]: {k: v for k, v in p.items() if k != "user_id"}
              for p in profiles if p["user_id"] in names}
    return rows, raters


def latest(rows: list[dict]) -> list[dict]:
    last = {}
    for r in rows:
        last[(r["rater"], r["items_sha256"], r["unit_id"])] = r
    return sorted(last.values(), key=lambda r: (r["rater"], r["unit_id"]))


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SECRET_KEY")
    if not url or not key:
        print("set SUPABASE_URL and SUPABASE_SECRET_KEY in .env", file=sys.stderr)
        return 2
    rows, raters = anonymise(fetch_all(url, key, "ratings", "id.asc"),
                             fetch_all(url, key, "rater_profiles", "created_at.asc"))
    out = ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    final = latest(rows)
    write_jsonl(out / "ratings.jsonl", rows)
    write_jsonl(out / "latest.jsonl", final)
    (out / "raters.json").write_text(json.dumps(raters, ensure_ascii=False, indent=1) + "\n")
    summary = {"label": "EXPLORATORY post-freeze blind independent adjudication (plan D13); "
                        "human ratings, exported before any analysis",
               "rows": len(rows), "latest": len(final),
               "per_rater": dict(Counter(r["rater"] for r in final)),
               "items_sha256": dict(Counter(r["items_sha256"] for r in final)),
               "sha256": {f: hashlib.sha256((out / f).read_bytes()).hexdigest()
                          for f in ("ratings.jsonl", "latest.jsonl", "raters.json")}}
    (out / "export.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
