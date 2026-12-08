"""Working tool for the claims manifest of scripts/check_claims.py (no API calls).

The manifest is written by hand, part by part. A part is a short Python "patch" script that
imports this module, says for each seeded entry what the source of each number is, and calls
`apply`. The seed comes from scripts/suggest_claims.py: it gives every number an entry with an
anchor, and sometimes a proposed source. This tool only makes that hand work shorter; the
manifest files under scripts/claims/ are the record, and scripts/check_claims.py is the check.

Commands:
    claims_tool.py show <seed.jsonl> <main|supplement> <first line> <last line>
        The seeded entries of a line range: id, anchor, and for each number its seeded source
        (I = full interval, U = unique value) or "?n" with a proposal (P), n = candidates.
    claims_tool.py find <file or alias> <printed number> [...]
        Every key of a JSON file whose value prints as one of the numbers.
    claims_tool.py status <check.json> <main|supplement> <first line> <last line>
        What the checker's --json-out report says about a line range: counts by result, and
        every number that is not ok (mismatch, error, to map, no source, unmapped).

In a patch script, a spec for one number is one of:
    S(file, *key, fmt="2")          a key of a JSON/TOML file (file path or an alias of FILES)
    X("expr", fmt, name=spec, ...)  arithmetic over other sources: min, max, sum, len, abs,
                                    round, int, str, set, sorted, count(xs, v), lens(xs),
                                    halfwidths(xs); slices and indexing are allowed
    C(file, "a/*/b", **where)       a list collected along a path (* = every item); an argument
                                    of X, not a spec by itself
    N(file, **where)                a count of rows of a JSONL/CSV file (where: equal value, or
                                    {"in": [...]}, {"not_in": [...]}, {"prefix": ".."},
                                    {"not_prefix": ".."})
    ROWS(file, at, **where)         like N, for rows that are a list inside a JSON file
    PAT(file, r"regex (group)")     a constant found exactly once in a code or text file
    CITE(bibkey, value)             a value from a cited source (the key must be in the .bib)
    Q(text, file, *key, **where)    a number inside a verbatim quotation: `text` is a piece of
                                    the record field that holds the number
    IGN(reason)                     not a claim (say why)
    UNS(reason)                     no source found (the checker fails on it: report it)
    KEEP                            keep the seeded source, after reading its key
Formats: "2" = two decimals, "+2" = signed, "0" = whole, "%0" = times 100 and whole, "%1",
"0," = thousands, "text" = compare as text. Rounding is half away from zero.

`apply(seed, patches, out)` takes {key: [spec, ...]} with one spec per number, in order. A key
is an entry id ("supplement-140-25"), a line ("supplement-140", if one entry starts there),
"supplement-140#2" (the second entry starting on that line), or a range "supplement-140..158"
(every seeded entry starting on those lines, flattened in order: the way to map a table).
"""
import json
import sys
from pathlib import Path

from check_claims import ROOT, Loader, render
from suggest_claims import formats, leaves, status_of

A = "runs/frozen/analysis-final-2026-09-30/"
E = "runs/exploratory/"
FILES = {
    "FP": A + "claude-opus-5-5/report.json", "FS": A + "gpt-6.1-sol/report.json",
    "AGR": A + "agreement.json",
    "CAL": "runs/frozen/calibration-2026-09-30/calibration_report.json",
    "MAN": "runs/frozen/final-2026-09-30/manifest.json",
    "VAL": "data/cases/validation_report.json", "TRJ": "data/cases/trajectories.jsonl",
    "REF": "data/cases/references.jsonl", "TAGS": "data/cases/analysis_tags.json",
    "HIT": E + "retrieval-hit-2026-09-30/report.json",
    "SENS": E + "sensitivity-2026-10-01/report.json",
    "STRICT": E + "strict-threshold-2026-10-13/report.json",
    "D16": E + "strict-hitmiss-2026-11-23/report.json",
    "CORE": E + "core-facts-2026-10-14/report.json",
    "D11": E + "instruction-arms-2026-10-13/analysis.json",
    "D11S": E + "instruction-arms-2026-10-13/anchor_comparator.json",
    "D15": E + "second-executor-glm-2026-10-14/analysis.json",
    "ORA": E + "oracle-v1-2026-10-01/analysis.json",
    "VAR": E + "retrieval-variants-2026-10-13/report.json",
    "TXT": E + "text-counts-2026-11-23/report.json",
}
KEEP = "keep"


def path_of(alias: str) -> str:
    return FILES.get(alias, alias)


def S(alias: str, *key, fmt: str = "2") -> dict:  # noqa: N802
    return {"source": {"file": path_of(alias), "key": list(key)}, "format": fmt}


def X(expr: str, fmt: str = "2", **args) -> dict:  # noqa: N802
    return {"source": {"expr": expr, "args": {k: v["source"] if "source" in v else v
                                              for k, v in args.items()}}, "format": fmt}


def C(alias: str, path: str, **where) -> dict:  # noqa: N802
    out = {"file": path_of(alias), "collect": path}
    return {**out, "where": where} if where else out


def N(alias: str, **where) -> dict:  # noqa: N802
    return {"source": {"file": path_of(alias), "count": where}, "format": "0"}


def ROWS(alias: str, at: list, fmt: str = "0", **where) -> dict:  # noqa: N802
    return {"source": {"file": path_of(alias), "at": list(at), "count": where}, "format": fmt}


def PAT(alias: str, pattern: str, fmt: str = "0") -> dict:  # noqa: N802
    return {"source": {"file": path_of(alias), "pattern": pattern}, "format": fmt}


def CITE(key: str, value, fmt: str = "0") -> dict:  # noqa: N802
    return {"source": {"cited": key, "value": value}, "format": fmt}


def Q(text: str, alias: str, *key, at: list | None = None, **where) -> dict:  # noqa: N802
    spec = {"file": path_of(alias), "key": list(key), "text": text}
    if at:
        spec["at"] = list(at)
    if where:
        spec["where"] = where
    return {"quoted": spec}


def IGN(reason: str) -> dict:  # noqa: N802
    return {"ignore": reason}


def UNS(reason: str) -> dict:  # noqa: N802
    return {"unsourced": reason}


def files_of(source: dict) -> list[str]:
    if "expr" in source:
        return [f for arg in source["args"].values() for f in files_of(arg)]
    return [source["file"]] if "file" in source else []


def status_for(tokens: list[dict], loader: Loader) -> str:
    """The status of an entry from every file its sources read (the rule of the seeder):
    a frozen run is PRE-SPECIFIED, an exploratory record takes POST-HOC or POST-FREEZE from its
    label, anything else is INPUT; an entry of non-claims only is NOT-A-CLAIM."""
    read = [f for t in tokens for f in files_of(t.get("source") or t.get("quoted") or {})]
    status = status_of([{"source": {"file": f}} for f in read], loader)
    if status != "UNREVIEWED":
        return status
    return "NOT-A-CLAIM" if tokens and all("ignore" in t for t in tokens) else "INPUT"


def load_seed(path: str) -> dict:
    return {e["id"]: e for e in map(json.loads, Path(path).read_text().splitlines())}


def line_of(entry_id: str) -> int:
    return int(entry_id.split("-")[1])


def resolve(seed: dict, key: str) -> list[str]:
    """The entry ids a patch key names, in file order."""
    name = key.split("-")[0]
    if ".." in key:
        lo, hi = key.split("-", 1)[1].split("..")
        return [i for i in seed if i.startswith(name + "-") and int(lo) <= line_of(i) <= int(hi)]
    base, _, nth = key.partition("#")
    ids = [key] if key in seed else [i for i in seed if i.rsplit("-", 1)[0] == base]
    if nth:
        ids = ids[int(nth) - 1:int(nth)]
    if len(ids) != 1:
        raise SystemExit(f"{key}: {len(ids)} entries {ids}")
    return ids


def short(spec: dict) -> str:
    s = spec.get("source") or spec.get("proposal", {}).get("source")
    if not s:
        return ""
    return "/".join(s["file"].split("/")[-2:]) + ":" + "/".join(map(str, s["key"]))


def show(seed_path: str, name: str, lo: int, hi: int) -> None:
    for e in load_seed(seed_path).values():
        if e["id"].split("-")[0] != name or not lo <= line_of(e["id"]) <= hi:
            continue
        occurrence = f" occ={e['occurrence']}" if "occurrence" in e else ""
        print(f"## {e['id']} | {e['anchor'][:150]!r}{occurrence}")
        for t in e["tokens"]:
            if "source" in t:
                print(f"   {t['text']:>10} {t['auto'][0].upper()} {short(t)}")
            else:
                proposal = " P " + short(t) if "proposal" in t else ""
                print(f"   {t['text']:>10} ?{t['n_candidates']}{proposal}")


def find(alias: str, texts: list[str]) -> None:
    data = Loader(ROOT).read(path_of(alias))
    for key, value in leaves(data if isinstance(data, dict) else {"rows": data}):
        if isinstance(value, dict):
            continue
        for text in texts:
            for spec in formats(text):
                try:
                    hit = render(value, spec) == text
                except Exception:  # noqa: BLE001
                    hit = False
                if hit:
                    print(f"  {text:>8} {spec:>3} {'/'.join(map(str, key))}")
                    break


def status(check_path: str, name: str, lo: int, hi: int) -> None:
    report = json.loads(Path(check_path).read_text())
    file = f"{name}.tex"
    rows = [r for r in report["rows"] if r["file"] == file and lo <= r["line"] <= hi]
    counts: dict[str, int] = {}
    for r in rows:
        key = r["result"] if r["result"] != "ok" else f"ok: {r['kind']}"
        counts[key] = counts.get(key, 0) + 1
    unmapped = [u for u in report["unmapped"] if u["file"] == file and lo <= u["line"] <= hi]
    print(f"{file} {lo}-{hi}: {len(rows) + len(unmapped)} numbers; {counts}; "
          f"unmapped {len(unmapped)}")
    for r in rows:
        if r["result"] not in ("ok", "ignored"):
            print(f"  {r['result'].upper()} line {r['line']} {r['text']!r} [{r['id']}] "
                  f"{r.get('computed', r.get('detail', r['kind']))}")
    for u in unmapped:
        print(f"  UNMAPPED line {u['line']} {u['text']!r} …{u['context']}…")
    for x in report["entry_problems"]:
        print(f"  ENTRY {x['entry']}: {x['problem']}")


def patched(entry: dict, specs: list, loader: Loader) -> dict:
    if len(specs) != len(entry["tokens"]):
        raise SystemExit(f"{entry['id']}: {len(specs)} specs for the numbers "
                         f"{[t['text'] for t in entry['tokens']]}")
    tokens = []
    for t, spec in zip(entry["tokens"], specs, strict=True):
        if spec == KEEP:
            if "source" not in t:
                raise SystemExit(f"{entry['id']}: nothing seeded to keep for {t['text']!r}")
            spec = {"source": t["source"], "format": t["format"], "auto": t["auto"]}
        tokens.append({"text": t["text"], **spec})
    row = {"id": entry["id"], "anchor": entry["anchor"],
           "status": status_for(tokens, loader), "tokens": tokens}
    if "occurrence" in entry:
        row["occurrence"] = entry["occurrence"]
    return row


def apply(seed_path: str, patches: dict, out: str) -> None:
    seed, loader, rows, used = load_seed(seed_path), Loader(ROOT), [], set()
    for key, specs in patches.items():
        ids = resolve(seed, key)
        if set(ids) & used:
            raise SystemExit(f"{key}: entries patched twice: {sorted(set(ids) & used)}")
        used |= set(ids)
        sizes = [len(seed[i]["tokens"]) for i in ids]
        if sum(sizes) != len(specs):
            texts = [t["text"] for i in ids for t in seed[i]["tokens"]]
            raise SystemExit(f"{key}: {len(specs)} specs for {sum(sizes)} numbers {texts}")
        start = 0
        for i, n in zip(ids, sizes, strict=True):
            rows.append(patched(seed[i], specs[start:start + n], loader))
            start += n
    Path(out).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
    print(f"{out}: {len(rows)} entries, {sum(len(r['tokens']) for r in rows)} numbers")


if __name__ == "__main__":
    if sys.argv[1] == "show":
        show(sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]))
    elif sys.argv[1] == "find":
        find(sys.argv[2], sys.argv[3:])
    elif sys.argv[1] == "status":
        status(sys.argv[2], sys.argv[3], int(sys.argv[4]), int(sys.argv[5]))
    else:
        raise SystemExit(__doc__)
