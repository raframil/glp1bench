"""Exploratory robustness note (plan D9, AD-020; arithmetic only, no API calls): the committed
two-way cluster-robust intervals with t critical values.

It reads runs/exploratory/sensitivity-2026-10-01/report.json (plan D3) and recomputes every
two-way interval there as estimate +/- t(0.975, G_min - 1) x se_two_way, where G_min is the
smaller of the trajectory and question cluster counts of that interval (the plan names 19 for the
primary set, 15 for hits and 11 for misses). It reports, per interval, whether its exclusion of
zero changes against the committed normal critical value. The methods triage computed these
before the plan entry was written, so this is a disclosed robustness note, not a blind analysis.

Usage:
    PYTHONPATH=src .venv/bin/python scripts/explore_t_intervals.py \
        --out runs/exploratory/t-intervals-2026-10-13/report.json
"""
import argparse
import json
from pathlib import Path

from scipy.stats import t as student_t

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "runs/exploratory/sensitivity-2026-10-01/report.json"
PLAN_DF = {"primary": 19, "hit": 15, "miss": 11}


def t_critical(df: int) -> float:
    return float(student_t.ppf(0.975, df))


def excludes_zero(ci: list[float]) -> bool:
    return ci[0] > 0 or ci[1] < 0


def recompute(entry: dict) -> dict:
    """One committed two-way entry -> the normal and t intervals and whether zero's status moves."""
    df = min(entry["clusters"].values()) - 1
    crit = t_critical(df)
    est, se = entry["estimate"], entry["se_two_way"]
    t_ci = [est - crit * se, est + crit * se]
    normal_ci = entry["ci95_two_way"]
    return {"estimate": est, "se_two_way": se, "clusters": entry["clusters"], "df": df,
            "t_critical": crit, "ci95_normal": normal_ci, "ci95_t": t_ci,
            "excludes_zero_normal": excludes_zero(normal_ci),
            "excludes_zero_t": excludes_zero(t_ci),
            "changed": excludes_zero(normal_ci) != excludes_zero(t_ci)}


def entries(sensitivity: dict):
    """(judge, subset, contrast, entry) for every committed two-way interval."""
    for judge, res in sensitivity["judges"].items():
        for name, c in res["contrasts"].items():
            yield judge, "primary", name, c
        for rule, sub in res["hit_rules"].items():
            for subset in ("hit", "miss"):
                for name, c in sub[subset].items():
                    if isinstance(c, dict) and "se_two_way" in c:
                        yield judge, f"{rule}_{subset}", name, c


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    args = p.parse_args()
    sensitivity = json.loads((ROOT / SOURCE).read_text())
    rows = [{"judge": j, "subset": s, "contrast": c, **recompute(e)}
            for j, s, c, e in entries(sensitivity)]
    df_check = {r["subset"]: r["df"] for r in rows}
    plan_match = all(df == PLAN_DF[s.rsplit("_", 1)[-1]] for s, df in df_check.items())
    changed = [r for r in rows if r["changed"]]
    report = {
        "label": "EXPLORATORY robustness note (plan D9, AD-020), arithmetic on the committed "
                 "D3 standard errors; computed earlier by the methods triage, so not blind",
        "source": SOURCE,
        "method": "estimate +/- t(0.975, G_min - 1) x se_two_way, with G_min = min(trajectory "
                  "clusters, question clusters) of that interval",
        "df_by_subset": df_check, "df_match_plan": plan_match,
        "intervals": rows,
        "zero_status_changed": [{k: r[k] for k in ("judge", "subset", "contrast", "ci95_normal",
                                                   "ci95_t")} for r in changed],
        "conclusion": ("No interval's exclusion of zero changes with t critical values."
                       if not changed else
                       f"{len(changed)} interval(s) change their exclusion of zero."),
    }
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1) + "\n")
    f = lambda c: f"[{c[0]:+.3f}, {c[1]:+.3f}]"  # noqa: E731
    for r in rows:
        print(f"{r['judge']:16s} {r['subset']:12s} {r['contrast']:14s} df={r['df']:2d} "
              f"normal {f(r['ci95_normal'])} t {f(r['ci95_t'])}"
              + ("  CHANGED" if r["changed"] else ""))
    print("df match plan:", plan_match, df_check)
    print(report["conclusion"])


if __name__ == "__main__":
    main()
