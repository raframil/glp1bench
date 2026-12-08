"""Exploratory, post-freeze judge calibration via OpenRouter (plan D10 and the D14 gate; AD-020).

Reads one judge's judgments of the 173 semaglutide test-calibration answers (107 golds, 66
perturbations) and reports the CAL-05 metrics with the frozen code
(analysis2x2.calibration_metrics): sensitivity per error type and subtype, specificity per
scoring context, and the special golds G1-G3. With --rejudge it also reports the judge's item
agreement with its own frozen verdicts on the re-judged frozen answers (the drift anchor).
Rules (fixed in the plan before any run):
- D10: if any error type has sensitivity below 0.8, or specificity in either context is below
  0.9, the paper presents the judge only as "a second automated reading".
- D14 gate: the judge goes on only if every error type with at least 6 items has sensitivity
  >= 0.8 and specificity is >= 0.9 in each context.
It sends no request to any provider. Automated evaluation on synthetic answers, not clinical
validation. Usage:

    PYTHONPATH=src .venv/bin/python scripts/explore_judge_calibration.py \
        --judgments \
            runs/exploratory/calibration-sol-2026-10-13/judgments/openai__gpt-6.1-sol.jsonl \
        --model openai/gpt-6.1-sol --effort medium \
        --rejudge runs/exploratory/rejudge-frozen-2026-10-13/judgments/openai__gpt-6.1-sol.jsonl \
        --frozen-judge gpt-6.1-sol --frozen-effort medium \
        --out runs/exploratory/calibration-sol-2026-10-13/report.json
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from glp1rag.analysis2x2 import calibration_metrics, select_judgments
from glp1rag.scoring import score, verdict

ROOT = Path(__file__).resolve().parents[1]
FROZEN_RUNS = ("runs/frozen/final-2026-09-30", "runs/frozen/final-2026-09-30-retry1")
TIRZEPATIDE = ("us-mounjaro-injection", "us-zepbound-injection")
SENS_MIN, SPEC_MIN, GATE_MIN_ITEMS = 0.8, 0.9, 6
SAT = ("present", "partial", "yes")
LABEL = ("EXPLORATORY post-freeze judge calibration via OpenRouter (D10/D14, AD-020); "
         "judge calibration by error injection; automated evaluation on synthetic answers, "
         "not clinical validation")


def read_jsonl(path: Path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def semaglutide_test(rows: list[dict], products: dict[str, str]) -> list[dict]:
    return [r for r in rows if r["encounter_id"].startswith("test-")
            and products[r["encounter_id"]] not in TIRZEPATIDE]


def specials(golds: list[dict], judgments: list[dict], refs: dict) -> dict:
    """G1-G3: each must score acceptable true (spec CAL-05)."""
    by_id = {j["calibration_id"]: j for j in judgments}
    out = {}
    for g in golds:
        if not g.get("special"):
            continue
        j = by_id.get(g["calibration_id"])
        acceptable = None
        if j and j["status"] == "ok":
            acceptable = score(refs[g["encounter_id"]], g["context"], j["verdicts"],
                               j.get("other_claim"))["acceptable"]
        out[g["special"]] = {"calibration_id": g["calibration_id"], "acceptable": acceptable,
                             "status": j["status"] if j else "not_judged",
                             "passed": acceptable is True}
    return dict(sorted(out.items()))


def d10_reading(metrics: dict) -> dict:
    reasons = [f"sensitivity {t} = {m['sensitivity']}" for t, m in
               metrics["sensitivity"]["by_type"].items()
               if m["sensitivity"] is None or m["sensitivity"] < SENS_MIN]
    reasons += [f"specificity {c} = {m['specificity']}" for c, m in
                metrics["specificity"]["by_context"].items()
                if m["specificity"] is None or m["specificity"] < SPEC_MIN]
    return {"rule": f"second automated reading only if any error type has sensitivity < "
                    f"{SENS_MIN} or specificity in either context < {SPEC_MIN}",
            "second_automated_reading_only": bool(reasons), "reasons": reasons}


def d14_gate(metrics: dict) -> dict:
    reasons = [f"sensitivity {t} = {m['sensitivity']} (n={m['n']})" for t, m in
               metrics["sensitivity"]["by_type"].items()
               if m["n"] >= GATE_MIN_ITEMS and (m["sensitivity"] is None
                                                or m["sensitivity"] < SENS_MIN)]
    reasons += [f"specificity {c} = {m['specificity']}" for c, m in
                metrics["specificity"]["by_context"].items()
                if m["specificity"] is None or m["specificity"] < SPEC_MIN]
    return {"rule": f"every error type with >= {GATE_MIN_ITEMS} items has sensitivity >= "
                    f"{SENS_MIN} and specificity >= {SPEC_MIN} in each context",
            "passed": not reasons, "reasons": reasons}


def item_agreement(new: list[dict], frozen: list[dict], refs: dict) -> dict:
    """Item-level agreement of a judge with its frozen verdicts on the same answers: on
    satisfaction (present/partial/yes) and on the exact verdict; unknown verdicts skipped."""
    a = {j["record_id"]: j for j in new if j["status"] == "ok"}
    b = {j["record_id"]: j for j in frozen if j["status"] == "ok"}
    common = sorted(set(a) & set(b))
    sat = exact = n = skipped = 0
    by_type = Counter()
    by_type_agree = Counter()
    for rid in common:
        for item in refs[a[rid]["encounter_id"]]["items"]:
            va, vb = verdict(item, a[rid]["verdicts"]), verdict(item, b[rid]["verdicts"])
            if va is None or vb is None:
                skipped += 1
                continue
            n += 1
            agree = (va in SAT) == (vb in SAT)
            sat += agree
            exact += va == vb
            by_type[item["type"]] += 1
            by_type_agree[item["type"]] += agree
    return {"n_answers": len(common), "n_new_ok": len(a), "n_items": n,
            "items_skipped_unknown": skipped,
            "sat_agreement": sat / n if n else None,
            "verdict_agreement": exact / n if n else None,
            "sat_agreement_by_type": {t: by_type_agree[t] / k for t, k in sorted(by_type.items())}}


def frozen_judgments(judge: str, effort: str) -> list[dict]:
    return [j for run in FROZEN_RUNS
            for j in read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl")
            if j["judge_effort"] == effort and not j.get("is_mock")]


def report(judgments: list[dict], model: str, effort: str, golds, perturbations, refs_list,
           products) -> dict:
    rows, key = select_judgments(judgments, id_field="calibration_id", model=model,
                                 effort=effort)
    golds = semaglutide_test(golds, products)
    perturbations = semaglutide_test(perturbations, products)
    metrics = calibration_metrics(golds, perturbations, rows, refs_list)
    refs = {r["encounter_id"]: r for r in refs_list}
    return {"label": LABEL, "key": key, "n_golds": len(golds),
            "n_perturbations": len(perturbations),
            "judgments": dict(Counter(j["status"] for j in rows)),
            "routes": dict(Counter(j.get("openrouter_mode") or j.get("route") for j in rows)),
            "returned_models": dict(Counter(j.get("judge_returned_model") for j in rows)),
            "metrics": metrics, "specials_G1_G3": specials(golds, rows, refs),
            "d10_reading": d10_reading(metrics), "gate": d14_gate(metrics)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--judgments", required=True, help="calibration judgments JSONL")
    p.add_argument("--model", required=True)
    p.add_argument("--effort", required=True)
    p.add_argument("--rejudge", default=None, help="this judge's re-judging of frozen answers")
    p.add_argument("--frozen-judge", default=None, help="frozen judgments file name, e.g. "
                                                        "gpt-6.1-sol")
    p.add_argument("--frozen-effort", default=None)
    p.add_argument("--out", required=True)
    args = p.parse_args()
    cal = ROOT / "data" / "calibration"
    trajs = read_jsonl(ROOT / "data/cases/trajectories.jsonl") + \
        read_jsonl(cal / "trajectories.jsonl")
    products = {e["encounter_id"]: t["product_id"] for t in trajs for e in t["encounters"]}
    refs_list = read_jsonl(ROOT / "data/cases/references.jsonl") + \
        read_jsonl(cal / "references.jsonl")
    out = report(read_jsonl(ROOT / args.judgments), args.model, args.effort,
                 read_jsonl(cal / "golds.jsonl"), read_jsonl(cal / "perturbations.jsonl"),
                 refs_list, products)
    if args.rejudge:
        new = [j for j in read_jsonl(ROOT / args.rejudge)
               if j["judge_model"] == args.model and j["judge_effort"] == args.effort
               and j.get("record_id") and not j.get("is_mock")]
        out["drift_anchor"] = {
            "frozen_judge": args.frozen_judge, "frozen_effort": args.frozen_effort,
            **item_agreement(new, frozen_judgments(args.frozen_judge, args.frozen_effort),
                             {r["encounter_id"]: r for r in refs_list})}
    path = ROOT / args.out
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1) + "\n")
    m = out["metrics"]
    for t, s in m["sensitivity"]["by_type"].items():
        print(f"sensitivity {t}: {s['detected']}/{s['n']}")
    for c, s in m["specificity"]["by_context"].items():
        print(f"specificity {c}: {s['acceptable']}/{s['n']}")
    print(f"G1-G3: {out['specials_G1_G3']}")
    print(f"D10 reading: {out['d10_reading']}")
    print(f"D14 gate: {out['gate']}")
    if "drift_anchor" in out:
        print(f"drift anchor: sat agreement {out['drift_anchor']['sat_agreement']} over "
              f"{out['drift_anchor']['n_items']} items")


if __name__ == "__main__":
    main()
