"""Post hoc, after peer review (2026-11-25): why the D8 "product_query" variant lowered the hits.

Reads the committed D8 output (runs/exploratory/retrieval-variants-2026-10-13/encounters.jsonl)
and the section path of every selected chunk from the frozen index (the `db` service of
docker-compose.yml, table data_chunks_v2). It counts, for the frozen query and for the query
with product names, the top-level label section of the 6 selected passages, the share from the
patient's own label, and
the sections that hold the reference evidence of the 48 primary encounters. Nothing is retrieved
again, generated or judged, and no provider is called. Usage:

    PYTHONPATH=src .venv/bin/python scripts/explore_d8_product_query_sections.py \
        --out-dir runs/exploratory/d8-product-query-sections-2026-11-25
"""
import argparse
import json
import os
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
D8 = ROOT / "runs/exploratory/retrieval-variants-2026-10-13"
DESCRIPTION = "11 DESCRIPTION"


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def top_section(path: list[str]) -> str:
    return path[0] if path else ""


def chunk_sections(cfg) -> dict[str, str]:
    import psycopg
    from dotenv import dotenv_values

    db = cfg.database
    password = os.environ.get(db.password_env) or dotenv_values(ROOT / ".env").get(db.password_env)
    with psycopg.connect(host=db.host, port=db.port, dbname=db.dbname, user=db.user,
                         password=password, connect_timeout=5) as conn:
        rows = conn.execute(f"SELECT metadata_->>'chunk_id', metadata_->'section_path' "
                            f"FROM data_{db.table}").fetchall()
    return {cid: top_section(path or []) for cid, path in rows}


def summarize(encounters: list[dict], selected, section: dict[str, str]) -> dict:
    sections = Counter(section[c] for e in encounters for c in selected(e))
    own = [sum(c.split(":")[0] == e["label_doc_id"] for c in selected(e)) / len(selected(e))
           for e in encounters]
    return {"sections": dict(sections.most_common()),
            "description_passages": sections.get(DESCRIPTION, 0),
            "encounters_with_description": sum(
                any(section[c] == DESCRIPTION for c in selected(e)) for e in encounters),
            "mean_own_label_share": sum(own) / len(own)}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out-dir", type=Path, required=True)
    args = p.parse_args()

    from glp1rag.config import load_config

    cfg = load_config(ROOT / "config/pilot.toml")
    section = chunk_sections(cfg)
    encounters = read_jsonl(D8 / "encounters.jsonl")
    refs = {r["encounter_id"]: r for r in read_jsonl(ROOT / "data/cases/references.jsonl")}
    evidence = {x["chunk_id"] for e in encounters for i in refs[e["encounter_id"]]["items"]
                for x in i.get("evidence", [])}

    def frozen(e):
        return e["frozen_selected"]

    def product_query(e):
        return e["product_query"]["selected"]

    lost = [e for e in encounters if e["frozen_hit"] and not e["product_query"]["hit"]]
    gained = [e for e in encounters if not e["frozen_hit"] and e["product_query"]["hit"]]
    report = {
        "label": ("EXPLORATORY post hoc analysis, added after peer review: sections of the "
                  "passages selected by the D8 product_query variant; retrieval traces only, "
                  "nothing re-retrieved, generated or judged"),
        "source": str(D8.relative_to(ROOT) / "encounters.jsonl"),
        "n_encounters": len(encounters),
        "hits": {"frozen": sum(e["frozen_hit"] for e in encounters),
                 "product_query": sum(e["product_query"]["hit"] for e in encounters)},
        "hit_to_miss": len(lost), "miss_to_hit": len(gained),
        "hit_to_miss_with_description": sum(
            any(section[c] == DESCRIPTION for c in product_query(e)) for e in lost),
        "evidence_chunks": len(evidence),
        "evidence_sections": dict(Counter(section[c] for c in evidence).most_common()),
        "frozen": summarize(encounters, frozen, section),
        "product_query": summarize(encounters, product_query, section),
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    (args.out_dir / "report.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps({k: report[k] for k in ("hits", "hit_to_miss", "miss_to_hit",
                                              "hit_to_miss_with_description", "evidence_chunks")}))
    print("description passages:", report["frozen"]["description_passages"], "->",
          report["product_query"]["description_passages"], "; encounters:",
          report["product_query"]["encounters_with_description"],
          "; evidence in Description:", report["evidence_sections"].get(DESCRIPTION, 0))
    print(f"own-label share: {report['frozen']['mean_own_label_share']:.2f} -> "
          f"{report['product_query']['mean_own_label_share']:.2f}")


if __name__ == "__main__":
    main()
