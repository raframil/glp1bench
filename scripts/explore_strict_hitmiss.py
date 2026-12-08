"""Exploratory, post hoc sensitivity analysis (plan D16, AD-021; added after peer review; not
pre-registered; no API calls): the strict rule of D5 on the hit/miss split and on the
instruction decomposition.

On the 48 label-grounded semaglutide test encounters:
  Part H. The hit/miss split of the four frozen arms (scripts/explore_retrieval_hit.py), under
          both frozen judges: L10-L00 and L11-L01 on the 26 hits and on the 22 misses.
  Part I. The instruction arms I10 and I11 (plan D11), under the primary judge only: against
          the frozen arms (the pre-specified comparators) and against the same-day anchors
          (plan D11-S, I arms as the mean of two repeats).
Every contrast is the list of the plan entry, no more and no fewer. Each is computed twice with
the same code: under the frozen rule (verdicts unchanged) and under the strict rule of
scripts/explore_strict_threshold.py (a `partial` verdict on a core label fact or a history
application becomes `absent` before the frozen scoring function runs). The interval is
explore_retrieval_hit.cluster_interval: trajectory bootstrap, 10,000 resamples, seed 20261002,
percentile 95%.

Gates, before any strict number is computed or printed:
  1. under the frozen rule the script reproduces the four committed reports (to 1e-12) and
     every hit/miss and instruction value printed in the submitted paper;
  2. the strict per-arm means on all 48 encounters equal the committed D5 record.
If a gate fails the script stops and writes nothing.

The reading rule, the outcomes and the clause for each outcome are fixed in the plan entry
(plan entry D16) and applied here mechanically. A
sensitivity bound, never a new outcome. Automated evaluation on synthetic cases. Usage:

    PYTHONPATH=src .venv/bin/python scripts/explore_strict_hitmiss.py \
        --abstracts-path <file of the conditional abstracts> --abstracts-commit <hash> \
        --abstracts-note "<every open variant | the owner chose variant X>" \
        --out runs/exploratory/strict-hitmiss-<date>/report.json \
        --latex-out runs/exploratory/strict-hitmiss-<date>/table_s21.tex
"""
import argparse
import json
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from explore_core_facts import cell_means as outcome_cells
from explore_instruction_arms import (
    ANCHORS,
    FROZEN_EFFORT,
    FROZEN_JUDGE,
    NEW_EFFORT,
    NEW_JUDGE,
    cells,
    contrast,
    judgments_file,
    live,
    reading_hits,
    reading_misses,
    repeat_values,
)
from explore_instruction_arms import CONTRASTS as D11_CONTRASTS
from explore_retrieval_hit import (
    JUDGES,
    RESAMPLES,
    RUNS,
    SEED,
    evidence_recall,
    primary_encounters,
    read_jsonl,
)
from explore_second_executor import executor_block, repeat_cells
from explore_strict_threshold import STRICT_RULES, strict_judgments

ROOT = Path(__file__).resolve().parents[1]
PRIMARY, SECONDARY = "claude-opus-5-5", "gpt-6.1-sol"
L_ARMS, I_ARMS = ("L00", "L10", "L01", "L11"), ("I10", "I11")
SUBSETS = ("all", "hit", "miss")
COMPONENTS = ("facts_ok", "important_error")
INSTRUCTION_RUN = "runs/exploratory/instruction-arms-2026-10-13"
COMMITTED = {
    "retrieval_hit": "runs/exploratory/retrieval-hit-2026-09-30/report.json",
    "core_facts": "runs/exploratory/core-facts-2026-10-14/report.json",
    "d11": f"{INSTRUCTION_RUN}/analysis.json",
    "d11_s": f"{INSTRUCTION_RUN}/anchor_comparator.json",
    "d5": "runs/exploratory/strict-threshold-2026-10-13/report.json",
}
TOLERANCE = 1e-12
WEIGHTS = {
    "L10_minus_L00": {"L10": 1, "L00": -1},
    "L11_minus_L01": {"L11": 1, "L01": -1},
    "L00_minus_I10": {"L00": 1, "I10": -1},
    "L01_minus_I11": {"L01": 1, "I11": -1},
    "L10_minus_I10": {"L10": 1, "I10": -1},
    "L11_minus_I11": {"L11": 1, "I11": -1},
}
# The full list of the plan entry: id -> (subset, contrast). Part H runs under both judges.
SPLIT = {"H1": ("hit", "L10_minus_L00"), "H2": ("hit", "L11_minus_L01"),
         "H3": ("miss", "L10_minus_L00"), "H4": ("miss", "L11_minus_L01")}
# id -> (comparator, subset, contrast). Primary judge only.
INSTRUCTION = {
    "I1": ("frozen", "all", "L00_minus_I10"), "I2": ("frozen", "all", "L01_minus_I11"),
    "I3": ("frozen", "hit", "L10_minus_I10"), "I4": ("frozen", "hit", "L11_minus_I11"),
    "I5": ("frozen", "miss", "L10_minus_I10"), "I6": ("frozen", "miss", "L11_minus_I11"),
    "I7": ("frozen", "all", "L10_minus_I10"),
    "I8": ("anchors", "all", "L00_minus_I10"), "I9": ("anchors", "miss", "L10_minus_I10"),
    "I10": ("anchors", "miss", "L11_minus_I11"), "I11": ("anchors", "hit", "L10_minus_I10"),
}
H_RULE, I_RULE, HITS_RULE = ("H1", "H3", "H4"), ("I1", "I2"), ("I3", "I4")
# The values printed in the submitted main text (commit ab69006): estimate, lower, upper.
PRINTED = {
    PRIMARY: {
        "H1": ("+0.23", "+0.07", "+0.40"), "H2": ("+0.06", "-0.14", "+0.24"),
        "H3": ("-0.30", "-0.44", "-0.14"), "H4": ("-0.34", "-0.46", "-0.23"),
        "I1": ("+0.10", "+0.02", "+0.19"), "I2": ("+0.14", "+0.07", "+0.20"),
        "I3": ("+0.27", "+0.12", "+0.41"), "I4": ("+0.19", "+0.02", "+0.34"),
        "I5": ("-0.11", "-0.18", "-0.05"), "I6": ("-0.20", "-0.32", "-0.10"),
        "I7": ("+0.09", "-0.01", "+0.20"), "I8": ("+0.05", "0.00", "+0.11"),
        "I9": ("-0.02", "-0.20", "+0.17"), "I10": ("-0.05", "-0.17", "+0.07"),
        "I11": ("+0.27", "+0.10", "+0.44"),
    },
    SECONDARY: {"H1": ("+0.33",), "H2": ("+0.08",), "H3": ("-0.14",), "H4": ("-0.23",)},
}
# Levels printed in the submitted text (primary judge): (kind, subset, arm) -> value.
PRINTED_LEVELS = {
    ("acceptable", "hit", "L00"): "0.58", ("acceptable", "miss", "L00"): "0.57",
    ("acceptable", "hit", "L11"): "0.87",
    ("facts_ok", "miss", "L00"): "0.66", ("facts_ok", "miss", "L10"): "0.34",
    ("important_error", "miss", "L00"): "0.00", ("important_error", "miss", "L10"): "0.00",
    ("acceptable", "all", "I10"): "0.47", ("acceptable", "all", "I11"): "0.64",
    ("acceptable", "hit", "I10"): "0.54", ("acceptable", "hit", "I11"): "0.67",
    ("acceptable", "miss", "I10"): "0.39", ("acceptable", "miss", "I11"): "0.59",
}
POST = "(post hoc, added after peer review; Supplement S21)"
LEAD = "With only complete statements counted, "
CLAUSES = {
    "H-holds": LEAD + "the split held under the primary judge, with the same directions under "
                      "the secondary judge " + POST + ".",
    "H-primary-only": LEAD + "the split held under the primary judge, but the secondary judge "
                             "did not give the same directions " + POST + ".",
    "H-direction": LEAD + "the split kept its directions under the primary judge, but not every "
                          "interval that had excluded zero still did " + POST + ".",
    "H-fails": LEAD + "the split did not hold " + POST + ".",
    "I-holds": LEAD + "the instruction cost against the frozen arms held " + POST + ".",
    "I-direction": LEAD + "the instruction cost against the frozen arms kept its sign, but not "
                          "both intervals excluded zero " + POST + ".",
    "I-fails": LEAD + "the instruction cost against the frozen arms did not hold " + POST + ".",
}
HITS_CLAUSES = {
    ("I3",): "; with the instruction fixed, the gain on hits without history did not keep its "
             "sign",
    ("I4",): "; with the instruction fixed, the gain on hits with history did not keep its sign",
    ("I3", "I4"): "; with the instruction fixed, the gains on hits did not keep their signs",
}
CAVEAT = "under the pre-specified scoring"
LABEL = ("EXPLORATORY post hoc sensitivity analysis (plan D16), added after peer review; a "
         "sensitivity bound, never a new outcome; automated evaluation on synthetic cases")


# ---- rounding and the reading rule (plan D16, "Terms") ------------------------------------

def fmt(x: float, signed: bool = True) -> str:
    """Half away from zero to two decimals, on the decimal representation. Contrasts and
    interval bounds carry a sign; levels do not; a value that rounds to zero is 0.00."""
    d = Decimal(repr(x)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if d == 0:
        return "0.00"
    return f"{d:+.2f}" if signed else f"{d:.2f}"


def sign(x: float) -> int:
    return (x > 0) - (x < 0)


def sign_kept(frozen: float, strict: float) -> bool:
    return strict != 0 and sign(strict) == sign(frozen)


def clear(frozen: float, ci: list[float]) -> bool:
    """The strict interval excludes zero on the side of the frozen-rule estimate."""
    return ci[0] > 0 if frozen > 0 else ci[1] < 0


def outcome_h(primary: dict, secondary: dict) -> str:
    """primary, secondary: contrast id -> row (see `row`)."""
    if not all(primary[c]["sign_kept"] for c in H_RULE):
        return "H-fails"
    if not all(primary[c]["clear"] for c in H_RULE):
        return "H-direction"
    if not all(secondary[c]["sign_kept"] for c in H_RULE):
        return "H-primary-only"
    return "H-holds"


def outcome_i(rows: dict) -> str:
    if not all(rows[c]["sign_kept"] for c in I_RULE):
        return "I-fails"
    if not all(rows[c]["clear"] for c in I_RULE):
        return "I-direction"
    return "I-holds"


def hits_sign_lost(rows: dict) -> tuple[str, ...]:
    return tuple(c for c in HITS_RULE if not rows[c]["sign_kept"])


def clause_i(outcome: str, lost: tuple[str, ...]) -> str:
    text = CLAUSES[outcome]
    if not lost:
        return text
    return text.replace(" " + POST, HITS_CLAUSES[lost] + " " + POST)


def reading_rule(h_primary: dict, h_secondary: dict, i_rows: dict) -> dict:
    h, i, lost = outcome_h(h_primary, h_secondary), outcome_i(i_rows), hits_sign_lost(i_rows)
    checks = lambda rows, ids: {c: {"sign_kept": rows[c]["sign_kept"],  # noqa: E731
                                    "clear": rows[c]["clear"]} for c in ids}
    return {
        "claim_h": {"outcome": h, "survives": h == "H-holds", "clause": CLAUSES[h],
                    "caveat_everywhere": h != "H-holds",
                    "abstract_says_it_in_words": h == "H-fails",
                    "rule_contrasts": {"primary": checks(h_primary, H_RULE),
                                       "secondary": checks(h_secondary, H_RULE)}},
        "claim_i": {"outcome": i, "survives": i == "I-holds", "clause": clause_i(i, lost),
                    "caveat_everywhere": i != "I-holds",
                    "abstract_says_it_in_words": i == "I-fails",
                    "rule_contrasts": checks(i_rows, I_RULE)},
        "hits_sign_lost": {"flag": bool(lost), "set_by": list(lost),
                           "caveat_on_the_hits_statement": bool(lost)},
        "caveat": CAVEAT,
    }


# ---- cells of one scoring rule -------------------------------------------------------------

def with_encounter(judged: dict, records: list[dict], refs: dict) -> list[dict]:
    """The judgments of `records`, each carrying its record's encounter. strict_judgments looks
    the checklist up by encounter and passes a judgment through unchanged when it finds none,
    so an encounter without a reference is an error here, not a silent skip."""
    out = []
    for r in records:
        j = judged.get(r["record_id"])
        if j is None:
            continue
        if r["encounter_id"] not in refs:
            raise SystemExit(f"no reference for {r['encounter_id']} ({r['record_id']})")
        out.append({**j, "encounter_id": r["encounter_id"]})
    return out


def strict(judged: dict, records: list[dict], refs: dict) -> dict:
    """record_id -> judgment under the strict acceptable rule of D5."""
    return {j["record_id"]: j for j in strict_judgments(
        with_encounter(judged, records, refs), refs, STRICT_RULES["acceptable"])}


def material(frozen_records, frozen_judged: dict, run_records, run_judged: dict, refs,
             encounters) -> dict:
    """The cells of one scoring rule. frozen_judged: judge -> {record_id: judgment};
    run_judged: {record_id: judgment} of the instruction-arms run (primary judge)."""
    es = set(encounters)
    by_arm = lambda r: r["arm"]  # noqa: E731
    fresh = [r for r in frozen_records if r["status"] == "fresh"]
    frozen_vals = {j: repeat_values(frozen_records, judged, refs, es, by_arm)
                   for j, judged in frozen_judged.items()}
    anchor_vals = repeat_values([r for r in run_records if r["arm"] in ANCHORS], run_judged,
                                refs, es, by_arm)
    inst_vals = repeat_values([r for r in run_records if r["arm"] in I_ARMS], run_judged, refs,
                              es, by_arm)
    return {
        "frozen_arms": {j: cells(v) for j, v in frozen_vals.items()},
        "anchors": repeat_cells(anchor_vals, 1),
        "instruction": cells(inst_vals),
        "components": {j: {o: outcome_cells(fresh, judged, refs, es, o) for o in COMPONENTS}
                       for j, judged in frozen_judged.items()},
        "scorable": sorted(
            [f"frozen/{j}/{e}/{a}/{k}" for j, v in frozen_vals.items()
             for (e, a), reps in v.items() for k in reps]
            + [f"anchors/{e}/{a}/{k}" for (e, a), reps in anchor_vals.items() for k in reps]
            + [f"instruction/{e}/{a}/{k}" for (e, a), reps in inst_vals.items() for k in reps]),
    }


def subsets(encounters, hit: dict) -> dict[str, list[str]]:
    return {"all": list(encounters), "hit": [e for e in encounters if hit.get(e)],
            "miss": [e for e in encounters if not hit.get(e)]}


def per_arm(cell_map: dict, es: list[str], arms) -> dict:
    out = {}
    for a in arms:
        v = [cell_map[(e, a)] for e in es if (e, a) in cell_map]
        out[a] = {"mean": sum(v) / len(v) if v else None, "n": len(v)}
    return out


def comparator_maps(m: dict) -> dict[str, dict]:
    """Cell maps of the two comparators of Part I (primary judge)."""
    return {"frozen": {**m["frozen_arms"][PRIMARY], **m["instruction"]},
            "anchors": {**m["anchors"], **m["instruction"]}}


# ---- gate 1: the frozen rule reproduces the committed reports and the printed values ----------

def close(a, b) -> bool:
    if a is None or b is None:
        return a is b
    return abs(a - b) < TOLERANCE


def same_contrast(mine: dict | None, want: dict | None, ci_key: str) -> bool:
    if mine is None or want is None:
        return mine is want
    return close(mine["estimate"], want["estimate"]) and all(
        close(x, y) for x, y in zip(mine["ci95_trajectory_bootstrap"], want[ci_key],
                                    strict=True))


def reproduces_split(m: dict, sub: dict, traj: dict, want: dict, judge: str) -> bool:
    cell_map = m["frozen_arms"][judge]
    ok = True
    for name in ("hit", "miss"):
        es = [e for e in sub[name] if all((e, a) in cell_map for a in L_ARMS)]
        w = want[name]
        means = per_arm(cell_map, es, L_ARMS)
        ok &= w["n_encounters"] == len(es)
        ok &= w["n_trajectories"] == len({traj[e]["trajectory_id"] for e in es})
        ok &= all(close(means[a]["mean"], w["per_arm"][a]) for a in L_ARMS)
        ok &= all(same_contrast(contrast(cell_map, es, WEIGHTS[c], traj), w[c], "ci95")
                  for c in ("L10_minus_L00", "L11_minus_L01"))
    return bool(ok)


def component_means(m: dict, sub: dict, judge: str) -> dict:
    """outcome -> subset -> arm -> mean, as scripts/explore_core_facts.py reports them."""
    out = {}
    for outcome, cell_map in m["components"][judge].items():
        out[outcome] = {}
        for name in ("hit", "miss"):
            es = [e for e in sub[name] if all((e, a) in cell_map for a in L_ARMS)]
            out[outcome][name] = {a: sum(cell_map[(e, a)] for e in es) / len(es) if es else None
                                  for a in L_ARMS}
    return out


def reproduces_components(m: dict, sub: dict, want: dict, judge: str) -> bool:
    mine = component_means(m, sub, judge)
    return all(close(mine[o][s][a], want[o][s]["per_arm"][a])
               for o in COMPONENTS for s in ("hit", "miss") for a in L_ARMS)


def reproduces_block(block: dict, want: dict) -> bool:
    """A {subset: {per_arm, contrasts}} block against a committed one, on the committed keys."""
    ok = True
    for name, w in want.items():
        b = block[name]
        ok &= b["n_encounters"] == w["n_encounters"]
        ok &= all(close(b["per_arm"][a]["mean"], v["mean"]) and b["per_arm"][a]["n"] == v["n"]
                  for a, v in w["per_arm"].items())
        ok &= all(same_contrast(b["contrasts"][c], v, "ci95_trajectory_bootstrap")
                  for c, v in w["contrasts"].items())
    return bool(ok)


def d11_block(cell_map: dict, sub: dict, traj: dict) -> dict:
    return {name: {"n_encounters": len(es), "per_arm": per_arm(cell_map, es, L_ARMS + I_ARMS),
                   "contrasts": {c: contrast(cell_map, es, w, traj)
                                 for c, w in D11_CONTRASTS.items()}}
            for name, es in sub.items()}


def printed_mismatches(rows_h: dict, rows_i: dict, levels: dict) -> list[str]:
    """Frozen-rule values that do not round to the values printed in the submitted paper.
    rows_h: judge -> id -> row; rows_i: id -> row; levels: (kind, subset, arm) -> value."""
    out = []
    for judge, printed in PRINTED.items():
        for cid, want in printed.items():
            r = (rows_h[judge] if cid in SPLIT else rows_i)[cid]["frozen"]
            mine = (fmt(r["estimate"]), fmt(r["ci95"][0]), fmt(r["ci95"][1]))[:len(want)]
            if mine != want:
                out.append(f"{judge} {cid}: recomputed {mine}, printed {want}")
    for key, want in PRINTED_LEVELS.items():
        if fmt(levels[key], signed=False) != want:
            out.append(f"{key}: recomputed {fmt(levels[key], signed=False)}, printed {want}")
    return out


# ---- the analysis ------------------------------------------------------------------------------

def row(frozen_map: dict, strict_map: dict | None, es: list[str], weights: dict,
        traj: dict) -> dict:
    """One listed contrast under both rules, with the two terms of the reading rule."""
    def one(cell_map):
        c = contrast(cell_map, es, weights, traj)
        return {"estimate": c["estimate"], "ci95": c["ci95_trajectory_bootstrap"],
                "n_encounters": c["n_encounters"], "n_trajectories": c["n_trajectories"]}
    out = {"frozen": one(frozen_map)}
    if strict_map is not None:
        out["strict"] = one(strict_map)
        out["sign_kept"] = sign_kept(out["frozen"]["estimate"], out["strict"]["estimate"])
        out["clear"] = clear(out["frozen"]["estimate"], out["strict"]["ci95"])
    return out


def split_rows(frozen: dict, strict_m: dict | None, sub: dict, traj: dict) -> dict:
    """judge -> contrast id -> row, for Part H."""
    return {judge: {cid: row(frozen["frozen_arms"][judge],
                             None if strict_m is None else strict_m["frozen_arms"][judge],
                             sub[s], WEIGHTS[c], traj)
                    for cid, (s, c) in SPLIT.items()}
            for judge in frozen["frozen_arms"]}


def instruction_rows(frozen: dict, strict_m: dict | None, sub: dict, traj: dict) -> dict:
    """contrast id -> row, for Part I."""
    f_maps = comparator_maps(frozen)
    s_maps = None if strict_m is None else comparator_maps(strict_m)
    return {cid: row(f_maps[comp], None if s_maps is None else s_maps[comp], sub[s],
                     WEIGHTS[c], traj)
            for cid, (comp, s, c) in INSTRUCTION.items()}


def frozen_levels(frozen: dict, sub: dict) -> dict:
    """The levels that the submitted text prints, under the frozen rule (primary judge)."""
    arms, inst = frozen["frozen_arms"][PRIMARY], frozen["instruction"]
    comp = component_means(frozen, sub, PRIMARY)
    out = {("acceptable", s, a): per_arm(arms, sub[s], (a,))[a]["mean"]
           for s in ("hit", "miss") for a in L_ARMS}
    out.update({(o, s, a): comp[o][s][a] for o in COMPONENTS for s in ("hit", "miss")
                for a in L_ARMS})
    out.update({("acceptable", s, a): per_arm(inst, sub[s], (a,))[a]["mean"]
                for s in SUBSETS for a in I_ARMS})
    return out


def levels(frozen: dict, strict_m: dict, sub: dict) -> dict:
    """Description only: the arm means and components under both rules."""
    both = {"frozen": frozen, "strict": strict_m}
    return {
        "frozen_arms": {j: {s: {rule: {a: v["mean"] for a, v in per_arm(
            m["frozen_arms"][j], sub[s], L_ARMS).items()} for rule, m in both.items()}
            for s in ("hit", "miss")} for j in frozen["frozen_arms"]},
        "instruction_arms": {s: {rule: {a: v["mean"] for a, v in per_arm(
            m["instruction"], sub[s], I_ARMS).items()} for rule, m in both.items()}
            for s in SUBSETS},
        "components": {j: {rule: component_means(m, sub, j) for rule, m in both.items()}
                       for j in frozen["frozen_arms"]},
    }


def d11_reading(m: dict, sub: dict, traj: dict) -> dict:
    """The D11 reading labels on one rule's contrasts (frozen comparators). Information only:
    the labels need two miss contrasts that are not in the D16 list, so only the labels are
    kept."""
    cell_map = comparator_maps(m)["frozen"]
    c = {s: {name: contrast(cell_map, sub[s], w, traj) for name, w in D11_CONTRASTS.items()}
         for s in ("hit", "miss")}
    return {"misses_without_history": reading_misses(c["miss"]["I10_minus_L10"],
                                                     c["miss"]["L00_minus_I10"]),
            "misses_with_history": reading_misses(c["miss"]["I11_minus_L11"],
                                                  c["miss"]["L01_minus_I11"]),
            "hits": reading_hits(c["hit"]["L10_minus_I10"]),
            "hits_with_history": reading_hits(c["hit"]["L11_minus_I11"])}


def strict_all_means(strict_m: dict, encounters) -> dict:
    """judge -> arm -> strict mean on all encounters (gate 2, against the D5 record)."""
    return {j: {a: v["mean"] for a, v in per_arm(cell_map, list(encounters), L_ARMS).items()}
            for j, cell_map in strict_m["frozen_arms"].items()}


def matches_d5(strict_means: dict, d5: dict) -> bool:
    return all(close(strict_means[j][a],
                     d5["judges"][j]["strict_rule"]["acceptable_strict"]["per_arm"][a]["mean"])
               for j in strict_means for a in L_ARMS)


def identity(rows_i: dict, strict_means: dict, d5: dict) -> dict:
    """All 48: passages over instruction (I7) and instruction over none (-I1) sum to L10-L00.
    The third term is a point estimate only, asserted equal to the D5 record."""
    out = {}
    for rule in ("frozen", "strict"):
        passages, instruction = rows_i["I7"][rule]["estimate"], -rows_i["I1"][rule]["estimate"]
        out[rule] = {"passages_over_instruction": passages,
                     "instruction_over_none": instruction, "sum": passages + instruction}
    d5_value = d5["judges"][PRIMARY]["strict_rule"]["acceptable_strict"]["contrasts"][
        "L10_minus_L00"]["estimate"]
    from_means = strict_means[PRIMARY]["L10"] - strict_means[PRIMARY]["L00"]
    out["strict"]["L10_minus_L00_d5_record"] = d5_value
    out["strict"]["equals_d5_record"] = close(out["strict"]["sum"], d5_value) and close(
        from_means, d5_value)
    return out


def changed_components(lv: dict) -> list[str]:
    """important_error cannot change under the strict rule; any difference is listed."""
    out = []
    for judge, by_rule in lv["components"].items():
        f, s = by_rule["frozen"]["important_error"], by_rule["strict"]["important_error"]
        out += [f"{judge} {name} {a}" for name in f for a in f[name]
                if not close(f[name][a], s[name][a])]
    return out


def analyze(frozen: dict, strict_m: dict, encounters, hit: dict, traj: dict, d5: dict) -> dict:
    """Everything after the gates: both rules side by side, and the reading rule."""
    sub = subsets(encounters, hit)
    rows_h = split_rows(frozen, strict_m, sub, traj)
    rows_i = instruction_rows(frozen, strict_m, sub, traj)
    lv = levels(frozen, strict_m, sub)
    strict_means = strict_all_means(strict_m, encounters)
    return {
        "n_encounters": len(sub["all"]), "n_hits": len(sub["hit"]),
        "n_misses": len(sub["miss"]),
        "part_h": rows_h, "part_i": rows_i, "levels_description_only": lv,
        "identity_all_48": identity(rows_i, strict_means, d5),
        "important_error_changed": changed_components(lv),
        "scorable_cells": {
            "frozen_rule": len(frozen["scorable"]), "strict_rule": len(strict_m["scorable"]),
            "only_under_frozen_rule": sorted(set(frozen["scorable"])
                                             - set(strict_m["scorable"])),
            "only_under_strict_rule": sorted(set(strict_m["scorable"])
                                             - set(frozen["scorable"]))},
        "d11_reading_information_only": {"frozen": d11_reading(frozen, sub, traj),
                                         "strict": d11_reading(strict_m, sub, traj)},
        "reading_rule": reading_rule(rows_h[PRIMARY], rows_h[SECONDARY], rows_i),
    }


# ---- the supplement table ----------------------------------------------------------------------

def tex(value: str) -> str:
    return f"${value}$"


def tex_cell(r: dict) -> str:
    return (f"{tex(fmt(r['estimate']))} [{tex(fmt(r['ci95'][0]))}, "
            f"{tex(fmt(r['ci95'][1]))}]")


def tex_name(contrast_name: str) -> str:
    a, b = contrast_name.split("_minus_")
    return f"{a}$-${b}"


def latex_table(result: dict) -> str:
    """The table of the new supplement section, in the style of Table S16. Generated from the
    report; no hand transcription."""
    where = {"all": "all 48", "hit": "hits", "miss": "misses"}
    lines = [r"\begin{table*}[t]", r"\caption{" + latex_caption(result) + r"}\label{tab:s-d16}",
             r"\small", r"\begin{tabular}{@{}lllll@{}}", r"\toprule",
             r" & \multicolumn{2}{l}{Primary judge} & \multicolumn{2}{l}{Secondary judge} \\",
             r"Contrast, encounters & Frozen rule & Strict & Frozen rule & Strict \\",
             r"\midrule",
             r"\multicolumn{5}{@{}l}{\emph{Hit/miss split of the frozen arms}} \\"]
    for cid, (s, c) in SPLIT.items():
        p, q = result["part_h"][PRIMARY][cid], result["part_h"][SECONDARY][cid]
        lines.append(f"{tex_name(c)}, {where[s]} & {tex_cell(p['frozen'])} & "
                     f"{tex_cell(p['strict'])} & {tex_cell(q['frozen'])} & "
                     f"{tex_cell(q['strict'])} \\\\")
    for comp, title in (("frozen", "Instruction arms against the frozen arms (pre-specified "
                                   "comparators)"),
                        ("anchors", "Instruction arms against the same-day arms (D11-S, post "
                                    "hoc)")):
        lines += [r"\midrule", r"\multicolumn{5}{@{}l}{\emph{" + title + r"}} \\"]
        for cid, (k, s, c) in INSTRUCTION.items():
            if k == comp:
                r = result["part_i"][cid]
                lines.append(f"{tex_name(c)}, {where[s]} & {tex_cell(r['frozen'])} & "
                             f"{tex_cell(r['strict'])} & -- & -- \\\\")
    lines += [r"\bottomrule", r"\end{tabular}", r"\end{table*}"]
    return "\n".join(lines) + "\n"


def latex_caption(result: dict) -> str:
    lv = result["levels_description_only"]

    def means(judge: str, s: str) -> str:
        return ", ".join(fmt(lv["frozen_arms"][judge][s]["strict"][a], signed=False)
                         for a in L_ARMS)

    def inst(s: str) -> str:
        v = lv["instruction_arms"][s]["strict"]
        return f"{fmt(v['I10'], signed=False)} and {fmt(v['I11'], signed=False)}"

    return (
        "Acceptability with \\emph{present} required (strict) on the hit/miss split and on the "
        "instruction arms, next to the frozen rule; 95\\% trajectory-bootstrap intervals. "
        f"Hits: {result['n_hits']} encounters; misses: {result['n_misses']}. The instruction "
        "arms were scored by the primary judge only. Strict arm means (L00, L10, L01, L11): "
        f"hits {means(PRIMARY, 'hit')} (secondary {means(SECONDARY, 'hit')}); misses "
        f"{means(PRIMARY, 'miss')} (secondary {means(SECONDARY, 'miss')}). Strict means of I10 "
        f"and I11: all 48, {inst('all')}; hits, {inst('hit')}; misses, {inst('miss')}. "
        "EXPLORATORY, post hoc, added after peer review.")


# ---- I/O ---------------------------------------------------------------------------------------

def load() -> dict:
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    trajs = read_jsonl(ROOT / "data/cases/trajectories.jsonl")
    traj = {e["encounter_id"]: t for t in trajs for e in t["encounters"]}
    encounters = sorted(primary_encounters(refs, traj))
    frozen_records = [r for d in RUNS for r in read_jsonl(ROOT / d / "records.jsonl")]
    frozen_judged = {}
    for judge, effort in JUDGES.items():
        frozen_judged[judge] = {}
        for d in RUNS:
            frozen_judged[judge].update(live(
                read_jsonl(ROOT / d / "judgments" / f"{judge}.jsonl"), judge, effort))
    run = ROOT / INSTRUCTION_RUN
    run_records = read_jsonl(run / "records.jsonl")
    run_judged = live(read_jsonl(judgments_file(run, NEW_JUDGE)), NEW_JUDGE, NEW_EFFORT)
    hashes = {j["judge_prompt_hash"] for j in [*frozen_judged[PRIMARY].values(),
                                               *run_judged.values()]}
    if len(hashes) != 1:
        raise SystemExit(f"judge prompt hashes differ: {hashes}")
    hit = {e: v > 0 for e, v in evidence_recall(
        [r for r in frozen_records if r["status"] == "fresh"], refs, encounters).items()}
    return {"refs": refs, "traj": traj, "encounters": encounters, "hit": hit,
            "frozen_records": frozen_records, "frozen_judged": frozen_judged,
            "run_records": run_records, "run_judged": run_judged}


def committed() -> dict:
    return {k: json.loads((ROOT / path).read_text()) for k, path in COMMITTED.items()}


def gate_frozen(frozen: dict, d: dict, want: dict) -> dict:
    """Gate 1. No strict cell exists when this runs."""
    sub, traj = subsets(d["encounters"], d["hit"]), d["traj"]
    maps = comparator_maps(frozen)
    checks = {
        "retrieval_hit": all(reproduces_split(frozen, sub, traj,
                                              want["retrieval_hit"]["judges"][j], j)
                             for j in JUDGES),
        "core_facts": all(reproduces_components(frozen, sub, want["core_facts"]["judges"][j], j)
                          for j in JUDGES),
        "d11": want["d11"]["comparator"] == "frozen" and reproduces_block(
            d11_block(maps["frozen"], sub, traj), want["d11"]["subsets"]),
        "d11_reading": d11_reading(frozen, sub, traj) == want["d11"]["reading"],
        "d11_s": reproduces_block(
            executor_block(maps["anchors"], d["encounters"], d["hit"], traj),
            want["d11_s"]["variants"]["anchor_comparator"]["subsets"]),
    }
    mismatches = printed_mismatches(split_rows(frozen, None, sub, traj),
                                    instruction_rows(frozen, None, sub, traj),
                                    frozen_levels(frozen, sub))
    return {"committed_reports_reproduced": checks, "printed_values_mismatches": mismatches,
            "passed": all(checks.values()) and not mismatches}


def summary_lines(result: dict) -> list[str]:
    def both(r):
        f, s = r["frozen"], r["strict"]
        cell = lambda v: (f"{fmt(v['estimate'])} [{fmt(v['ci95'][0])}, "  # noqa: E731
                          f"{fmt(v['ci95'][1])}]")
        return (f"frozen {cell(f)} | strict {cell(s)} | sign kept {r['sign_kept']}, "
                f"clear {r['clear']}")
    lines = []
    for judge, rows in result["part_h"].items():
        lines += [f"{judge} {cid} {SPLIT[cid]}: {both(r)}" for cid, r in rows.items()]
    lines += [f"{PRIMARY} {cid} {INSTRUCTION[cid]}: {both(r)}"
              for cid, r in result["part_i"].items()]
    rule = result["reading_rule"]
    lines += [f"claim H: {rule['claim_h']['outcome']}: {rule['claim_h']['clause']}",
              f"claim I: {rule['claim_i']['outcome']}: {rule['claim_i']['clause']}",
              f"hits-sign-lost: {rule['hits_sign_lost']}"]
    return lines


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--out", required=True)
    p.add_argument("--latex-out", required=True)
    p.add_argument("--plan-commit", default="06edd60")
    p.add_argument("--abstracts-path", required=True,
                   help="the committed file of the conditional abstracts (plan D16)")
    p.add_argument("--abstracts-commit", required=True)
    p.add_argument("--abstracts-note", required=True,
                   help="every open variant has conditional versions, or the owner chose one")
    args = p.parse_args()
    d, want = load(), committed()
    frozen = material(d["frozen_records"], d["frozen_judged"], d["run_records"],
                      d["run_judged"], d["refs"], d["encounters"])
    gate1 = gate_frozen(frozen, d, want)
    if not gate1["passed"]:
        raise SystemExit("gate 1 failed, nothing computed under the strict rule: "
                         + json.dumps(gate1))
    strict_m = material(
        d["frozen_records"],
        {j: strict(judged, d["frozen_records"], d["refs"])
         for j, judged in d["frozen_judged"].items()},
        d["run_records"], strict(d["run_judged"], d["run_records"], d["refs"]), d["refs"],
        d["encounters"])
    if not matches_d5(strict_all_means(strict_m, d["encounters"]), want["d5"]):
        raise SystemExit("gate 2 failed: the strict arm means on all 48 encounters differ from "
                         "the D5 record; no strict number is reported")
    result = analyze(frozen, strict_m, d["encounters"], d["hit"], d["traj"], want["d5"])
    if not result["identity_all_48"]["strict"]["equals_d5_record"]:
        raise SystemExit("the strict identity does not equal the D5 record; nothing reported")
    if result["important_error_changed"]:
        raise SystemExit("important_error changed under the strict rule; nothing reported")
    report = {
        "label": LABEL,
        "plan": {"entry": ".specs/features/post-freeze-diagnostics/plan.md, D16",
                 "commit": args.plan_commit},
        "conditional_abstracts": {"path": args.abstracts_path, "commit": args.abstracts_commit,
                                  "note": args.abstracts_note},
        "definitions": {
            "strict_rule": "D5: a `partial` verdict on a core label fact or a history "
                           "application becomes `absent` before the frozen scoring function "
                           "runs; clarification credit and important_error unchanged "
                           "(scripts/explore_strict_threshold.py, STRICT_RULES['acceptable'])",
            "split_rule": "hit = any reference evidence chunk in the frozen top 6",
            "sign_kept": "the strict estimate is not zero and has the sign of the frozen-rule "
                         "estimate (unrounded)",
            "clear": "the strict 95% interval excludes zero on the side of the frozen-rule "
                     "estimate; a bound equal to zero includes zero (unrounded)",
            "part_h": {cid: f"{c} on {s}" for cid, (s, c) in SPLIT.items()},
            "part_i": {cid: f"{c} on {s}, comparators: {k}"
                       for cid, (k, s, c) in INSTRUCTION.items()},
            "anchors": "same-day anchor arms, 1 repeat (plan D11-S); I arms are the mean of "
                       "their 2 repeats under both comparators",
            "judges": {"part_h": list(JUDGES), "part_i": f"{NEW_JUDGE} only (frozen arms: "
                                                         f"{FROZEN_JUDGE}, {FROZEN_EFFORT})"},
        },
        "bootstrap": {"unit": "trajectory", "resamples": RESAMPLES, "seed": SEED,
                      "interval": "95% percentile",
                      "code": "explore_retrieval_hit.cluster_interval"},
        "gates": {"frozen_rule": gate1, "strict_arm_means_equal_d5_record": True},
        **result,
    }
    out = ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    (ROOT / args.latex_out).write_text(latex_table(result))
    print("\n".join(summary_lines(result)))


if __name__ == "__main__":
    main()
