"""Oracle diagnostic arms O10/O11 (AD-018): passage selection, rendering, record labels."""

from pathlib import Path

import pytest

from glp1rag.cases import Encounter, Trajectory
from glp1rag.oracle import (
    ARMS,
    evidence_chunk_ids,
    oracle_selection,
    plan,
    primary_encounters,
    rename,
)
from glp1rag.prompts import render_encounter

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"


def _chunk(cid, text):
    return {"chunk_id": cid, "doc_id": cid.split(":")[0], "title": "WEGOVY label",
            "section_path": ["2 DOSAGE"], "page_start": None, "page_end": None,
            "audience": "professional", "jurisdiction": "US", "version_date": "2026-06-18",
            "spl_version": "19", "section_code": "x", "effective_time": "20260618",
            "product_ids": ["us-wegovy-injection"], "text": text, "retrieval_text": "IGNORED"}


CHUNKS = {c: _chunk(c, f"text of {c} " * n) for c, n in
          (("d:1:a", 10), ("d:2:b", 10), ("d:3:c", 10), ("d:4:d", 10), ("d:5:e", 10),
           ("d:6:f", 10), ("d:7:g", 10), ("d:8:h", 10))}
REF = {"encounter_id": "test-F01-01-e1", "label_silent": False, "items": [
    {"item_id": "f1", "type": "label_fact", "text": "CHECKLIST TEXT ONE",
     "evidence": [{"chunk_id": "d:3:c", "quote": "text of"}, {"chunk_id": "d:1:a", "quote": "q"}]},
    {"item_id": "f2", "type": "label_fact", "text": "CHECKLIST TEXT TWO",
     "evidence": [{"chunk_id": "d:3:c", "quote": "text of"}]},
    {"item_id": "u1", "type": "unacceptable_claim", "text": "UNACCEPTABLE CLAIM TEXT"}]}
FROZEN = [{"chunk_id": c} for c in ("d:8:h", "d:1:a", "d:7:g", "d:6:f", "d:5:e", "d:4:d")]


def words(text):
    return len(text.split())


def test_evidence_ids_are_deduplicated_in_item_order():
    assert evidence_chunk_ids(REF) == ["d:3:c", "d:1:a"]


def test_evidence_first_then_frozen_non_evidence_in_rank_order():
    sel = oracle_selection(REF, FROZEN, CHUNKS, words, final_k=6, budget=10_000)
    assert [p["chunk_id"] for p in sel["selected"]] == \
        ["d:3:c", "d:1:a", "d:8:h", "d:7:g", "d:6:f", "d:5:e"]
    assert [p["label"] for p in sel["selected"]] == ["E1", "E2", "E3", "E4", "E5", "E6"]
    assert sel["padding_chunk_ids"] == ["d:8:h", "d:7:g", "d:6:f", "d:5:e"]
    assert sel["oracle"] and not sel["retrieval_empty"]
    assert all("retrieval_text" not in p for p in sel["selected"])


def test_budget_drops_padding_from_the_end_but_never_evidence():
    per = words(CHUNKS["d:1:a"]["text"])
    sel = oracle_selection(REF, FROZEN, CHUNKS, words, final_k=6, budget=3 * per)
    assert [p["chunk_id"] for p in sel["selected"]] == ["d:3:c", "d:1:a", "d:8:h"]
    assert sel["dropped_budget"] == ["d:5:e", "d:6:f", "d:7:g"]
    tiny = oracle_selection(REF, FROZEN, CHUNKS, words, final_k=6, budget=1)
    assert [p["chunk_id"] for p in tiny["selected"]] == ["d:3:c", "d:1:a"]
    assert tiny["evidence_over_budget"]


def test_missing_evidence_chunk_is_refused():
    ref = {**REF, "items": [{"item_id": "f1", "evidence": [{"chunk_id": "nope"}]}]}
    with pytest.raises(KeyError):
        oracle_selection(ref, FROZEN, CHUNKS, words, final_k=6, budget=10_000)


ENC = Encounter(encounter_id="test-F01-01-e1", date="2026-07-15", message="Can I skip a dose?",
                message_origin="author_written_synthetic", source_question_id=None,
                wording=None, adaptation=[])
TRAJ = Trajectory(trajectory_id="test-F01-01", split="test", family="F01",
                  product_id="us-wegovy-injection", label_doc_id="d",
                  origin="author_written_synthetic", sex="female", birth_year=1970, events=[],
                  encounters=[ENC])


@pytest.mark.parametrize("oracle_arm", sorted(ARMS))
def test_oracle_prompt_renders_no_evaluation_field(oracle_arm):
    sel = oracle_selection(REF, FROZEN, CHUNKS, words, final_k=6, budget=10_000)
    msgs = render_encounter(TRAJ, ENC, ARMS[oracle_arm], sel["selected"], PROMPTS)
    text = msgs["system"] + msgs["user"]
    for leak in ("CHECKLIST TEXT", "UNACCEPTABLE CLAIM", "f1", "u1", "label_fact", "oracle",
                 "IGNORED", "test-F01-01"):
        assert leak not in text
    assert "text of d:3:c" in msgs["user"]


def test_primary_encounters_are_test_semaglutide_label_grounded():
    t2 = Trajectory(trajectory_id="test-F02-01", split="test", family="F02",
                    product_id="us-zepbound-injection", label_doc_id="z", origin="x",
                    sex="male", birth_year=1960, events=[],
                    encounters=[Encounter("test-F02-01-e1", "2026-07-01", "m", "x", None, None,
                                          [])])
    refs = [REF, {**REF, "encounter_id": "test-F02-01-e1"},
            {**REF, "encounter_id": "test-F01-01-e2", "label_silent": True}]
    assert primary_encounters(refs, [TRAJ, t2]) == ["test-F01-01-e1"]


def test_plan_and_rename():
    todo = plan([TRAJ], ["test-F01-01-e1"], repeats=2)
    assert [(e.encounter_id, a, r) for _, e, a, r in todo] == [
        ("test-F01-01-e1", "O10", 1), ("test-F01-01-e1", "O11", 1),
        ("test-F01-01-e1", "O10", 2), ("test-F01-01-e1", "O11", 2)]
    rec = {"record_id": "run:test-F01-01-e1:L10:r2", "encounter_id": "test-F01-01-e1",
           "arm": "L10", "repeat_id": 2}
    out = rename(rec, "O10", "run")
    assert out["record_id"] == "run:test-F01-01-e1:O10:r2"
    assert (out["arm"], out["rendered_as"]) == ("O10", "L10")
