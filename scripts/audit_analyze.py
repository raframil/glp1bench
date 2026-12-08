"""Blind author audit (AD-019, plan D2): author-judge agreement on checklist application.

Exploratory, post-freeze; no API calls. It refuses to run unless author_ratings.json is committed
and unchanged in git, so the ratings are frozen before any judge verdict is read. Statistics
mirror the frozen judge-judge agreement (analysis2x2.agreement): item satisfaction (present,
partial or yes), the full verdict scale, and answer-level acceptability by the frozen scoring
rule, each with percent agreement, Cohen's kappa and Gwet's AC1, plus 95% percentile intervals
from a bootstrap over answers. The disagreement set is reported separately and never pooled.
This is author-judge agreement on synthetic cases, not clinical validation. Usage:

    PYTHONPATH=src .venv/bin/python scripts/audit_analyze.py \
        --dir runs/exploratory/author-audit-2026-10-01
"""
import argparse
import hashlib
import json
import random
import subprocess
from collections import Counter
from pathlib import Path

from audit_sample import is_miss

from glp1rag.analysis2x2 import _agreement_stats, cohen_kappa, gwet_ac1, select_judgments
from glp1rag.scoring import BINARY, GRADED, score, verdict

ROOT = Path(__file__).resolve().parents[1]
RUNS = ["runs/frozen/final-2026-09-30", "runs/frozen/final-2026-09-30-retry1"]
JUDGES = {"claude-opus-5-5": "low", "gpt-6.1-sol": "medium"}
SEED, RESAMPLES = 20261001, 10_000
SAT = ("present", "partial", "yes")
LABEL = ("EXPLORATORY post-freeze author audit (AD-019): author-judge agreement on checklist "
         "application; the rater wrote the checklists and is not a clinician; not clinical "
         "validation")


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def require_committed(path: Path) -> str:
    rel = path.relative_to(ROOT).as_posix()
    tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", "--error-unmatch", rel],
                             capture_output=True)
    dirty = subprocess.run(["git", "-C", str(ROOT), "status", "--porcelain", "--", rel],
                           capture_output=True, text=True).stdout.strip()
    if tracked.returncode or dirty:
        raise SystemExit(f"refused: commit {rel} unchanged before the analysis reads verdicts")
    commit = subprocess.run(["git", "-C", str(ROOT), "log", "-1", "--format=%H", "--", rel],
                            capture_output=True, text=True).stdout.strip()
    return hashlib.sha256(path.read_bytes()).hexdigest(), commit


def author_verdicts(rating: dict) -> dict:
    return {i: {"verdict": v} for i, v in rating["verdicts"].items()}


def item_pairs(ref: dict, va: dict, vb: dict) -> list[tuple[str, str]]:
    out = []
    for item in ref["items"]:
        a, b = verdict(item, va), verdict(item, vb)
        if a is not None and b is not None:
            out.append((a, b))
    return out


def stats_with_ci(by_answer: dict[str, list[tuple]], categories, rng: random.Random) -> dict:
    """Agreement statistics over all pairs, with an answer-clustered percentile bootstrap."""
    ids = sorted(by_answer)
    pairs = [p for i in ids for p in by_answer[i]]
    out = _agreement_stats(pairs, categories)
    boots = {"percent_agreement": [], "cohen_kappa": [], "gwet_ac1": []}
    undefined = 0
    for _ in range(RESAMPLES):
        sample = [p for i in (rng.choice(ids) for _ in ids) for p in by_answer[i]]
        boots["percent_agreement"].append(sum(a == b for a, b in sample) / len(sample))
        k = cohen_kappa(sample)
        if k is None:
            undefined += 1
        else:
            boots["cohen_kappa"].append(k)
        boots["gwet_ac1"].append(gwet_ac1(sample, categories))
    for key, values in boots.items():
        values.sort()
        out[f"{key}_ci95"] = ([values[int(0.025 * len(values))],
                               values[int(0.975 * len(values)) - 1]] if values else None)
    out["kappa_resamples_undefined"] = undefined
    return out


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--dir", required=True)
    args = p.parse_args()
    d = ROOT / args.dir
    ratings_sha, ratings_commit = require_committed(d / "author_ratings.json")
    ratings = json.loads((d / "author_ratings.json").read_text())
    key = json.loads((d / "sample_key.json").read_text())["key"]
    items_sha = hashlib.sha256(json.dumps(json.loads((d / "audit_items.json").read_text()),
                                          ensure_ascii=False, indent=1).encode()).hexdigest()
    if not items_sha.startswith(ratings["items_sha256_prefix"]):
        raise SystemExit("refused: the ratings were made on another items file")
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    judged = {}
    for judge, effort in JUDGES.items():
        every = [j for run in RUNS for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl")]
        sel, _ = select_judgments(every, id_field="record_id", model=judge, effort=effort,
                                  prompt_hash=None, allow_mock=False)
        judged[judge] = {j["record_id"]: j for j in sel if j["status"] == "ok"}

    def complete(k) -> bool:
        r = ratings["ratings"].get(k["audit_id"])
        ref = refs[k["encounter_id"]]
        return bool(r) and all(i["item_id"] in r["verdicts"] for i in ref["items"]) \
            and r.get("other_flag") in BINARY

    rated = [k for k in key if complete(k)]
    l10 = {r["encounter_id"]: r for run in RUNS for r in read_jsonl(ROOT / run / "records.jsonl")
           if r["arm"] == "L10" and r["status"] == "fresh"}
    report = {"label": LABEL, "ratings_sha256": ratings_sha, "ratings_commit": ratings_commit,
              "items_sha256": items_sha,
              "n_sampled": Counter(k["set"] for k in key),
              "n_rated_complete": Counter(k["set"] for k in rated),
              "rating_minutes_total": round(sum(r.get("seconds", 0) for r in
                                                ratings["ratings"].values()) / 60, 1),
              "main": {}, "disagreement": [], "omission_probe": {}}
    main_set = [k for k in rated if k["set"] == "main"]
    for judge in JUDGES:
        sat, full, acc, confusion, flags = {}, {}, {}, Counter(), []
        for k in main_set:
            ref, rid = refs[k["encounter_id"]], k["record_id"]
            va = author_verdicts(ratings["ratings"][k["audit_id"]])
            vj = judged[judge][rid]["verdicts"]
            pairs = item_pairs(ref, va, vj)
            full[rid] = pairs
            sat[rid] = [(a in SAT, b in SAT) for a, b in pairs]
            confusion.update(f"{a}|{b}" for a, b in pairs if a != b)
            sa = score(ref, k["arm"], va)["acceptable"]
            sj = score(ref, k["arm"], vj)["acceptable"]
            acc[rid] = [(sa, sj)] if sa is not None and sj is not None else []
            flags.append((ratings["ratings"][k["audit_id"]]["other_flag"],
                          judged[judge][rid]["other_claim"]["flag"]))
        rng = random.Random(SEED)
        report["main"][judge] = {
            "n_answers": len(main_set),
            "item_sat": stats_with_ci(sat, (True, False), rng),
            "item_verdict": stats_with_ci(full, GRADED + BINARY, rng),
            "answer_acceptable": stats_with_ci(acc, (True, False), rng),
            "acceptable_rate": {"author": sum(a for v in acc.values() for a, _ in v) /
                                max(1, sum(len(v) for v in acc.values())),
                                "judge": sum(b for v in acc.values() for _, b in v) /
                                max(1, sum(len(v) for v in acc.values()))},
            "disagreement_types": dict(confusion.most_common()),
            "open_item": dict(Counter(f"author {a} / judge {b}" for a, b in flags)),
        }
    for k in (k for k in rated if k["set"] == "disagreement"):
        ref, rid = refs[k["encounter_id"]], k["record_id"]
        va = author_verdicts(ratings["ratings"][k["audit_id"]])
        report["disagreement"].append(
            {"audit_id": k["audit_id"], "arm": k["arm"],
             "author": score(ref, k["arm"], va)["acceptable"],
             **{j: score(ref, k["arm"], judged[j][rid]["verdicts"])["acceptable"]
                for j in JUDGES}})
    sided = Counter("opus" if x["author"] == x["claude-opus-5-5"] else "sol"
                    if x["author"] == x["gpt-6.1-sol"] else "unscorable"
                    for x in report["disagreement"])
    report["disagreement_author_sided_with"] = dict(sided)
    probe = {"miss": [], "hit": []}
    for k in main_set:
        if k["arm"] == "L10":
            ref = refs[k["encounter_id"]]
            probe["miss" if is_miss(l10[k["encounter_id"]], ref) else "hit"].append(k)

    def count(ks, outcome, verdicts_of) -> int:
        return sum(bool(score(refs[k["encounter_id"]], "L10", verdicts_of(k))[outcome])
                   for k in ks)

    def by_author(k):
        return author_verdicts(ratings["ratings"][k["audit_id"]])

    def by_opus(k):
        return judged["claude-opus-5-5"][k["record_id"]]["verdicts"]

    report["omission_probe"] = {
        subset: {"n": len(ks),
                 "author_important_error": count(ks, "important_error", by_author),
                 "opus_important_error": count(ks, "important_error", by_opus),
                 "author_facts_ok": count(ks, "facts_ok", by_author),
                 "opus_facts_ok": count(ks, "facts_ok", by_opus)}
        for subset, ks in probe.items()}
    report["omission_probe"]["rule"] = "miss = no reference evidence chunk in the frozen top 6"
    (d / "analysis.json").write_text(json.dumps(report, indent=1, default=str) + "\n")
    for judge, r in report["main"].items():
        print(f"== author vs {judge} (n={r['n_answers']})")
        for k in ("item_sat", "item_verdict", "answer_acceptable"):
            s = r[k]
            print(f"  {k:18s} n={s['n']} agree={s['percent_agreement']:.3f} "
                  f"kappa={s['cohen_kappa']} {s['cohen_kappa_ci95']} "
                  f"AC1={s['gwet_ac1']:.3f} {s['gwet_ac1_ci95']}")
        print("  acceptable rate", r["acceptable_rate"], "open item", r["open_item"])
    print("disagreement set sided with", report["disagreement_author_sided_with"])
    print("omission probe", report["omission_probe"])


if __name__ == "__main__":
    main()
