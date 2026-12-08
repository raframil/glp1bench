# Artifact: retrieval augmentation and longitudinal patient context for GLP-1 therapy support

This archive accompanies the paper "Evaluating Retrieval Augmentation and Longitudinal Patient Context in LLM-Based GLP-1 Therapy Support" by Rafael Framil Alves dos Santos, Adler Diniz de Souza and Laércio Augusto Baldochi (Federal University of Itajubá), accepted at the ACM/SIGAPP Symposium on Applied Computing (SAC 2027). It holds the supplementary material (`paper/supplement.pdf`, sections S1–S21), the code, the synthetic case bank, the frozen study inputs, and every run and analysis output that the paper and the supplement report. The paper is published by ACM in the SAC 2027 proceedings; only its supplement is included here. This is version 1.0.0 of the archive.

**Please read these before using the archive:**
- **Synthetic cases.** Every patient, trajectory and message is synthetic. No real patient data was used.
- **Automated evaluation only.** The outcomes are verdicts from LLM judges. They are not clinical validation, and agreement between judges is not agreement between humans.
- **Not for patient use.** This is research software. It is not patient-facing.

`.specs/features/longitudinal-2x2/spec.md` is the pre-registration as frozen at `freeze-v1`, published unedited so its hash verifies. `.specs/features/post-freeze-diagnostics/plan.md` is the post-freeze diagnostics plan. The file says it is not pre-registered with freeze-v1, and that it was written on 2026-10-01 at about 04:55 BRT, "before any oracle generation was sent and before any author rating." Its 2026-10-13 section says: "Written on 2026-10-13, before any of the analyses or runs below was carried out." This copy differs from the original only in that the advisors' names were replaced by "advisor" and "co-advisor", so its hash does not match the authors' internal copy; nothing else in the file was changed. Both files contain internal cross-references (AD-*, PLAN §, brief §, owner decisions, and in the plan `.specs/STATE.md` and review notes) to project notes that are not part of this artifact.

## Layout

| Path | Contents |
|---|---|
| `paper/supplement.pdf` | Supplementary material, 10 pages, sections S1–S21. The paper is published by ACM and is not in this archive |
| `LICENSE`, `LICENSE-DATA`, `NOTICE`, `CITATION.cff` | The licences, the third-party notice and the citation metadata |
| `data/cases/` | Synthetic trajectories, encounter checklists (`references.jsonl`), analysis tags, and design and verification notes |
| `data/calibration/` | Judge calibration set: answers with injected errors and the expected verdicts |
| `data/freeze/freeze-v1.json` | SHA-256 of every frozen study input and the corpus hash |
| `prompts/`, `prompts/judge/` | Generation and judge prompts (frozen) |
| `config/pilot.toml` | Frozen study configuration |
| `config/revision.toml` | Post-freeze configuration (OpenRouter route, spend stop) |
| `corpus/` | Label manifest, SPL sources, extraction and chunk audits, index manifest |
| `src/glp1rag/` | Retrieval, generation, judging, scoring (`scoring.py`) and analysis (`analysis2x2.py`) |
| `scripts/` | Post hoc and post-freeze analyses (`explore_*.py`) and audits |
| `scripts/claims/`, `scripts/check_claims.py` | The source file of every number in the paper and the supplement. The checker reads the paper's LaTeX sources, which are not in this archive, so here the `claims/` files serve as a map; the checker's unit tests run on fixtures |
| `tests/` | Offline unit tests. The integration tests need the retrieval database |
| `runs/frozen/` | Frozen final runs, judgments and the pre-specified analysis |
| `runs/exploratory/` | Post hoc and post-freeze analyses and runs, each in its own folder |
| `.specs/features/longitudinal-2x2/spec.md` | Pre-registration frozen at `freeze-v1`, published unedited so its hash verifies |
| `.specs/features/post-freeze-diagnostics/plan.md` | Post-freeze diagnostics plan. Opening entry dated 2026-10-01 and the D5–D14 section dated 2026-10-13. Advisors' names replaced by role words. Not part of freeze-v1 |
| `docs/openrouter_route.md` | How the post-freeze calls were routed |
| `rater-app/` | The web app the two independent raters used (S20; Vite, React, Supabase): what each screen shows in `src/components/`, the instructions and class definitions in `src/lib/copy.ts`, the bundled rater-facing items in `src/data/`, and the append-only storage rules in `supabase/schema.sql` |

## Where each supplement section comes from

| Section | Files |
|---|---|
| S1 Label corpus and retrieval index | `corpus/`, `src/glp1rag/` (retrieval) |
| S2 Case bank details | `data/cases/` |
| S3 Exploratory tirzepatide stratum | `runs/frozen/analysis-final-2026-09-30/` |
| S4 Prompts, arms and leakage controls | `prompts/`, `src/glp1rag/prompts.py`, `src/glp1rag/longitudinal.py` |
| S5 Run details, operations and failures | `runs/frozen/final-2026-09-30/`, `runs/frozen/final-2026-09-30-retry1/` |
| S6 Checklist items and judge rules | `prompts/judge/`, `src/glp1rag/judge.py`, `src/glp1rag/scoring.py` |
| S7 Judge check by error injection | `runs/frozen/calibration-2026-09-30/`, `runs/exploratory/g1-audit-2026-10-13/` |
| S8 Pre-specification and freeze | `data/freeze/freeze-v1.json`, `.specs/features/longitudinal-2x2/spec.md` |
| S9 Statistical notes | `runs/exploratory/sensitivity-2026-10-01/`, `runs/exploratory/t-intervals-2026-10-13/` |
| S10 Retrieval diagnostics | `runs/exploratory/retrieval-hit-2026-09-30/`, `runs/exploratory/core-facts-2026-10-14/`, `runs/exploratory/retrieval-variants-2026-10-13/` |
| S11 Oracle diagnostic | `runs/exploratory/oracle-v1-2026-10-01/` |
| S12 Label-silent stratum (RQ4) | `runs/frozen/analysis-final-2026-09-30/` |
| S13 Open-item flags | `runs/exploratory/flags-2026-10-13/` |
| S14 Author adjudication | `runs/exploratory/author-adjudication-2026-10-01/`, `runs/exploratory/author-audit-2026-10-01/` |
| S15 Answer length | `runs/exploratory/answer-length-2026-10-01/` |
| S16 Strict threshold | `runs/exploratory/strict-threshold-2026-10-13/` |
| S17 Post-freeze runs | `runs/exploratory/calibration-sol-2026-10-13/`, `rejudge-frozen-2026-10-13/`, `instruction-arms-2026-10-13/`, `calibration-gemini-2026-10-13/`, `third-judge-2026-10-13/` |
| S18 Worked examples | `runs/exploratory/examples-2026-10-13/` |
| S19 Second executor | `runs/exploratory/second-executor-glm-2026-10-14/` |
| S20 Independent blind adjudication | `runs/exploratory/d13-adjudication-2026-10-14/` (pseudonymised human ratings in `ratings/`, analysis in `analysis.json`), `rater-app/` |
| S21 Strict threshold on the hit/miss split and the instruction arms | `runs/exploratory/strict-hitmiss-2026-11-23/`, `scripts/explore_strict_hitmiss.py` |

Each output folder was written by the script named in its report or in the docstring of the matching `scripts/explore_*.py`. Those scripts read the committed runs and send no request to any provider.

## Checking the archive

You need Python 3.11.

```bash
python3.11 -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -q -m "not integration"          # offline tests; no provider is ever called
.venv/bin/python -c "from pathlib import Path; from glp1rag.freeze import check_frozen; print(check_frozen(Path('.')))"
PYTHONPATH=src:scripts .venv/bin/python scripts/explore_core_facts.py --out runs/exploratory/check/report.json
```

**What the checks show:**
- `check_frozen` re-hashes the frozen inputs against `data/freeze/freeze-v1.json` and prints the freeze file's SHA-256. `MANIFEST.json` records the expected value.
- **Rebuilding retrieval** needs Docker (PostgreSQL with pgvector) and the label files. Get the labels with `glp1rag acquire`, `extract` and `index`, which follow `corpus/manifest.jsonl`. The label text itself is not redistributed here, because its redistribution terms were not reviewed. The passages each answer received are in the run records.
- **New generations or judgments** need provider keys (see `.env.example`). Every paid command prints an estimate and refuses to run without `--confirm-spend`.

## Licences

- **Code** (`src/`, `scripts/`, `tests/`, `rater-app/`, `config/`, `pyproject.toml`, `docker-compose.yml`): MIT License, see `LICENSE`.
- **Data, run records and supplementary material** (`data/`, `runs/`, `prompts/`, `corpus/`, `.specs/`, `docs/`, `paper/supplement.pdf`, this file): Creative Commons Attribution 4.0 International (CC BY 4.0), see `LICENSE-DATA`.
- **Third-party material keeps its own terms**, see `NOTICE`: the excerpts of FDA-approved drug labels, and the 17 patient questions from Tan et al. (JMIR Formative Research 2025;9:e78289, CC BY 4.0).

## How to cite

Cite the paper (ACM SAC 2027) and this archive by the DOI of its archived release on Zenodo. `CITATION.cff` holds the title, the version, the authors and their ORCID iDs.

## What this archive is, and what was left out

The archive is a curated copy, not the development repository.
- **Left out:** the development repository's version-control history, credentials, the working notes, the internal review reports, the paper sources, the tools that build and check them, and the paper PDF, which ACM publishes.
- **Edited in the text files** (`MANIFEST.json` lists the files of the first two kinds and the number of edits in each):
  - absolute local paths became `<repo>`;
  - the names of two internal pre-submission reviewers became "Reviewer A" and "Reviewer B", and their role is given as "reviewer" (in the post-freeze plan, "advisor" and "co-advisor");
  - comments, docstrings and one error message in 14 code and configuration files no longer point to internal notes or to the development repository's database container. No code path, number or written output changed.
- **The two raters of S20** appear only under the pseudonyms R1 and R2.

No number, verdict, run record or frozen input was changed, except that the rater profile descriptions in `runs/exploratory/d13-adjudication-2026-10-14/ratings/raters.json` were generalized and their years of practice and timestamps were removed for anonymity. The SHA-256 that `analysis.json` and `ratings/export.json` record for `raters.json` (`3340efb2…`) is therefore that of the original file and does not match this copy. The CSV files keep their original CRLF line endings (`.gitattributes`), so the hashes recorded for them match. The freeze check above passes on this copy.
