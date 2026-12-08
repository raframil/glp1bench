"""Apply the author's fidelity review to the D13 pt-BR material (plan D13-T; AD-020). No API calls.

EXPLORATORY, post-freeze. Reads, in --dir:
  items_scoped.json        the English rater material after the D13-R scope rule (--items)
  ptbr/translations.jsonl  the raw translations
  ptbr/review.csv          the author's sheet: `decision` (ok | corrected) and `corrected` filled
                           on every row
With --rules there is no item-by-item review (owner decision, plan D13-T amendment): the rule-based
corrections of glp1rag.translation.auto_correct are applied to every text, the others are released
as translated, and the decisions are written to ptbr/auto_review.csv. Without --rules the script
refuses to write anything while a row is undecided, a "corrected" row has no text, or a source of
the material has no reviewed translation. Writes, in --dir/ptbr:
  corrections.jsonl          every corrected text, before and after (and the rules, with --rules)
  items_ptbr_reviewed.json   the released rater material the app loads, with a `meta` block
  reviewed.json              the hashes to commit before any rater sees the material
Usage:

    PYTHONPATH=src .venv/bin/python scripts/d13_apply_review.py \
        --dir runs/exploratory/d13-adjudication-2026-10-14
"""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

from glp1rag.translation import (
    apply,
    auto_correct,
    issues,
    prompt_sha256,
    read_done,
    review_notes,
    text_key,
    unique_texts,
)

ROOT = Path(__file__).resolve().parents[1]
DECISIONS = ("ok", "corrected")


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_review(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def check_review(rows: list[dict], done: dict[str, dict], sources: list[str]) -> list[str]:
    """Every problem that blocks the release; an empty list means the review is complete."""
    problems, seen = [], set()
    for r in rows:
        k, decision = r["source_key"], r["decision"].strip().lower()
        if k in seen:
            problems.append(f"{k[:12]}: duplicate row")
        seen.add(k)
        if k not in done:
            problems.append(f"{k[:12]}: no translation in translations.jsonl")
        if decision not in DECISIONS:
            problems.append(f"{k[:12]}: decision {r['decision']!r} is not ok or corrected")
        elif decision == "corrected" and not r["corrected"].strip():
            problems.append(f"{k[:12]}: corrected without a corrected text")
        elif decision == "ok" and r["corrected"].strip():
            problems.append(f"{k[:12]}: ok with a corrected text (mark it corrected)")
    problems += [f"{text_key(s)[:12]}: source not in review.csv"
                 for s in sources if text_key(s) not in seen]
    return problems


def rules_review(done: dict[str, dict], sources: list[str]) -> list[dict]:
    """One decision row per source text, made by the rules alone."""
    rows = []
    for src in sources:
        k = text_key(src)
        new, applied = auto_correct(src, done[k]["translation"])
        rows.append({"source_key": k, "decision": "corrected" if applied else "ok",
                     "corrected": new if applied else "",
                     "basis": "+".join(applied) or "as translated",
                     "issues_left": "; ".join(issues(src, new, "stop") + review_notes(src, new))})
    return rows


def reviewed_mapping(rows: list[dict], done: dict[str, dict]) -> tuple[dict, list[dict]]:
    mapping, corrections = {}, []
    for r in rows:
        k, raw = r["source_key"], done[r["source_key"]]["translation"]
        if r["decision"].strip().lower() == "corrected":
            mapping[k] = r["corrected"].strip()
            rules = {"rules": r["basis"]} if "basis" in r else {}
            corrections.append({"source_key": k, "source": done[k]["source"], "before": raw,
                                "after": mapping[k], **rules})
        else:
            mapping[k] = raw
    return mapping, corrections


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--dir", required=True)
    p.add_argument("--items", default="items_scoped.json", help="English material, in --dir")
    p.add_argument("--rules", action="store_true",
                   help="apply the rule-based corrections instead of the author's review.csv")
    args = p.parse_args()
    base = ROOT / args.dir
    src, ptbr = base / args.items, base / "ptbr"
    data = json.loads(src.read_text())
    done = read_done(ptbr / "translations.jsonl")
    if args.rules:
        rows = rules_review(done, unique_texts(data))
        review_file = ptbr / "auto_review.csv"
        with review_file.open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    else:
        review_file = ptbr / "review.csv"
        rows = read_review(review_file)
    problems = check_review(rows, done, unique_texts(data))
    if problems:
        print(f"review incomplete: {len(problems)} problem(s)", file=sys.stderr)
        print("\n".join(problems[:40]), file=sys.stderr)
        return 2
    mapping, corrections = reviewed_mapping(rows, done)
    with (ptbr / "corrections.jsonl").open("w") as f:
        for c in corrections:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    meta = {"label": "EXPLORATORY post-freeze blind independent adjudication (plan D13, D13-T); "
                     "pt-BR rater material as released to the rater",
            "released": True,
            "review_mode": ("rule-based corrections, no item-by-item author review (owner "
                            "decision)" if args.rules else "author fidelity review of every text"),
            "rules_left_issues": sum(bool(r.get("issues_left")) for r in rows),
            "source_items_sha256": sha256_file(src),
            "translations_sha256": sha256_file(ptbr / "translations.jsonl"),
            "review_file": review_file.name, "review_sha256": sha256_file(review_file),
            "prompt_sha256": prompt_sha256(), "texts": len(rows), "corrected": len(corrections)}
    out = ptbr / "items_ptbr_reviewed.json"
    out.write_text(json.dumps({"meta": meta, **apply(data, mapping)}, ensure_ascii=False,
                              indent=1) + "\n")
    summary = {**meta, "corrections_sha256": sha256_file(ptbr / "corrections.jsonl"),
               "items_ptbr_reviewed_sha256": sha256_file(out)}
    (ptbr / "reviewed.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
