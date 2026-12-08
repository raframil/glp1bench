"""Numbers script for the camera-ready (owner decision 24, criterion V2 as amended; no API calls).

Every number in the paper and in the supplement must map to `runs/frozen/`, to a labelled
`runs/exploratory/` record, to `data/`, to configuration, to the spend ledger or to a cited
source. This script prints which, and fails on any number that is unmapped or does not match.

How it works:
  1. It reads `main.tex` and `supplement.tex` and blanks what is not text: comments, the
     preamble, the arguments of structural commands (labels, references, citations, lengths),
     `tikzpicture` bodies and the spans matched by `scripts/claims/ignore.json` (model names,
     identifiers, the 95% of a confidence level).
  2. It finds every number that is left (a "token"). Digits glued to a letter (L00, RQ1,
     test-F12-01-e1, GLP-1) are identifiers, not tokens.
  3. It reads the claims manifest (`scripts/claims/*.jsonl`). An entry is bound to the text by
     an anchor, a verbatim piece of the LaTeX source, not by a line number, so it survives
     edits elsewhere and moves between the two files. The entry lists the tokens inside its
     anchor, in order, each with a source and a format, or with a reason why it is not a claim.
  4. For each token it loads the source, formats the value (half away from zero) and compares
     it with the printed text. A source is a key of a JSON, CSV, JSONL or TOML file, a count
     of rows, a list collected along a path, a constant found once by a pattern in a code or
     text file, an arithmetic expression over such sources, or a
     cited value, whose key must be in `references.bib` (the value itself is not machine-checked).
     A number inside a verbatim quotation is checked as a quotation: the quoted piece must be
     in the record and must hold the number.
It fails (exit code 1) on: a token that no entry covers; an anchor that is missing or
ambiguous; a token count or text that differs from the entry; a value that does not match; a
source outside the allowed roots; an exploratory record without a label; a number that the
manifest marks as having no source.

Usage:
    .venv/bin/python scripts/check_claims.py [--tex-dir paper] [--manifest scripts/claims]
        [--unmapped] [--json-out <file>]
"""
import argparse
import ast
import csv
import json
import re
import tomllib
from collections import Counter
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = ("main.tex", "supplement.tex")
STATUSES = ("PRE-SPECIFIED", "POST-HOC", "POST-FREEZE", "INPUT", "NOT-A-CLAIM", "UNREVIEWED")
# Allowed roots, most specific first: path prefix -> kind of source.
ROOTS = (("runs/frozen/", "frozen"), ("runs/exploratory/", "exploratory"),
         ("runs/spend_ledger.jsonl", "ledger"), ("data/", "data"),
         ("config/", "configuration"), ("src/", "configuration"),
         ("prompts/", "configuration"),
         ("corpus/", "data"),  # the tracked corpus manifests and audits
         (".specs/", "specification"))  # the frozen pre-registration spec
# Commands whose arguments are structure, not text: name -> number of {..} arguments blanked.
STRUCTURAL = {"label": 1, "ref": 1, "eqref": 1, "pageref": 1, "autoref": 1, "cite": 1,
              "citep": 1, "citet": 1, "url": 1, "href": 1, "includegraphics": 1, "input": 1,
              "bibliography": 1, "bibliographystyle": 1, "begin": 1, "end": 1, "vspace": 1,
              "hspace": 1, "setlength": 2, "addtolength": 2, "setcounter": 2, "multicolumn": 2,
              "cmidrule": 1, "cline": 1, "rule": 2, "resizebox": 2, "scalebox": 1,
              "footnotemark": 0, "tabular": 1, "ccsdesc": 1}
MASKED_ENVIRONMENTS = ("tikzpicture", "CCSXML")
TOKEN = re.compile(
    r"(?P<date>(?<![\w-])\d{4}-\d{2}-\d{2}(?![\w-]))"
    r"|(?P<num>(?:(?<=\$)[+\-])?(?<![\w.])\d+(?:(?:\{,\}|,)\d{3}(?!\d))*(?:\.\d+)?(?![\w]))")
IDENTIFIER_BEFORE = re.compile(r"(?:[A-Za-z]|[A-Z0-9]-)\Z")  # \Z: a line break is not a letter
SAFE_NODES = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Load,
              ast.Constant, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.USub, ast.UAdd,
              ast.Subscript, ast.Slice, ast.Compare, ast.Eq, ast.Gt, ast.Lt, ast.GtE,
              ast.LtE, ast.IfExp, ast.Pow)
SAFE_CALLS = {"abs": abs, "min": min, "max": max, "len": len, "sum": sum, "round": round,
              "set": set, "sorted": sorted, "int": int, "str": str,
              "count": lambda xs, value: sum(x == value for x in xs),
              "lens": lambda xs: [len(x) for x in xs],
              "halfwidths": lambda xs: [(hi - lo) / 2 for lo, hi in xs]}


class ClaimError(Exception):
    """A manifest entry that cannot be resolved or does not match."""


# ---- reading the LaTeX source ------------------------------------------------------------------

def blank(text: str, start: int, end: int) -> str:
    """The text with [start, end) replaced by spaces, newlines kept (offsets do not move)."""
    return text[:start] + re.sub(r"[^\n]", " ", text[start:end]) + text[end:]


def strip_comments(text: str) -> str:
    for m in reversed(list(re.finditer(r"(?<!\\)%.*", text))):
        text = blank(text, m.start(), m.end())
    return text


def closing_brace(text: str, opening: int) -> int:
    depth = 0
    for i in range(opening, len(text)):
        if text[i] == "{" and text[i - 1] != "\\":
            depth += 1
        elif text[i] == "}" and text[i - 1] != "\\":
            depth -= 1
            if depth == 0:
                return i
    raise ClaimError(f"unbalanced brace at offset {opening}")


def mask_structure(text: str) -> str:
    """Blank the preamble, the masked environments, and the arguments of structural commands
    (with their optional [..] arguments). Only as many {..} groups as the command takes are
    blanked: the text of \\multicolumn{3}{l}{48 encounters} stays. `text` has no comments."""
    doc = text.find("\\begin{document}")
    if doc >= 0:
        text = blank(text, 0, doc)
    for env in MASKED_ENVIRONMENTS:
        for m in reversed(list(re.finditer(
                rf"\\begin\{{{env}\}}.*?\\end\{{{env}\}}", text, flags=re.S))):
            text = blank(text, m.start(), m.end())
    for m in reversed(list(re.finditer(r"\\([A-Za-z]+)\*?", text))):
        if m.group(1) not in STRUCTURAL:
            continue
        end, pos, braces, optional = m.end(), m.end(), 0, 0
        while pos < len(text):  # optional [..] (and (..) of \cmidrule), then its {..} arguments
            while pos < len(text) and text[pos] in " \n":
                pos += 1
            if pos < len(text) and text[pos] == "[" and optional < 3:
                pos, optional = text.find("]", pos) + 1 or len(text), optional + 1
            elif pos < len(text) and text[pos] == "(" and m.group(1) == "cmidrule":
                pos = text.find(")", pos) + 1 or len(text)
            elif pos < len(text) and text[pos] == "{" and braces < STRUCTURAL[m.group(1)]:
                pos, braces = closing_brace(text, pos) + 1, braces + 1
            else:
                break
            end = pos
        text = blank(text, m.start(), end)
    # table and float placement, column specifications and line spacing
    for pattern in (r"\\\\\[[^\]]*\]", r"\{@\{\}[^\n]*?@\{\}\}", r"(?<=\})\[[htbpH!]+\]"):
        for m in reversed(list(re.finditer(pattern, text))):
            text = blank(text, m.start(), m.end())
    return text


def mask_patterns(text: str, patterns: list[dict]) -> tuple[str, Counter]:
    """Blank every span matched by an ignore pattern; count the numbers each one hides."""
    hidden = Counter()
    for p in patterns:
        for m in reversed(list(re.finditer(p["pattern"], text))):
            hidden[p["reason"]] += len(tokens_in(text, m.start(), m.end()))
            text = blank(text, m.start(), m.end())
    return text, hidden


@dataclass(frozen=True)
class Token:
    start: int
    end: int
    text: str  # normalized: no thousands braces, ASCII sign


def tokens_in(masked: str, start: int = 0, end: int | None = None) -> list[Token]:
    out = []
    for m in TOKEN.finditer(masked, start, len(masked) if end is None else end):
        if m.lastgroup == "num" and IDENTIFIER_BEFORE.search(masked[max(0, m.start() - 2):
                                                                  m.start()]):
            continue
        out.append(Token(m.start(), m.end(), m.group().replace("{,}", ",")))
    return out


@dataclass
class Source:
    """One LaTeX file: the text without comments (for anchors) and its tokens."""
    name: str
    text: str
    tokens: list[Token]
    hidden: Counter
    norm: str = ""
    offsets: list[int] = field(default_factory=list)

    def line(self, offset: int) -> int:
        return self.text.count("\n", 0, offset) + 1

    def context(self, token: Token, width: int = 45) -> str:
        piece = self.text[max(0, token.start - width):token.end + width]
        return " ".join(piece.split())


def normalize(text: str) -> tuple[str, list[int]]:
    """Whitespace collapsed to single spaces, with the original offset of each character."""
    out, offsets, space = [], [], True
    for i, ch in enumerate(text):
        if ch.isspace():
            if not space:
                out.append(" ")
                offsets.append(i)
            space = True
        else:
            out.append(ch)
            offsets.append(i)
            space = False
    return "".join(out), offsets


def read_source(name: str, raw: str, patterns: list[dict]) -> Source:
    text = strip_comments(raw)
    masked, hidden = mask_patterns(mask_structure(text), patterns)
    norm, offsets = normalize(text)
    return Source(name, text, tokens_in(masked), hidden, norm, offsets)


def find_anchor(sources: list[Source], anchor: str, occurrence: int | None):
    """(source, start, end) of the anchor. It must occur once in the two files together, or
    the entry names which occurrence it means (1-based, in file order)."""
    want = " ".join(anchor.split())
    found = []
    for s in sources:
        at = s.norm.find(want)
        while at >= 0:
            found.append((s, s.offsets[at], s.offsets[at + len(want) - 1] + 1))
            at = s.norm.find(want, at + 1)
    if not found:
        raise ClaimError("anchor not found")
    if occurrence is None and len(found) > 1:
        raise ClaimError(f"anchor occurs {len(found)} times; set `occurrence`")
    if occurrence is not None and not 1 <= occurrence <= len(found):
        raise ClaimError(f"occurrence {occurrence} of {len(found)}")
    return found[(occurrence or 1) - 1]


# ---- sources and formats -------------------------------------------------------------------------

def kind_of(path: str) -> str:
    for prefix, kind in ROOTS:
        if path.startswith(prefix):
            return kind
    raise ClaimError(f"source outside the allowed roots: {path}")


def follow(value, key: list):
    for k in key:
        value = value[k]
    return value


def gather(value, parts: list[str]) -> list:
    """Every value under a /-separated path in which * stands for each item of a list or each
    value of a dict: "*/encounters/*/date" over the rows of a JSONL file."""
    if not parts:
        return [value]
    head, rest = parts[0], parts[1:]
    if head == "*":
        items = value.values() if isinstance(value, dict) else value
        return [x for item in items for x in gather(item, rest)]
    key = int(head) if isinstance(value, list) else head
    return gather(value[key], rest)


def holds(value, want) -> bool:
    """One `where` condition. `want` is a value to equal, or a dict of conditions that must all
    hold: in, not_in (lists), prefix, not_prefix (strings)."""
    if not isinstance(want, dict):
        return str(value) == str(want)
    checks = {"in": lambda w: value in w, "not_in": lambda w: value not in w,
              "prefix": lambda w: str(value).startswith(w),
              "not_prefix": lambda w: not str(value).startswith(w)}
    if set(want) - set(checks):
        raise ClaimError(f"unknown condition {sorted(set(want) - set(checks))}")
    return all(checks[op](w) for op, w in want.items())


def matches(row: dict, where: dict) -> bool:
    """Every `where` item holds; a key is a column or a /-separated path into the row."""
    try:
        return all(holds(follow(row, k.split("/")), v) for k, v in where.items())
    except (KeyError, IndexError, TypeError):
        return False


class Loader:
    """Reads source files under one root, once each."""

    def __init__(self, root: Path, bib_keys: set[str] | None = None):
        self.root, self.cache, self.bib_keys = root, {}, bib_keys

    def read(self, path: str):
        if path not in self.cache:
            p = self.root / path
            if p.suffix == ".json":
                self.cache[path] = json.loads(p.read_text())
            elif p.suffix == ".jsonl":
                self.cache[path] = [json.loads(x) for x in p.read_text().splitlines()
                                    if x.strip()]
            elif p.suffix == ".csv":
                with p.open(newline="") as f:
                    self.cache[path] = list(csv.DictReader(f))
            elif p.suffix == ".toml":
                self.cache[path] = tomllib.loads(p.read_text())
            elif p.suffix in (".py", ".md", ".txt", ".sql", ".ts"):
                self.cache[path] = p.read_text()  # read only through a `pattern`
            else:
                raise ClaimError(f"no reader for {path}")
        return self.cache[path]

    def labelled(self, path: str) -> bool:
        """An exploratory record is labelled when its run folder (runs/exploratory/<name>/, or
        the folder of the file inside it) holds a JSON file whose top-level `label` says what
        it is. A file in a subfolder (judgments/, ratings/) belongs to the run folder."""
        folder = (self.root / path).parent
        top = self.root / "runs" / "exploratory"
        while folder != top and top in folder.parents:
            for p in sorted(folder.glob("*.json")):
                data = json.loads(p.read_text())
                if isinstance(data, dict) and isinstance(data.get("label"), str) and data[
                        "label"]:
                    return True
            folder = folder.parent
        return False

    def resolve(self, source: dict) -> tuple[object, set[str]]:
        """The value of a source and the kinds of source it rests on."""
        if "expr" in source:
            values, kinds = {}, set()
            for name, arg in source["args"].items():
                values[name], k = self.resolve(arg)
                kinds |= k
            return evaluate(source["expr"], values), kinds
        if "cited" in source:
            if self.bib_keys is not None and source["cited"] not in self.bib_keys:
                raise ClaimError(f"cited key not in the bibliography: {source['cited']}")
            return source["value"], {"cited"}
        path = source["file"]
        kind = kind_of(path)
        if kind == "exploratory" and not self.labelled(path):
            raise ClaimError(f"exploratory record without a label: {path}")
        data = self.read(path)
        if "pattern" in source:  # a constant in code or prose: one regex group, found once
            found = re.findall(source["pattern"], data) if isinstance(data, str) else []
            if len(found) != 1 or not isinstance(found[0], str):
                raise ClaimError(f"pattern found {len(found)} times in {path}")
            return number(found[0]), {kind}
        if isinstance(data, str):
            raise ClaimError(f"{path} is text: give a `pattern`")
        if "at" in source:  # the rows are a list inside the file, not the file itself
            data = follow(data, source["at"])
        if "count" in source:
            return sum(matches(r, source["count"]) for r in data), {kind}
        if "collect" in source:
            rows = [r for r in data if matches(r, source["where"])] if "where" in source \
                else data
            return gather(rows, source["collect"].split("/")), {kind}
        if "where" in source:
            rows = [r for r in data if matches(r, source["where"])]
            if len(rows) != 1:
                raise ClaimError(f"{len(rows)} rows match {source['where']} in {path}")
            data = rows[0]
        return follow(data, source.get("key", [])), {kind}


def number(text: str):
    """The text as an int or a float if it is one, else the text."""
    for kind in (int, float):
        try:
            return kind(text)
        except ValueError:
            continue
    return text


def evaluate(expr: str, values: dict):
    tree = ast.parse(expr, mode="eval")
    for node in ast.walk(tree):
        if not isinstance(node, SAFE_NODES):
            raise ClaimError(f"expression not allowed: {expr}")
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name)
                                               and node.func.id in SAFE_CALLS):
            raise ClaimError(f"call not allowed: {expr}")
    return eval(compile(tree, "<claim>", "eval"), {"__builtins__": {}},  # noqa: S307
                {**SAFE_CALLS, **values})


def render(value, spec: str) -> str:
    """Format a value as the paper prints it. spec: [+][%]<decimals>[,] where + is an explicit
    sign, % multiplies by 100 and , groups thousands; `text` compares strings (dates, ids).
    Rounding is half away from zero on the decimal representation; zero has no sign."""
    if spec == "text":
        return str(value)
    m = re.fullmatch(r"(\+?)(%?)(\d)(,?)", spec)
    if not m or isinstance(value, bool) or not isinstance(value, int | float | str):
        raise ClaimError(f"cannot format {value!r} with {spec!r}")
    d = Decimal(repr(float(value)) if not isinstance(value, int) else str(value))
    if m.group(2):
        d *= 100
    d = d.quantize(Decimal(1).scaleb(-int(m.group(3))), rounding=ROUND_HALF_UP)
    if d == 0:
        d = abs(d)
    text = f"{d:,}" if m.group(4) else f"{d}"
    return f"+{text}" if m.group(1) and d > 0 else text


# ---- the manifest --------------------------------------------------------------------------------

def read_manifest(folder: Path) -> tuple[list[dict], list[dict]]:
    """(entries, ignore patterns). Entries come from every *.jsonl file, in name order. The
    patterns are `ignore.json` of the folder or, if it has none, of the folder above."""
    entries = []
    for p in sorted(folder.glob("*.jsonl")):
        for n, line in enumerate(p.read_text().splitlines(), 1):
            if line.strip():
                entries.append({**json.loads(line), "_where": f"{p.name}:{n}"})
    for ignore in (folder / "ignore.json", folder.parent / "ignore.json"):
        if ignore.exists():
            return entries, json.loads(ignore.read_text())
    return entries, []


def quoted(loader: Loader, spec: dict, number: str) -> bool:
    """A number inside a verbatim quotation of a record (a prompt, an answer, a label passage):
    `text` is a piece of the record that holds the number, and the record must hold `text`."""
    record, kinds = loader.resolve({k: v for k, v in spec.items() if k != "text"})
    if not isinstance(record, str) or "cited" in kinds:
        raise ClaimError("a quotation needs a text field of a record")
    piece = " ".join(spec["text"].split())
    plain = number.replace(",", "")
    return piece in " ".join(record.split()) and (number in piece or plain in piece)


def check_entry(entry: dict, sources: list[Source], loader: Loader, taken: dict) -> list[dict]:
    """The checked tokens of one entry. Raises ClaimError for a problem of the whole entry."""
    if entry.get("status") not in STATUSES:
        raise ClaimError(f"status must be one of {STATUSES}")
    source, start, end = find_anchor(sources, entry["anchor"], entry.get("occurrence"))
    inside = [t for t in source.tokens if start <= t.start and t.end <= end]
    if [t.text for t in inside] != [t["text"] for t in entry["tokens"]]:
        raise ClaimError(f"tokens in the anchor {[t.text for t in inside]} differ from the "
                         f"entry {[t['text'] for t in entry['tokens']]}")
    out = []
    for token, spec in zip(inside, entry["tokens"], strict=True):
        key = (source.name, token.start)
        if key in taken:
            raise ClaimError(f"token {token.text!r} is also covered by {taken[key]}")
        taken[key] = entry["id"]
        row = {"file": source.name, "line": source.line(token.start), "text": token.text,
               "id": entry["id"], "status": entry["status"], "auto": bool(spec.get("auto"))}
        if "ignore" in spec:
            row.update(result="ignored", kind=f"not a claim: {spec['ignore']}")
        elif "unsourced" in spec:
            row.update(result="unsourced", kind=f"no source: {spec['unsourced']}")
        elif "quoted" in spec:
            try:
                found = quoted(loader, spec["quoted"], token.text)
                row.update(result="ok" if found else "mismatch", kind="quoted record",
                           computed="the quotation is in the record" if found else
                           "the quotation is not in the record, or does not hold the number")
            except (ClaimError, KeyError, IndexError, TypeError, ValueError, OSError) as e:
                row.update(result="error", kind="error", detail=f"{type(e).__name__}: {e}")
        elif "source" not in spec:
            row.update(result="todo", kind="to map")
        else:
            try:
                value, kinds = loader.resolve(spec["source"])
                printed = render(value, spec["format"])
                kind = next(iter(kinds)) if len(kinds) == 1 else "derived: " + ", ".join(
                    sorted(kinds))
                result = "ok" if printed == token.text else "mismatch"
                if result == "ok" and entry["status"] == "UNREVIEWED":
                    result = "todo"  # a seeded entry that nobody has classified yet
                row.update(result=result, kind=kind, computed=printed)
            except (ClaimError, KeyError, IndexError, TypeError, ValueError, OSError) as e:
                row.update(result="error", kind="error", detail=f"{type(e).__name__}: {e}")
        out.append(row)
    return out


def check(sources: list[Source], entries: list[dict], loader: Loader) -> dict:
    taken, rows, problems = {}, [], []
    seen = Counter(e.get("id") for e in entries)
    for entry in entries:
        try:
            if seen[entry.get("id")] != 1 or not entry.get("id"):
                raise ClaimError("missing or repeated id")
            rows += check_entry(entry, sources, loader, taken)
        except (ClaimError, KeyError) as e:
            problems.append({"entry": entry.get("id"), "where": entry["_where"],
                             "problem": f"{type(e).__name__}: {e}"})
    unmapped = [{"file": s.name, "line": s.line(t.start), "text": t.text,
                 "context": s.context(t)}
                for s in sources for t in s.tokens if (s.name, t.start) not in taken]
    summary = {}
    for s in sources:
        mine = [r for r in rows if r["file"] == s.name]
        summary[s.name] = {
            "tokens": len(s.tokens),
            "hidden_by_ignore_patterns": dict(s.hidden),
            "mapped_ok_by_kind": dict(Counter(r["kind"] for r in mine if r["result"] == "ok")),
            "mapped_ok_seeded_by_value_search": sum(r["result"] == "ok" and r["auto"]
                                                    for r in mine),
            "to_map": sum(r["result"] == "todo" for r in mine),
            "not_a_claim": sum(r["result"] == "ignored" for r in mine),
            "mismatch": sum(r["result"] == "mismatch" for r in mine),
            "error": sum(r["result"] == "error" for r in mine),
            "unsourced": sum(r["result"] == "unsourced" for r in mine),
            "unmapped": sum(u["file"] == s.name for u in unmapped)}
    bad = ("mismatch", "error", "unsourced", "todo")
    failed = bool(problems or unmapped or any(r["result"] in bad for r in rows))
    return {"passed": not failed, "summary": summary, "entry_problems": problems,
            "failures": [r for r in rows if r["result"] in bad],
            "unmapped": unmapped, "rows": rows}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--tex-dir", default="paper")
    p.add_argument("--manifest", default="scripts/claims")
    p.add_argument("--unmapped", action="store_true", help="list every unmapped token")
    p.add_argument("--json-out")
    args = p.parse_args()
    entries, patterns = read_manifest(ROOT / args.manifest)
    tex = Path(args.tex_dir) if Path(args.tex_dir).is_absolute() else ROOT / args.tex_dir
    sources = [read_source(name, (tex / name).read_text(), patterns) for name in FILES]
    bib = tex / "references.bib"
    keys = set(re.findall(r"@\w+\{([^,\s]+),", bib.read_text())) if bib.exists() else None
    report = check(sources, entries, Loader(ROOT, keys))
    for name, s in report["summary"].items():
        print(f"== {name}: {s['tokens']} numbers; mapped {sum(s['mapped_ok_by_kind'].values())}"
              f" {s['mapped_ok_by_kind']}, of which seeded by value search "
              f"{s['mapped_ok_seeded_by_value_search']}; not a claim {s['not_a_claim']}; "
              f"mismatch {s['mismatch']}; error {s['error']}; no source {s['unsourced']}; "
              f"to map {s['to_map']}; unmapped {s['unmapped']}; hidden by ignore patterns "
              f"{s['hidden_by_ignore_patterns']}")
    for x in report["entry_problems"]:
        print(f"ENTRY {x['entry']} ({x['where']}): {x['problem']}")
    for r in report["failures"]:
        if r["result"] == "todo" and not args.unmapped:
            continue
        print(f"{r['result'].upper()} {r['file']}:{r['line']} {r['text']!r} [{r['id']}] "
              f"{r.get('computed', r.get('detail', r['kind']))}")
    if args.unmapped:
        for u in report["unmapped"]:
            print(f"UNMAPPED {u['file']}:{u['line']} {u['text']!r}  …{u['context']}…")
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, indent=1, ensure_ascii=False) + "\n")
    print("PASS" if report["passed"] else "FAIL")
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
