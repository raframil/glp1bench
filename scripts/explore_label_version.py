"""The retrieved passage from a label version not yet in force (methods triage R5). No LLM calls.

EXPLORATORY, post hoc. One of the 432 frozen L10/L11 passages (test-F04-02-e2, E5) comes from
MOUNJARO SPL v40, effective after its encounter date. This script:
  1. downloads, from DailyMed (public, unbilled), the SPL version that was in force on the
     encounter date and checks, line by line, whether the passage text already occurs in it
     (word-normalised);
  2. recomputes the five primary contrasts for both frozen judges with and without that
     encounter, with the frozen encounter-mean and trajectory-bootstrap procedure.
Writes runs/exploratory/label-version-2026-10-16/report.json. Usage:

    PYTHONPATH=src .venv/bin/python scripts/explore_label_version.py
"""
import io
import json
import re
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from collections import defaultdict

import explore_retrieval_hit as h

ROOT = h.ROOT
OUT = ROOT / "runs" / "exploratory" / "label-version-2026-10-16"
ENCOUNTER, CHUNK = "test-F04-02-e2", "us-nda215866-c3aaba26e6f6:0114:facfa6a0"
SETID, VERSION_IN_FORCE = "d2d7da5d-ad07-4228-955f-cf7e355c8cc0", 38
DAILYMED = "https://dailymed.nlm.nih.gov/dailymed"
V3 = "{urn:hl7-org:v3}"
CONTRASTS = {
    "L01-L00": lambda c: c["L01"] - c["L00"], "L11-L10": lambda c: c["L11"] - c["L10"],
    "L10-L00": lambda c: c["L10"] - c["L00"], "L11-L01": lambda c: c["L11"] - c["L01"],
    "interaction": lambda c: (c["L11"] - c["L01"]) - (c["L10"] - c["L00"]),
}


def words(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.lower()))


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def version_check(passage: str) -> dict:
    history = json.loads(fetch(f"{DAILYMED}/services/v2/spls/{SETID}/history.json"))
    raw = fetch(f"{DAILYMED}/getFile.cfm?setid={SETID}&type=zip&version={VERSION_IN_FORCE}")
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        xml = next(n for n in z.namelist() if n.endswith(".xml"))
        root = ET.fromstring(z.read(xml))
    label = words("".join(root.itertext()))
    lines = [ln.strip("- ").strip() for ln in passage.splitlines() if ln.strip("- ").strip()]
    found = [words(ln) in label for ln in lines]
    return {"setid": SETID, "history": history["data"]["history"][:4],
            "version_checked": int(root.find(V3 + "versionNumber").get("value")),
            "effective": root.find(V3 + "effectiveTime").get("value"),
            "lines": len(lines), "lines_found": sum(found),
            "missing": [ln for ln, ok in zip(lines, found, strict=True) if not ok]}


def contrasts_without(encounter: str) -> dict:
    refs = {r["encounter_id"]: r for r in h.read_jsonl(ROOT / "data/cases/references.jsonl")}
    traj = {e["encounter_id"]: t for t in h.read_jsonl(ROOT / "data/cases/trajectories.jsonl")
            for e in t["encounters"]}
    out = {}
    for judge, effort in h.JUDGES.items():
        records, judgments = [], {}
        for run in h.RUNS:
            records += [r for r in h.read_jsonl(ROOT / run / "records.jsonl")
                        if r["status"] == "fresh"]
            for j in h.read_jsonl(ROOT / run / "judgments" / f"{judge}.jsonl"):
                if j["judge_effort"] == effort and not j.get("is_mock"):
                    judgments[j["record_id"]] = j
        enc = h.primary_encounters(refs, traj)
        cells = h.cell_means(records, judgments, refs, enc)
        out[judge] = {}
        for label, drop in (("all", None), ("without", encounter)):
            kept = [e for e in enc if e != drop and all((e, a) in cells for a in h.ARMS)]
            res = {"n": len(kept)}
            for name, f in CONTRASTS.items():
                by_t = defaultdict(list)
                for e in kept:
                    by_t[traj[e]["trajectory_id"]].append(f({a: cells[(e, a)] for a in h.ARMS}))
                d = [x for v in by_t.values() for x in v]
                res[name] = {"estimate": sum(d) / len(d), "ci95": h.cluster_interval(by_t)}
            out[judge][label] = res
        diff = {k: abs(out[judge]["without"][k]["estimate"] - out[judge]["all"][k]["estimate"])
                for k in CONTRASTS}
        flips = [k for k in CONTRASTS
                 if (out[judge]["all"][k]["ci95"][0] > 0 or out[judge]["all"][k]["ci95"][1] < 0)
                 != (out[judge]["without"][k]["ci95"][0] > 0
                     or out[judge]["without"][k]["ci95"][1] < 0)]
        out[judge]["max_abs_change"] = max(diff.values())
        out[judge]["zero_exclusion_changed"] = flips
    return out


def main() -> None:
    # The text the model received, as recorded in the frozen retrieval trace.
    trace = next(r["trace"] for r in h.read_jsonl(ROOT / h.RUNS[0] / "retrieval.jsonl")
                 if r["encounter_id"] == ENCOUNTER)
    chunk = next(p for p in trace["selected"] if p["chunk_id"] == CHUNK)
    report = {"label": "EXPLORATORY post hoc (methods triage R5); no LLM calls",
              "encounter": ENCOUNTER, "chunk_id": CHUNK, "passage_label": chunk["label"],
              "passage_spl_version": chunk["spl_version"],
              "passage_effective": chunk["effective_time"],
              "version_in_force": version_check(chunk["text"]),
              "leave_one_out": contrasts_without(ENCOUNTER)}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(report, indent=1) + "\n")
    v = report["version_in_force"]
    print(f"v{v['version_checked']} effective {v['effective']}: "
          f"{v['lines_found']}/{v['lines']} passage lines found")
    for judge, r in report["leave_one_out"].items():
        print(judge, "max change", round(r["max_abs_change"], 4),
              "zero-exclusion changed:", r["zero_exclusion_changed"])


if __name__ == "__main__":
    main()
