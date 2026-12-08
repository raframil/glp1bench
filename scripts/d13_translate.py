"""Translate the D13 rater pages from English into Brazilian Portuguese (plan D13-T; AD-020).

EXPLORATORY, post-freeze; paid (Mistral Large 3 through OpenRouter, about US$ 0.20 for D13).
Input: the rater-facing JSON of a blind page (for example items.json from the D13 sampler); every
string under a rater-facing key (src/glp1rag/translation.py, TRANSLATE_KEYS) is translated once
per unique text. Writes, in --out-dir:
  translations.jsonl  one line per unique text: source, raw translation, automatic issues,
                      model, endpoint, prompt hash, attempts (resumable; done texts are skipped)
  review.csv          the author's fidelity sheet: every text side by side, issues first;
                      fill `decision` (ok | corrected) and `corrected` before release
  <input>_ptbr.json   the input with every translated string replaced (raw translations; the
                      reviewed version is built after the review)
It prints the estimate first and sends nothing without --confirm-spend. Usage:

    PYTHONPATH=src .venv/bin/python scripts/d13_translate.py \
        --in runs/exploratory/<d13 dir>/items.json --out-dir runs/exploratory/<d13 dir>/ptbr \
        --dry-estimate
"""
import argparse
import csv
import json
import sys
from pathlib import Path

from glp1rag.openrouter import OpenRouterConfigError, load_revision, make_transport
from glp1rag.spend import SpendGuard, SpendRefused, SpendStop, ledger_total, preflight
from glp1rag.translation import (
    COMMAND,
    ENDPOINTS,
    MODEL,
    apply,
    estimate,
    prompt_sha256,
    read_done,
    review_notes,
    translate_all,
    unique_texts,
)

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "runs" / "spend_ledger.jsonl"


def write_review(rows: dict[str, dict], path: Path) -> None:
    flags = {k: r["issues"] + review_notes(r["source"], r["translation"])
             for k, r in rows.items()}
    ordered = sorted(rows.values(), key=lambda r: (not flags[r["source_key"]], r["source_key"]))
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["source_key", "issues", "source", "translation", "decision", "corrected"])
        for r in ordered:
            w.writerow([r["source_key"], "; ".join(flags[r["source_key"]]), r["source"],
                        r["translation"], "", ""])


def only(done: dict[str, dict], texts: list[str]) -> dict[str, dict]:
    """The translations of the input's texts; others (from a wider input) are left out."""
    wanted = set(texts)
    return {k: r for k, r in done.items() if r["source"] in wanted}


def write_ptbr(data, done: dict[str, dict], texts: list[str], path: Path) -> None:
    if all(t in {r["source"] for r in done.values()} for t in texts):
        mapping = {k: r["translation"] for k, r in done.items()}
        path.write_text(json.dumps(apply(data, mapping), ensure_ascii=False, indent=1) + "\n")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--in", dest="inp", required=True, help="rater-facing JSON (English)")
    p.add_argument("--out-dir", required=True)
    p.add_argument("--endpoint", choices=ENDPOINTS, default=ENDPOINTS[0],
                   help="pinned endpoint; the second is the pre-specified fallback")
    p.add_argument("--budget-usd", type=float, default=1.0,
                   help="spend stop above the ledger total at the start (plan: US$ 1.00)")
    p.add_argument("--revision-config", default="config/revision.toml")
    p.add_argument("--dry-estimate", action="store_true")
    p.add_argument("--review-only", action="store_true",
                   help="rewrite review.csv and <input>_ptbr.json for the texts of --in from "
                        "translations.jsonl; no request is sent")
    p.add_argument("--confirm-spend", action="store_true")
    args = p.parse_args()
    src = ROOT / args.inp
    out_dir = ROOT / args.out_dir
    data = json.loads(src.read_text())
    texts = unique_texts(data)
    done = read_done(out_dir / "translations.jsonl")
    todo = [t for t in texts if t not in {r["source"] for r in done.values()}]
    plan = {"model": MODEL, "endpoint": args.endpoint, "prompt_sha256": prompt_sha256(),
            "unique_texts": len(texts), "already_translated": len(texts) - len(todo),
            "estimate_todo": estimate(todo)}
    if args.dry_estimate:
        print(json.dumps(plan, indent=2))
        return 0
    if args.review_only:
        write_review(only(done, texts), out_dir / "review.csv")
        write_ptbr(data, done, texts, out_dir / f"{src.stem}_ptbr.json")
        return 0
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    rev = load_revision(ROOT / args.revision_config)
    start_total = ledger_total(LEDGER)
    try:
        preflight(command=COMMAND, calls=len(todo),
                  estimated_usd=plan["estimate_todo"]["upper_usd"],
                  cap_usd=min(rev.study_cap_usd, start_total + args.budget_usd), ledger=LEDGER,
                  confirm_spend=args.confirm_spend, details=plan)
        transport = make_transport(rev)
    except (SpendRefused, OpenRouterConfigError) as e:
        print(str(e), file=sys.stderr)
        return 2
    guard = SpendGuard(ledger=LEDGER, cap_usd=rev.study_cap_usd, command=COMMAND,
                       run_id=out_dir.name, max_spend_usd=start_total + args.budget_usd)
    try:
        counts = translate_all(todo, transport, out_dir / "translations.jsonl", LEDGER,
                               guard.check, args.endpoint, run_id=out_dir.name)
    except SpendStop as e:
        counts = {"spend_stopped": str(e)}
    done = read_done(out_dir / "translations.jsonl")
    write_review(only(done, texts), out_dir / "review.csv")
    write_ptbr(data, done, texts, out_dir / f"{src.stem}_ptbr.json")
    print(json.dumps({"counts": counts, "spend": guard.status()}, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
