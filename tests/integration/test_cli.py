"""DOC-01/DOC-03 CLI smoke: estimate, spend gate, offline mock run on the test DB."""

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from glp1rag.cli import main

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]
SENTINEL = "SENTINEL-REFERENCE-FACT-7731"


def _question(qid, text, audience):
    return {"question_id": qid, "intent_group_id": "g-" + qid, "text": text,
            "input_language": "en", "output_language": "en", "target_jurisdiction": "US",
            "audience": audience, "origin": "author_written_synthetic", "category": "smoke",
            "product_context": None, "split": "dev"}


def _chunk(i, audience):
    text = f"placeholder storage text number {i}"
    return {"chunk_id": f"t:{i:04d}", "doc_id": "t", "ordinal": i, "title": "Test label",
            "text": text, "retrieval_text": text,
            "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
            "product_ids": ["us-ozempic-injection"], "ingredient": "semaglutide",
            "jurisdiction": "US", "source_language": "en", "audience": audience,
            "version_date": "05/2026", "is_current_version": True, "section_path": ["S"],
            "page_start": 1, "page_end": 1, "source_sha256": "y",
            "source_url": "https://example.test", "source_class": "regulatory_label"}


@pytest.fixture
def workspace(tmp_path, cfg, table_name):
    """A throwaway project root using the test embedder/reranker and a temp DB table."""
    (tmp_path / "config").mkdir()
    (tmp_path / "corpus").mkdir()
    (tmp_path / "data").mkdir()
    shutil.copy(ROOT / "corpus" / "sources.toml", tmp_path / "corpus" / "sources.toml")
    shutil.copytree(ROOT / "prompts", tmp_path / "prompts")
    text = (ROOT / "config" / "pilot.toml").read_text()
    for old, new in [('provider = "huggingface"', 'provider = "test-hash"'),
                     ("dim = 768", "dim = 64"),
                     ('provider = "sentence-transformers"', 'provider = "test-overlap"'),
                     ('tokenizer = "BAAI/bge-base-en-v1.5"', 'tokenizer = "test-whitespace"'),
                     ('table = "chunks_v2"', f'table = "{table_name}"'),
                     ('questions = "data/questions/dev.jsonl"', 'questions = "data/q.jsonl"')]:
        assert old in text, old
        text = text.replace(old, new)
    (tmp_path / "config" / "pilot.toml").write_text(text)
    (tmp_path / "corpus" / "chunks.jsonl").write_text(
        "".join(json.dumps(_chunk(i, a)) + "\n"
                for i, a in enumerate(["patient", "professional"] * 4)))
    (tmp_path / "data" / "references").mkdir()
    (tmp_path / "data" / "references" / "dev.jsonl").write_text(json.dumps({
        "question_id": "q1", "expected_facts": [SENTINEL], "evidence": [],
        "answerability_in_corpus": "answerable", "acceptable_handling": SENTINEL,
        "unacceptable_claims": [], "validation_status": "unvalidated_author_draft"}) + "\n")
    (tmp_path / "data" / "q.jsonl").write_text(
        json.dumps(_question("q1", "placeholder storage question", "patient")) + "\n" +
        json.dumps(_question("q2", "placeholder storage question", "professional")) + "\n")
    return tmp_path / "config" / "pilot.toml"


def test_dry_estimate_prints_call_count_and_sends_nothing(workspace, capsys):
    assert main(["--config", str(workspace), "run", "--dry-estimate", "--repeats", "2"]) == 0
    est = json.loads(capsys.readouterr().out)
    assert est["calls"] == 2 * 3 * 2
    assert not (workspace.parents[1] / "runs").exists()


@pytest.mark.parametrize("profile_args", [[], ["--generator", "claude-opus"]])
def test_live_run_without_confirm_spend_exits_before_any_call(workspace, capsys, profile_args):
    assert main(["--config", str(workspace), "run", *profile_args]) == 2
    assert "--confirm-spend" in capsys.readouterr().err
    assert not (workspace.parents[1] / "runs").exists()


def test_dry_estimate_uses_the_active_profile_and_its_prices(workspace, capsys):
    assert main(["--config", str(workspace), "run", "--dry-estimate"]) == 0
    est = json.loads(capsys.readouterr().out)
    assert (est["generator_profile"], est["provider"], est["model"], est["effort"]) == (
        "openai-luna", "openai", "gpt-6-luna", "medium")
    assert est["max_output_tokens_total"] == est["calls"] * 32000
    assert est["cost_usd_upper_bound"] == round(
        (est["input_tokens_estimate"] * 0.10 + est["max_output_tokens_total"] * 0.50) / 1e6, 4)
    assert main(["--config", str(workspace), "run", "--dry-estimate",
                 "--generator", "claude-opus"]) == 0
    claude = json.loads(capsys.readouterr().out)
    assert (claude["generator_profile"], claude["provider"], claude["model"]) == (
        "claude-opus", "anthropic", "claude-opus-5-5")


def test_generator_flag_is_recorded_in_the_run_manifest(workspace, capsys):
    assert main(["--config", str(workspace), "index"]) == 0
    assert main(["--config", str(workspace), "run", "--provider", "mock",
                 "--generator", "claude-opus", "--run-id", "profile-check"]) == 0
    capsys.readouterr()
    run_dir = workspace.parents[1] / "runs" / "exploratory" / "profile-check"
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["settings"]["generator_profile"] == "claude-opus"


def test_unknown_generator_profile_exits_2(workspace, capsys):
    assert main(["--config", str(workspace), "run", "--dry-estimate", "--generator", "nope"]) == 2
    assert "nope" in capsys.readouterr().err


def test_offline_mock_run_writes_records_for_every_question_and_arm(workspace, capsys):
    assert main(["--config", str(workspace), "index"]) == 0
    capsys.readouterr()
    assert main(["--config", str(workspace), "run", "--provider", "mock",
                 "--run-id", "smoke"]) == 0
    summary = json.loads(capsys.readouterr().out)
    run_dir = workspace.parents[1] / "runs" / "exploratory" / "smoke"
    records = [json.loads(line) for line in (run_dir / "records.jsonl").read_text().splitlines()]
    assert sorted((r["question_id"], r["arm"]) for r in records) == [
        ("q1", "A"), ("q1", "B"), ("q1", "C"), ("q2", "A"), ("q2", "B"), ("q2", "C")]
    assert all(r["is_mock"] and r["status"] == "fresh" for r in records)
    assert summary["fresh_generations"] == 0
    b = next(r for r in records if r["arm"] == "B")
    assert b["retrieval"]["selected"][0]["chunk_id"].startswith("t:")
    assert SENTINEL not in (run_dir / "records.jsonl").read_text()
    manifest = json.loads((run_dir / "manifest.json").read_text())
    assert manifest["settings"]["generator_profile"] == "openai-luna"
    assert b["corpus_hash"] == json.loads(
        (workspace.parents[1] / "corpus" / "index_manifest.json").read_text())["corpus_hash"]


@pytest.mark.parametrize("profile_args,key_var", [([], "OPENAI_API_KEY"),
                                                   (["--generator", "claude-opus"],
                                                    "ANTHROPIC_API_KEY")])
def test_live_run_prints_estimate_then_refuses_the_retired_path(workspace, capsys, monkeypatch,
                                                                profile_args, key_var):
    # Live A/B/C runs bypass the study spend ledger, so they are retired (AD-006; EXEC-05..07).
    for var in ("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN",
                "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    code = main(["--config", str(workspace), "run", *profile_args, "--confirm-spend"])
    out = capsys.readouterr()
    assert code == 2
    assert json.loads(out.out)["calls"] == 6
    assert "run-2x2" in out.err
    assert not (workspace.parents[1] / "runs").exists()
