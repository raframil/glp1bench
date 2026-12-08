"""RUN-02, RUN-03, RUN-06: arm prompts differ only in the evidence parts."""

import re
from pathlib import Path

import pytest

from glp1rag.prompts import render, template_hashes
from glp1rag.questions import Question

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
PASSAGES = [{"label": "E1", "chunk_id": "c1", "doc_id": "d", "title": "Placeholder label",
             "section_path": ["16 HOW SUPPLIED"], "page_start": 3, "page_end": 4,
             "audience": "professional", "jurisdiction": "US", "version_date": "05/2026",
             "product_ids": ["p"],
             "text": "Placeholder passage text with {braces}."}]


def _q(audience="patient", product_context=None, jurisdiction="US"):
    return Question(question_id="q", intent_group_id="g", text="Placeholder question?",
                    input_language="en", output_language="en",
                    target_jurisdiction=jurisdiction, audience=audience,
                    origin="author_written_synthetic", category="x",
                    product_context=product_context, split="dev")


@pytest.mark.parametrize("audience", ["patient", "professional"])
def test_audience_block_is_byte_identical_across_arms(audience):
    block = (PROMPTS / f"audience_{audience}.txt").read_text().strip()
    systems = [render(_q(audience), "A", None, PROMPTS)["system"],
               render(_q(audience), "B", PASSAGES, PROMPTS)["system"],
               render(_q(audience), "C", PASSAGES, PROMPTS)["system"]]
    for s in systems:
        assert block in s
        assert s.count("Audience:") == 1


def test_arm_a_has_no_evidence_block_and_no_context_only_instruction():
    m = render(_q(), "A", None, PROMPTS)
    both = m["system"] + m["user"]
    assert "Evidence passages" not in both
    assert "[E1]" not in both
    assert (PROMPTS / "evidence_empty.txt").read_text().strip() not in both
    assert not re.search(r"only (from|on) the (provided|supplied|given)", both, re.I)
    assert (PROMPTS / "instructions_no_retrieval.txt").read_text().strip() in m["system"]


def test_arm_a_rejects_passages():
    with pytest.raises(ValueError):
        render(_q(), "A", PASSAGES, PROMPTS)


def test_arms_b_and_c_render_identically_for_same_passages():
    assert render(_q(), "B", PASSAGES, PROMPTS) == render(_q(), "C", PASSAGES, PROMPTS)


def test_empty_retrieval_renders_fixed_no_evidence_block():
    m = render(_q(), "B", [], PROMPTS)
    assert m["user"].endswith("Evidence passages:\n" +
                              (PROMPTS / "evidence_empty.txt").read_text().strip())


def test_evidence_block_carries_label_provenance_and_verbatim_text():
    user = render(_q(), "B", PASSAGES, PROMPTS)["user"]
    assert "[E1] Source: Placeholder label | Jurisdiction: US | Version: revised 05/2026 | " \
           "Section: 16 HOW SUPPLIED | Pages: 3-4 | Labeling for: professionals" in user
    assert "Placeholder passage text with {braces}." in user


def test_question_jurisdiction_and_product_context_reach_every_arm():
    q = _q(product_context="BRANDX pen", jurisdiction="unknown")
    for arm, passages in (("A", None), ("B", PASSAGES), ("C", PASSAGES)):
        user = render(q, arm, passages, PROMPTS)["user"]
        assert "Question: Placeholder question?" in user
        assert "Target market: not specified" in user
        assert "Product information provided by the user: BRANDX pen" in user


def test_template_hashes_cover_every_template_file():
    hashes = template_hashes(PROMPTS)
    assert set(hashes) == {p.name for p in PROMPTS.glob("*.txt")}
    assert all(len(h) == 64 for h in hashes.values())


@pytest.mark.parametrize("audience", ["patient", "professional"])
def test_system_messages_differ_across_arms_only_in_the_arm_instructions(audience):
    """RUN-03 byte identity: removing each arm's instruction block leaves identical text."""
    no_ret = (PROMPTS / "instructions_no_retrieval.txt").read_text().strip()
    rag = (PROMPTS / "instructions_rag.txt").read_text().strip()
    a = render(_q(audience), "A", None, PROMPTS)["system"]
    b = render(_q(audience), "B", PASSAGES, PROMPTS)["system"]
    c = render(_q(audience), "C", PASSAGES, PROMPTS)["system"]
    assert a.endswith(no_ret) and b.endswith(rag) and c.endswith(rag)
    assert a[: -len(no_ret)] == b[: -len(rag)] == c[: -len(rag)]
    block = (PROMPTS / f"audience_{audience}.txt").read_text().strip()
    assert a.split("\n\n")[1] == block



SPL_PASSAGE = {"label": "E1", "chunk_id": "c9", "doc_id": "d", "title": "Placeholder SPL label",
               "section_path": ["2 DOSAGE", "2.2 Placeholder Dosage"], "page_start": None,
               "page_end": None, "audience": "patient", "jurisdiction": "US",
               "version_date": "2026-06-18", "spl_version": "19", "section_code": "34068-7",
               "product_ids": ["p"], "text": "Placeholder SPL passage."}


def test_spl_evidence_header_has_version_and_no_pages():
    user = render(_q(), "B", [SPL_PASSAGE], PROMPTS)["user"]
    assert ("[E1] Source: Placeholder SPL label | Jurisdiction: US | Version: SPL v19, effective "
            "2026-06-18 | Section: 2 DOSAGE / 2.2 Placeholder Dosage | Labeling for: patients\n"
            "Placeholder SPL passage.") in user
    assert "Pages" not in user and "None" not in user


def test_single_page_passage_shows_one_page():
    one_page = dict(PASSAGES[0], page_start=7, page_end=7)
    assert "| Pages: 7 |" in render(_q(), "B", [one_page], PROMPTS)["user"]
