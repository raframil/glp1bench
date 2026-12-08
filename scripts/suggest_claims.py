"""Seeds the claims manifest of scripts/check_claims.py by value search (no API calls).

For every number that no manifest entry covers yet, it writes an entry with an anchor (a
verbatim piece of the LaTeX source that is unique in the two files, or its occurrence number)
and, where it can, a source:
  - the candidate files of a number are the JSON files named in the `%% Source` comments
    next to it: the comment after its paragraph and the comment before it;
  - an "estimate [lower, upper]" triple is mapped when a node of those files has an estimate
    and an interval that print as the three numbers ("auto": "interval"). If several nodes do
    (the same contrast kept in two reports), the first is taken, a frozen run before the
    others and then in the order of the comment, and `n_nodes` says how many there were;
  - a number with a decimal point or a sign is mapped when exactly one value of those files
    prints as it does ("auto": "unique"). A whole number is never mapped this way: on the
    submitted text "60 questions" matched a mean of 0.60 read as a percentage;
  - a number with several matching values gets a `proposal`, not a source, when one of them
    fits the text around it better than every other. A spot check on the submitted text found
    such guesses wrong about half of the time (the value coincides, the key is another
    quantity), so the checker does not count them. A candidate scores 2 for each part of its key
    that the table row or the sentence names (L00, L10_minus_L00 for "L10$-$L00") and 1 for
    each neighbour that has a matching value whose key differs from its own in exactly one
    place, as the cells of a table row or column do. The best score must be at least 2 and
    must be the only best; between equal candidates a frozen run is preferred;
  - anything else is left without a source, with up to five candidates listed for a person.
A seeded source is a proposal: it says that a file named by the paragraph holds exactly one
matching value, not that a person confirmed the mapping. The checker counts seeded sources
separately. The status of an entry follows its sources: a frozen run is PRE-SPECIFIED, an
exploratory record takes POST-HOC or POST-FREEZE from its own label, data and configuration
are INPUT; an entry with no resolved source is UNREVIEWED, which the checker fails.

Usage:
    .venv/bin/python scripts/suggest_claims.py --tex-dir <dir> --manifest <folder> \
        --out <folder>/seed.jsonl
"""
import argparse
import bisect
import json
import re
from pathlib import Path

from check_claims import (
    FILES,
    ROOT,
    ClaimError,
    Loader,
    Source,
    Token,
    find_anchor,
    kind_of,
    read_manifest,
    read_source,
    render,
)

PATH = re.compile(r"(?:runs|data|config)/[\w./*-]*[\w*]")
INTERVAL_KEYS = ("ci95", "ci95_trajectory_bootstrap")
GAP, GROUP, PAD, MAX_BYTES = 40, 8, 30, 3_000_000
RANK = ("POST-FREEZE", "POST-HOC", "PRE-SPECIFIED", "INPUT")


def formats(text: str) -> list[str]:
    """The formats under which a value could print as this token."""
    if text[0] in "+-":
        return [f"+{len(text.split('.')[1])}"] if "." in text else ["+0"]
    if "," in text:
        return ["0,"]
    if "." in text:
        d = len(text.split(".")[1])
        return [str(d), f"+{d}"] if float(text) == 0 else [str(d)] + (["%1"] if d == 1 else [])
    return ["0", "%0"]


def leaves(value, key=()):
    """(key path, number) for every numeric leaf, and (key path, node) for every dict."""
    if isinstance(value, dict):
        yield key, value
        for k, v in value.items():
            yield from leaves(v, (*key, k))
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from leaves(v, (*key, i))
    elif isinstance(value, int | float) and not isinstance(value, bool):
        yield key, value


def comment_groups(raw: str) -> list[tuple[int, int, list[str]]]:
    """(start, end, paths) of each run of comment lines that names at least one path."""
    out, offset, run = [], 0, None
    for line in raw.splitlines(keepends=True):
        if line.lstrip().startswith("%"):
            run = [offset, offset + len(line), line] if run is None else [
                run[0], offset + len(line), run[2] + line]
        elif run is not None:
            out.append(run)
            run = None
        offset += len(line)
    if run is not None:
        out.append(run)
    joined = [(s, e, PATH.findall(re.sub(r"\n\s*%+\s?", "", text))) for s, e, text in out]
    return [(s, e, paths) for s, e, paths in joined if paths]


def expand(paths: list[str], root: Path) -> list[str]:
    """JSON files behind the paths of a comment: a file, a glob, or every JSON of a folder."""
    out = []
    for path in paths:
        p = root / path
        found = [p] if p.is_file() else sorted(p.glob("*.json")) if p.is_dir() else sorted(
            root.glob(path)) if "*" in path else sorted(root.glob(path + "*"))
        for f in found:
            for g in ([f] if f.is_file() else sorted(f.glob("*.json"))):
                rel = str(g.relative_to(root))
                if g.suffix == ".json" and g.stat().st_size <= MAX_BYTES and rel not in out:
                    out.append(rel)
    return out


def candidates_for(offset: int, groups: list, root: Path) -> list[str]:
    """The files of the comment after the number and of the comment before it. A paragraph
    names its sources after its text; a table or a section often names them before."""
    after = next((g for g in groups if g[0] >= offset), None)
    before = next((g for g in reversed(groups) if g[1] <= offset), None)
    out = []
    for g in (after, before):
        out += [f for f in (expand(g[2], root) if g else []) if f not in out]
    return out


def single_matches(token: Token, files: list[str], loader: Loader) -> list[dict]:
    out = []
    for path in files:
        for key, value in leaves(loader.read(path)):
            if isinstance(value, dict):
                continue
            for spec in formats(token.text):
                if render(value, spec) == token.text:
                    out.append({"source": {"file": path, "key": list(key)}, "format": spec})
                    break
    return out


def interval_matches(triple: list[Token], files: list[str], loader: Loader) -> list[list[dict]]:
    out = []
    for path in files:
        for key, node in leaves(loader.read(path)):
            ci = next((k for k in INTERVAL_KEYS if isinstance(node, dict) and k in node), None)
            if ci is None or "estimate" not in node or not isinstance(node[ci], list):
                continue
            values = [node["estimate"], *node[ci][:2]]
            keys = [[*key, "estimate"], [*key, ci, 0], [*key, ci, 1]]
            try:
                same = all(_prints(v, t.text) for v, t in zip(values, triple, strict=True))
            except (ClaimError, ValueError, TypeError):
                same = False
            if same:
                out.append([{"source": {"file": path, "key": k}, "format": _spec(t.text)}
                            for k, t in zip(keys, triple, strict=True)])
    return out


def _spec(text: str) -> str:
    """The format of one number of an interval: signed if it is printed with a sign."""
    decimals = len(text.split(".")[1]) if "." in text else 0
    if text[0] in "+-":
        return f"+{decimals}"
    return formats(text)[-1] if float(text) == 0 else formats(text)[0]


def _prints(value, text: str) -> bool:
    return any(render(value, spec) == text for spec in formats(text))


def is_interval(source: Source, a: Token, b: Token, c: Token) -> bool:
    return bool(re.fullmatch(r"\$?\s*\[\s*\$?", source.text[a.end:b.start])
                and re.fullmatch(r"\$?\s*,\s*\$?", source.text[b.end:c.start]))


def groups_of(source: Source, tokens: list[Token]) -> list[list[Token]]:
    """Runs of neighbouring uncovered tokens: at most GROUP tokens, gaps under GAP characters,
    no paragraph break and no other token in between."""
    index = {t.start: i for i, t in enumerate(source.tokens)}
    out = []
    for t in tokens:
        last = out[-1][-1] if out else None
        if (last is not None and len(out[-1]) < GROUP and t.start - last.end < GAP
                and index[t.start] == index[last.start] + 1
                and "\n\n" not in source.text[last.end:t.start]):
            out[-1].append(t)
        else:
            out.append([t])
    return out


def anchor_for(source: Source, sources: list[Source], group: list[Token]) -> dict:
    """The shortest unique anchor around the group that touches no other token; if none is
    unique, the widest one with its occurrence number."""
    i, j = source.tokens.index(group[0]), source.tokens.index(group[-1])
    low = source.tokens[i - 1].end if i else 0
    high = source.tokens[j + 1].start if j + 1 < len(source.tokens) else len(source.text)
    anchor = ""
    for pad in (PAD, 2 * PAD, 4 * PAD):
        start, end = max(low, group[0].start - pad), min(high, group[-1].end + pad)
        a = bisect.bisect_left(source.offsets, start)
        b = bisect.bisect_right(source.offsets, end - 1)
        first = bisect.bisect_left(source.offsets, group[0].start)
        last = bisect.bisect_right(source.offsets, group[-1].end - 1)
        left, right = source.norm[a:first], source.norm[last:b]
        # the context starts and ends at a word boundary; the group itself is never cut
        if a > 0 and source.norm[a - 1] != " ":
            left = left[left.index(" ") + 1:] if " " in left else ""
        if b < len(source.norm) and source.norm[b] != " ":
            right = right[:right.rindex(" ")] if " " in right else ""
        anchor = (left + source.norm[first:last] + right).strip()
        try:
            find_anchor(sources, anchor, None)
            return {"anchor": anchor}
        except ClaimError:
            continue
    want, n = " ".join(anchor.split()), 0
    for s in sources:
        at = s.norm.find(want)
        while at >= 0:
            n += 1
            if s is source and s.offsets[at] <= group[0].start <= s.offsets[at + len(want) - 1]:
                return {"anchor": anchor, "occurrence": n}
            at = s.norm.find(want, at + 1)
    raise ClaimError(f"no anchor for {group[0].text!r} at {source.name}:{group[0].start}")


def path_of(match: dict) -> tuple:
    return (match["source"]["file"], *match["source"]["key"])


def aligned(a: tuple, b: tuple) -> bool:
    """Two keys of the same shape that differ in exactly one place (file or key part)."""
    return len(a) == len(b) and sum(x != y for x, y in zip(a, b, strict=True)) == 1


def context_words(source: Source, token: Token) -> set[str]:
    """The words of the table row or sentence around a token, with "A$-$B" read as
    "A_minus_B" so that the name of a contrast can be recognized."""
    before = source.text[max(0, token.start - 160):token.start]
    after = source.text[token.end:token.end + 60]
    for cut in ("\\\\", "\n\n"):
        before, after = before.rsplit(cut, 1)[-1], after.split(cut, 1)[0]
    text = (before + " " + after).replace("$-$", "_minus_").replace("$", " ")
    return set(re.findall(r"[A-Za-z][\w.-]*", text))


def by_context(found: list[list[dict]], k: int, words: set[str]) -> dict | None:
    """The candidate of token k that fits the text best, if it is the only best one (a frozen
    run breaks a tie): 2 for each key part that the text names, 1 for each neighbour with a
    matching value whose key differs in exactly one place; at least 2 in all."""
    def score(match: dict) -> int:
        named = sum(isinstance(part, str) and len(part) >= 3 and part in words
                    for part in match["source"]["key"])
        support = sum(any(aligned(path_of(match), path_of(other)) for other in others)
                      for j, others in enumerate(found) if j != k)
        return 2 * named + support
    scored = sorted(((score(m), kind_of(m["source"]["file"]) == "frozen", i)
                     for i, m in enumerate(found[k])), reverse=True)
    if not scored or scored[0][0] < 2:
        return None
    if len(scored) > 1 and scored[0][:2] == scored[1][:2]:
        return None
    return found[k][scored[0][2]]


def unique_enough(text: str) -> bool:
    """A lone match is trusted for a signed or decimal number, never for a whole number."""
    return "." in text or text[0] in "+-"


def status_of(specs: list[dict], loader: Loader) -> str:
    found = set()
    for spec in specs:
        if "source" not in spec:
            continue
        path = spec["source"]["file"]
        kind = kind_of(path)
        if kind == "frozen":
            found.add("PRE-SPECIFIED")
        elif kind == "exploratory":
            label = " ".join(str(json.loads(p.read_text()).get("label", "")) for p in sorted(
                (loader.root / path).parent.glob("*.json"))
                if isinstance(json.loads(p.read_text()), dict)).lower()
            found.add("POST-FREEZE" if "post-freeze" in label else "POST-HOC")
        else:
            found.add("INPUT")
    return next((s for s in RANK if s in found), "UNREVIEWED")


def seed(sources: list[Source], raws: dict[str, str], covered: set, loader: Loader,
         used_ids: set[str] | None = None) -> list:
    """`used_ids`: ids already in the manifest; a new entry never repeats one of them."""
    entries, used = [], set(used_ids or ())
    for source in sources:
        comments = comment_groups(raws[source.name])
        free = [t for t in source.tokens if (source.name, t.start) not in covered]
        for n, group in enumerate(groups_of(source, free), 1):
            files = candidates_for(group[0].start, comments, loader.root)
            specs, found, k = [], [], 0
            while k < len(group):
                triple = group[k:k + 3]
                hits = interval_matches(triple, files, loader) if len(triple) == 3 and \
                    is_interval(source, *triple) else []
                if hits:
                    hits.sort(key=lambda h: kind_of(h[0]["source"]["file"]) != "frozen")
                    more = {"n_nodes": len(hits)} if len(hits) > 1 else {}
                    specs += [{"text": t.text, **h, "auto": "interval", **more}
                              for t, h in zip(triple, hits[0], strict=True)]
                    found += [[h] for h in hits[0]]
                    k += 3
                    continue
                t = group[k]
                matches = single_matches(t, files, loader)
                found.append(matches)
                if len(matches) == 1 and unique_enough(t.text):
                    specs.append({"text": t.text, **matches[0], "auto": "unique"})
                else:
                    specs.append({"text": t.text})
                k += 1
            for k, spec in enumerate(specs):
                if "source" in spec:
                    continue
                best = by_context(found, k, context_words(source, group[k])) if len(
                    found[k]) > 1 else None
                if best is not None:
                    spec.update(proposal=best)
                spec.update(candidates=[
                    f"{c['source']['file']}:{'/'.join(map(str, c['source']['key']))}"
                    for c in found[k][:5]], n_candidates=len(found[k]))
            entry_id = f"{source.name.split('.')[0]}-{source.line(group[0].start)}-{n}"
            while entry_id in used:  # a later seed of an edited text can land on an old id
                entry_id += "b"
            used.add(entry_id)
            entries.append({"id": entry_id,
                            **anchor_for(source, sources, group),
                            "status": status_of(specs, loader), "tokens": specs})
    return entries


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--tex-dir", default="paper")
    p.add_argument("--manifest", default="scripts/claims")
    p.add_argument("--out", required=True)
    args = p.parse_args()
    folder = ROOT / args.manifest
    entries, patterns = read_manifest(folder)
    tex = Path(args.tex_dir) if Path(args.tex_dir).is_absolute() else ROOT / args.tex_dir
    raws = {name: (tex / name).read_text() for name in FILES}
    sources = [read_source(name, raws[name], patterns) for name in FILES]
    covered = set()
    for e in entries:
        try:
            s, start, end = find_anchor(sources, e["anchor"], e.get("occurrence"))
            covered |= {(s.name, t.start) for t in s.tokens if start <= t.start and t.end <= end}
        except ClaimError:
            pass
    new = seed(sources, raws, covered, Loader(ROOT), {e["id"] for e in entries})
    out = Path(args.out) if Path(args.out).is_absolute() else ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in new))
    tokens = [t for e in new for t in e["tokens"]]
    print(f"{len(new)} entries, {len(tokens)} numbers: "
          f"{sum(t.get('auto') == 'interval' for t in tokens)} by interval, "
          f"{sum(t.get('auto') == 'unique' for t in tokens)} by a unique value, "
          f"{sum('source' not in t for t in tokens)} left to a person "
          f"({sum('proposal' in t for t in tokens)} of them with a proposal)")


if __name__ == "__main__":
    main()
