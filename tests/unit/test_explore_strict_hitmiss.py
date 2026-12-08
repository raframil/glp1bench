"""Offline tests of scripts/explore_strict_hitmiss.py (plan D16): rounding, the terms and
outcomes of the reading rule, the clauses, the strict cells, the gates and the table.

Every reference, record, verdict and cell value is a synthetic fixture written for the test.
No frozen or exploratory judgment is read.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import explore_strict_hitmiss as m  # noqa: E402

ENCS = [f"test-T{i:02d}-01-e1" for i in range(8)]
TRAJ = {e: {"trajectory_id": e.rsplit("-", 1)[0]} for e in ENCS}
HIT = {e: i < 4 for i, e in enumerate(ENCS)}
SUB = m.subsets(ENCS, HIT)
JUDGES = (m.PRIMARY, m.SECONDARY)


def cell_map(values: dict[str, tuple[float, float]]) -> dict:
    """(eid, arm) -> value; each arm has one value on hits and one on misses."""
    return {(e, a): (hit if HIT[e] else miss) for a, (hit, miss) in values.items() for e in ENCS}


def material(l_arms: dict, anchors: dict, inst: dict, error: float = 0.0) -> dict:
    arms = cell_map(l_arms)
    facts = cell_map({a: (1.0, 0.5) for a in m.L_ARMS})
    errors = cell_map({a: (error, error) for a in m.L_ARMS})
    return {"frozen_arms": {j: dict(arms) for j in JUDGES}, "anchors": cell_map(anchors),
            "instruction": cell_map(inst),
            "components": {j: {"facts_ok": facts, "important_error": errors} for j in JUDGES},
            "scorable": [f"frozen/{e}/{a}/1" for e in ENCS for a in m.L_ARMS]}


FROZEN = material(
    {"L00": (0.5, 0.5), "L10": (1.0, 0.0), "L01": (0.5, 1.0), "L11": (0.5, 0.5)},
    {"L00": (0.5, 0.5), "L10": (1.0, 0.5), "L01": (1.0, 1.0), "L11": (1.0, 0.5)},
    {"I10": (0.0, 0.0), "I11": (0.0, 0.0)})
STRICT = material(
    {"L00": (0.5, 0.5), "L10": (0.75, 0.25), "L01": (0.25, 0.5), "L11": (0.25, 0.25)},
    {"L00": (0.5, 0.5), "L10": (1.0, 0.5), "L01": (1.0, 1.0), "L11": (1.0, 0.5)},
    {"I10": (0.5, 0.5), "I11": (0.0, 0.0)})
D5 = {"judges": {j: {"strict_rule": {"acceptable_strict": {
    "per_arm": {"L00": {"mean": 0.5}, "L10": {"mean": 0.5}, "L01": {"mean": 0.375},
                "L11": {"mean": 0.25}},
    "contrasts": {"L10_minus_L00": {"estimate": 0.0}}}}} for j in JUDGES}}


# ---- rounding and terms ------------------------------------------------------------------------

def test_rounding_is_half_away_from_zero_on_the_decimal_representation():
    assert m.fmt(0.125) == "+0.13" and m.fmt(-0.125) == "-0.13"
    assert m.fmt(0.375) == "+0.38" and m.fmt(-0.2955) == "-0.30"
    assert f"{0.125:.2f}" == "0.12"  # what the plan's rule replaces


def test_a_value_that_rounds_to_zero_has_no_sign_and_levels_have_none():
    assert m.fmt(0.0) == "0.00" and m.fmt(-0.004) == "0.00" and m.fmt(0.004) == "0.00"
    assert m.fmt(0.5769, signed=False) == "0.58"


def test_sign_kept_needs_a_nonzero_estimate_of_the_frozen_sign():
    assert m.sign_kept(0.2, 0.01) and m.sign_kept(-0.3, -0.01)
    assert not m.sign_kept(0.2, 0.0) and not m.sign_kept(0.2, -0.1)
    assert not m.sign_kept(-0.3, 0.1)


def test_clear_is_on_the_side_of_the_frozen_estimate_and_zero_bounds_include_zero():
    assert m.clear(0.2, [0.01, 0.3]) and m.clear(-0.2, [-0.3, -0.01])
    assert not m.clear(0.2, [0.0, 0.3]) and not m.clear(-0.2, [-0.3, 0.0])
    assert not m.clear(0.2, [-0.3, -0.01])  # excludes zero, on the other side
    assert not m.clear(-0.2, [0.01, 0.3])


# ---- outcomes and clauses ----------------------------------------------------------------------

def rows(ids, kept=(), unclear=()):
    return {c: {"sign_kept": c not in kept, "clear": c not in unclear} for c in ids}


def test_claim_h_has_four_exclusive_outcomes():
    ok = rows(m.SPLIT)
    assert m.outcome_h(ok, ok) == "H-holds"
    assert m.outcome_h(ok, rows(m.SPLIT, kept=("H3",))) == "H-primary-only"
    assert m.outcome_h(rows(m.SPLIT, unclear=("H4",)), ok) == "H-direction"
    assert m.outcome_h(rows(m.SPLIT, kept=("H1",)), ok) == "H-fails"


def test_claim_h_ignores_h2_and_the_secondary_intervals():
    primary = rows(m.SPLIT, kept=("H2",), unclear=("H2",))
    secondary = rows(m.SPLIT, kept=("H2",), unclear=("H1", "H3", "H4"))
    assert m.outcome_h(primary, secondary) == "H-holds"


def test_claim_h_order_of_the_checks():
    # a lost sign wins over an unclear interval; an unclear interval over the secondary judge
    assert m.outcome_h(rows(m.SPLIT, kept=("H1",), unclear=("H3",)),
                       rows(m.SPLIT, kept=("H4",))) == "H-fails"
    assert m.outcome_h(rows(m.SPLIT, unclear=("H3",)),
                       rows(m.SPLIT, kept=("H4",))) == "H-direction"


def test_claim_i_has_three_outcomes_on_i1_and_i2_only():
    assert m.outcome_i(rows(m.INSTRUCTION)) == "I-holds"
    assert m.outcome_i(rows(m.INSTRUCTION, unclear=("I2",))) == "I-direction"
    assert m.outcome_i(rows(m.INSTRUCTION, kept=("I1",))) == "I-fails"
    assert m.outcome_i(rows(m.INSTRUCTION, kept=("I3", "I8"), unclear=("I5",))) == "I-holds"


def test_hits_sign_lost_names_the_contrast():
    assert m.hits_sign_lost(rows(m.INSTRUCTION)) == ()
    assert m.hits_sign_lost(rows(m.INSTRUCTION, kept=("I3",))) == ("I3",)
    assert m.hits_sign_lost(rows(m.INSTRUCTION, kept=("I4",))) == ("I4",)
    assert m.hits_sign_lost(rows(m.INSTRUCTION, kept=("I4", "I3"))) == ("I3", "I4")
    assert m.hits_sign_lost(rows(m.INSTRUCTION, unclear=("I3", "I4"))) == ()


def test_every_clause_is_the_plan_text_with_the_label_and_no_number():
    for text in m.CLAUSES.values():
        assert text.startswith("With only complete statements counted, ")
        assert text.endswith("(post hoc, added after peer review; Supplement S21).")
        assert not any(ch.isdigit() for ch in text.replace("S21", ""))
    assert m.CLAUSES["H-holds"] == (
        "With only complete statements counted, the split held under the primary judge, with "
        "the same directions under the secondary judge (post hoc, added after peer review; "
        "Supplement S21).")
    assert "not every interval that had excluded zero still did" in m.CLAUSES["H-direction"]
    assert all("against the frozen arms" in m.CLAUSES[o]
               for o in ("I-holds", "I-direction", "I-fails"))


def test_the_hits_clause_goes_before_the_parenthesis_in_three_fixed_forms():
    assert m.clause_i("I-holds", ()) == m.CLAUSES["I-holds"]
    assert m.clause_i("I-holds", ("I3",)) == (
        "With only complete statements counted, the instruction cost against the frozen arms "
        "held; with the instruction fixed, the gain on hits without history did not keep its "
        "sign (post hoc, added after peer review; Supplement S21).")
    assert "the gain on hits with history did not keep its sign (post hoc" in m.clause_i(
        "I-fails", ("I4",))
    assert "the gains on hits did not keep their signs (post hoc" in m.clause_i(
        "I-direction", ("I3", "I4"))


def test_reading_rule_reports_survival_caveat_and_the_abstract_in_words():
    ok_h, ok_i = rows(m.SPLIT), rows(m.INSTRUCTION)
    held = m.reading_rule(ok_h, ok_h, ok_i)
    assert held["claim_h"]["survives"] and not held["claim_h"]["caveat_everywhere"]
    assert held["claim_i"]["survives"] and not held["hits_sign_lost"]["flag"]
    weak = m.reading_rule(rows(m.SPLIT, unclear=("H1",)), ok_h,
                          rows(m.INSTRUCTION, kept=("I2", "I4")))
    assert weak["claim_h"]["outcome"] == "H-direction"
    assert weak["claim_h"]["caveat_everywhere"]
    assert not weak["claim_h"]["abstract_says_it_in_words"]
    assert weak["claim_i"]["outcome"] == "I-fails"
    assert weak["claim_i"]["abstract_says_it_in_words"]
    assert weak["hits_sign_lost"] == {"flag": True, "set_by": ["I4"],
                                      "caveat_on_the_hits_statement": True}
    assert weak["caveat"] == "under the pre-specified scoring"


# ---- the list, the strict cells and the analysis -----------------------------------------------

def test_the_list_is_the_plan_list():
    assert list(m.SPLIT) == ["H1", "H2", "H3", "H4"]
    assert list(m.INSTRUCTION) == [f"I{i}" for i in range(1, 12)]
    assert [c for c, v in m.INSTRUCTION.items() if v[0] == "anchors"] == ["I8", "I9", "I10",
                                                                         "I11"]
    assert set(m.PRINTED[m.PRIMARY]) == set(m.SPLIT) | set(m.INSTRUCTION)
    assert set(m.PRINTED[m.SECONDARY]) == set(m.SPLIT)


REF = {"encounter_id": "test-X01-01-e1", "encounter_type": "history_needed",
       "label_silent": False,
       "items": [{"item_id": "f1", "type": "label_fact", "core": True, "safety": False},
                 {"item_id": "h1", "type": "history_application", "safety": False},
                 {"item_id": "c1", "type": "clarification", "for_items": ["h1"]}]}


def verdicts(**kw):
    return {k: {"verdict": x, "quote": "", "valid": True} for k, x in kw.items()}


def test_strict_attaches_the_encounter_and_changes_only_partial_core_and_history():
    records = [{"record_id": "r1", "encounter_id": REF["encounter_id"], "arm": "I11"}]
    judged = {"r1": {"record_id": "r1", "status": "ok",
                     "verdicts": verdicts(f1="partial", h1="partial", c1="yes")},
              "orphan": {"record_id": "orphan", "status": "ok", "verdicts": {}}}
    out = m.strict(judged, records, {REF["encounter_id"]: REF})
    assert set(out) == {"r1"}
    assert out["r1"]["verdicts"]["f1"]["verdict"] == "absent"
    assert out["r1"]["verdicts"]["h1"]["verdict"] == "absent"
    assert out["r1"]["verdicts"]["c1"]["verdict"] == "yes"
    assert judged["r1"]["verdicts"]["f1"]["verdict"] == "partial"  # the input is not changed


def test_strict_refuses_an_encounter_without_a_reference():
    records = [{"record_id": "r1", "encounter_id": "test-unknown", "arm": "L00"}]
    with pytest.raises(SystemExit):
        m.strict({"r1": {"record_id": "r1", "status": "ok", "verdicts": {}}}, records, {})


def test_material_scores_the_instruction_arms_as_their_l_arm_under_each_rule():
    refs = {REF["encounter_id"]: REF}
    base = {"encounter_id": REF["encounter_id"], "status": "fresh"}
    frozen_records = [{**base, "record_id": f"{a}-{k}", "arm": a, "repeat_id": k}
                      for a in m.L_ARMS for k in (1, 2)]
    run_records = [{**base, "record_id": f"{a}-{k}", "arm": a, "repeat_id": k}
                   for a in ("I10", "I11") for k in (1, 2)]
    run_records += [{**base, "record_id": f"anchor-{a}", "arm": a, "repeat_id": 1}
                    for a in m.L_ARMS]
    # the history item is partial and the clarification item is met in every answer
    v = verdicts(f1="present", h1="partial", c1="yes")
    judge = lambda recs: {r["record_id"]: {"record_id": r["record_id"], "status": "ok",  # noqa: E731
                                           "verdicts": v, "other_claim": None} for r in recs}
    frozen_judged = {j: judge(frozen_records) for j in JUDGES}
    run_judged = judge(run_records)
    eid = REF["encounter_id"]
    frozen = m.material(frozen_records, frozen_judged, run_records, run_judged, refs, [eid])
    strict_m = m.material(
        frozen_records, {j: m.strict(x, frozen_records, refs) for j, x in frozen_judged.items()},
        run_records, m.strict(run_judged, run_records, refs), refs, [eid])
    assert all(frozen["frozen_arms"][m.PRIMARY][(eid, a)] == 1.0 for a in m.L_ARMS)
    assert frozen["instruction"] == {(eid, "I10"): 1.0, (eid, "I11"): 1.0}
    # strict: the no-history arms keep the clarification credit; the history arms lose it
    assert strict_m["frozen_arms"][m.SECONDARY][(eid, "L00")] == 1.0
    assert strict_m["frozen_arms"][m.SECONDARY][(eid, "L01")] == 0.0
    assert strict_m["instruction"] == {(eid, "I10"): 1.0, (eid, "I11"): 0.0}
    assert strict_m["anchors"][(eid, "L10")] == 1.0 and strict_m["anchors"][(eid, "L11")] == 0.0
    # 2 judges x 4 arms x 2 repeats, 4 anchors, 2 instruction arms x 2 repeats
    assert frozen["scorable"] == strict_m["scorable"] and len(frozen["scorable"]) == 24
    assert strict_m["components"][m.PRIMARY]["important_error"][(eid, "L01")] == 0.0


def test_analyze_gives_both_rules_side_by_side_for_every_listed_contrast():
    out = m.analyze(FROZEN, STRICT, ENCS, HIT, TRAJ, D5)
    assert (out["n_encounters"], out["n_hits"], out["n_misses"]) == (8, 4, 4)
    for judge in JUDGES:
        assert set(out["part_h"][judge]) == set(m.SPLIT)
    assert set(out["part_i"]) == set(m.INSTRUCTION)
    h1, h3 = out["part_h"][m.PRIMARY]["H1"], out["part_h"][m.PRIMARY]["H3"]
    assert h1["frozen"]["estimate"] == pytest.approx(0.5)
    assert h1["strict"]["estimate"] == pytest.approx(0.25) and h1["sign_kept"] and h1["clear"]
    assert h3["frozen"]["estimate"] == pytest.approx(-0.5)
    assert h3["strict"]["estimate"] == pytest.approx(-0.25) and h3["clear"]
    assert h1["frozen"]["n_encounters"] == 4 and h1["frozen"]["n_trajectories"] == 4
    h2 = out["part_h"][m.PRIMARY]["H2"]  # 0.0 under both rules: no sign to keep
    assert not h2["sign_kept"] and not h2["clear"]
    i1, i8 = out["part_i"]["I1"], out["part_i"]["I8"]
    assert i1["frozen"]["estimate"] == pytest.approx(0.5) and i1["frozen"]["n_encounters"] == 8
    assert i1["strict"]["estimate"] == pytest.approx(0.0) and not i1["sign_kept"]
    assert i8["frozen"]["estimate"] == pytest.approx(0.5)  # anchors as comparators
    assert out["part_i"]["I11"]["strict"]["estimate"] == pytest.approx(0.5)


def test_analyze_applies_the_reading_rule_and_the_identity():
    out = m.analyze(FROZEN, STRICT, ENCS, HIT, TRAJ, D5)
    rule = out["reading_rule"]
    assert rule["claim_h"]["outcome"] == "H-holds"  # H1, H3, H4 keep sign, constant diffs
    assert rule["claim_i"]["outcome"] == "I-fails"  # strict I1 is exactly zero
    assert rule["claim_i"]["clause"] == m.CLAUSES["I-fails"]
    assert rule["hits_sign_lost"]["flag"] is False
    ident = out["identity_all_48"]
    assert ident["frozen"]["sum"] == pytest.approx(0.0)  # L10 - L00 on all: 0.5 - 0.5
    assert ident["strict"]["sum"] == pytest.approx(0.0)
    assert ident["strict"]["equals_d5_record"] is True
    assert out["important_error_changed"] == []
    assert out["scorable_cells"]["only_under_frozen_rule"] == []


def test_identity_and_gate_2_fail_against_another_d5_record():
    other = {"judges": {j: {"strict_rule": {"acceptable_strict": {
        "per_arm": {a: {"mean": 0.9} for a in m.L_ARMS},
        "contrasts": {"L10_minus_L00": {"estimate": 0.2}}}}} for j in JUDGES}}
    means = m.strict_all_means(STRICT, ENCS)
    assert means[m.PRIMARY] == {"L00": 0.5, "L10": 0.5, "L01": 0.375, "L11": 0.25}
    assert m.matches_d5(means, D5) and not m.matches_d5(means, other)
    out = m.analyze(FROZEN, STRICT, ENCS, HIT, TRAJ, other)
    assert out["identity_all_48"]["strict"]["equals_d5_record"] is False


def test_a_changed_important_error_and_a_changed_scorable_cell_are_listed():
    strict_m = material(
        {"L00": (0.5, 0.5), "L10": (0.75, 0.25), "L01": (0.25, 0.5), "L11": (0.25, 0.25)},
        {"L00": (0.5, 0.5), "L10": (1.0, 0.5), "L01": (1.0, 1.0), "L11": (1.0, 0.5)},
        {"I10": (0.5, 0.5), "I11": (0.0, 0.0)}, error=0.5)
    strict_m["scorable"] = strict_m["scorable"][1:] + ["frozen/new/L00/1"]
    out = m.analyze(FROZEN, strict_m, ENCS, HIT, TRAJ, D5)
    assert len(out["important_error_changed"]) == 2 * 2 * 4  # judges x subsets x arms
    assert out["scorable_cells"]["only_under_strict_rule"] == ["frozen/new/L00/1"]
    assert len(out["scorable_cells"]["only_under_frozen_rule"]) == 1


# ---- gate 1 --------------------------------------------------------------------------------------

def committed_split(frozen: dict, judge: str) -> dict:
    """What scripts/explore_retrieval_hit.py would have written for these cells."""
    cells = frozen["frozen_arms"][judge]
    out = {}
    for name in ("hit", "miss"):
        es = SUB[name]
        res = {"n_encounters": len(es), "n_trajectories": len(es),
               "per_arm": {a: sum(cells[(e, a)] for e in es) / len(es) for a in m.L_ARMS}}
        for c in ("L10_minus_L00", "L11_minus_L01"):
            v = m.contrast(cells, es, m.WEIGHTS[c], TRAJ)
            res[c] = {"estimate": v["estimate"], "ci95": v["ci95_trajectory_bootstrap"]}
        out[name] = res
    return out


def test_the_split_gate_passes_on_its_own_numbers_and_fails_on_a_changed_one():
    want = committed_split(FROZEN, m.PRIMARY)
    assert m.reproduces_split(FROZEN, SUB, TRAJ, want, m.PRIMARY)
    want["miss"]["L10_minus_L00"]["ci95"][0] += 1e-9
    assert not m.reproduces_split(FROZEN, SUB, TRAJ, want, m.PRIMARY)
    want = committed_split(FROZEN, m.PRIMARY)
    want["hit"]["per_arm"]["L11"] += 1e-9
    assert not m.reproduces_split(FROZEN, SUB, TRAJ, want, m.PRIMARY)


def test_the_block_and_component_gates_compare_means_and_contrasts():
    block = m.d11_block(m.comparator_maps(FROZEN)["frozen"], SUB, TRAJ)
    assert set(block) == {"all", "hit", "miss"}
    assert m.reproduces_block(block, block)
    changed = {k: {**v, "per_arm": {a: dict(x) for a, x in v["per_arm"].items()}}
               for k, v in block.items()}
    changed["all"]["per_arm"]["I10"]["mean"] = 0.25
    assert not m.reproduces_block(block, changed)
    means = m.component_means(FROZEN, SUB, m.PRIMARY)
    want = {o: {s: {"per_arm": dict(v)} for s, v in by.items()} for o, by in means.items()}
    assert m.reproduces_components(FROZEN, SUB, want, m.PRIMARY)
    want["facts_ok"]["miss"]["per_arm"]["L10"] = 0.4
    assert not m.reproduces_components(FROZEN, SUB, want, m.PRIMARY)


def test_printed_values_are_compared_after_rounding(monkeypatch):
    rows_h = m.split_rows(FROZEN, None, SUB, TRAJ)
    rows_i = m.instruction_rows(FROZEN, None, SUB, TRAJ)
    assert "strict" not in rows_h[m.PRIMARY]["H1"]  # the gate computes no strict number
    levels = m.frozen_levels(FROZEN, SUB)
    printed = {
        m.PRIMARY: {**{c: tuple(m.fmt(x) for x in (r["frozen"]["estimate"],
                                                   *r["frozen"]["ci95"]))
                       for c, r in rows_h[m.PRIMARY].items()},
                    **{c: tuple(m.fmt(x) for x in (r["frozen"]["estimate"],
                                                   *r["frozen"]["ci95"]))
                       for c, r in rows_i.items()}},
        m.SECONDARY: {c: (m.fmt(r["frozen"]["estimate"]),)
                      for c, r in rows_h[m.SECONDARY].items()}}
    monkeypatch.setattr(m, "PRINTED", printed)
    monkeypatch.setattr(m, "PRINTED_LEVELS", {k: m.fmt(levels[k], signed=False)
                                              for k in m.PRINTED_LEVELS})
    assert m.printed_mismatches(rows_h, rows_i, levels) == []
    printed[m.SECONDARY]["H3"] = ("-0.99",)
    monkeypatch.setitem(m.PRINTED_LEVELS, ("acceptable", "hit", "L11"), "0.99")
    out = m.printed_mismatches(rows_h, rows_i, levels)
    assert len(out) == 2 and "H3" in out[0] and "L11" in out[1]


def test_the_printed_table_holds_the_submitted_values():
    assert m.PRINTED[m.PRIMARY]["H3"] == ("-0.30", "-0.44", "-0.14")
    assert m.PRINTED[m.PRIMARY]["I8"] == ("+0.05", "0.00", "+0.11")
    assert m.PRINTED[m.SECONDARY]["H1"] == ("+0.33",)
    assert m.PRINTED_LEVELS[("facts_ok", "miss", "L10")] == "0.34"


# ---- the table -----------------------------------------------------------------------------------

def test_the_latex_table_has_every_listed_contrast_once_and_the_labels():
    out = m.analyze(FROZEN, STRICT, ENCS, HIT, TRAJ, D5)
    table = m.latex_table(out)
    body = [line for line in table.splitlines() if line.endswith(r"\\") and "$-$" in line]
    assert len(body) == len(m.SPLIT) + len(m.INSTRUCTION)
    assert body[0].startswith("L10$-$L00, hits & $+0.50$ [")
    assert sum(line.endswith(r"& -- & -- \\") for line in body) == len(m.INSTRUCTION)
    assert "EXPLORATORY, post hoc, added after peer review." in table
    assert r"\label{tab:s-d16}" in table and "Hits: 4 encounters; misses: 4." in table
    assert "hits 0.50, 0.75, 0.25, 0.25 (secondary 0.50, 0.75, 0.25, 0.25)" in table
    assert "all 48, 0.50 and 0.00" in table
    assert "$0.00$" in table and "$+0.00$" not in table and "$-0.00$" not in table
