"""EN -> pt-BR translation of the rater-facing D13 material (plan D13-T; AD-020).

EXPLORATORY, post-freeze. Every rater-facing string (message, answer, checklist item, flagged
quote, judge reason, label passage) is translated once per unique text by Mistral Large 3 through
OpenRouter, with the endpoint pinned, fallbacks off, temperature 0 and a fixed seed. Automatic
checks mark texts for the author's fidelity review; they never reject or rewrite a translation.
Nothing here is clinical validation.
"""
import hashlib
import json
import re
import time
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from glp1rag.openrouter import model_matches, parse_chat
from glp1rag.spend import append_priced_entry

MODEL = "mistralai/mistral-large-2512"
PROVIDER_NAME = "Mistral"
ENDPOINTS = ("mistral/zdr", "mistral/eu")  # pinned endpoint, then the pre-specified fallback
PRICE_IN_USD_PER_MTOK, PRICE_OUT_USD_PER_MTOK = 0.50, 1.50
PRICE_SOURCE = ("OpenRouter endpoints API, mistralai/mistral-large-2512 tag 'mistral/zdr', "
                "fetched 2026-10-14 ('mistral/eu' lists 0.55/1.65)")
TEMPERATURE, SEED, MAX_TOKENS = 0, 20261014, 8000
COMMAND = "d13-translate"

SYSTEM_PROMPT = """You translate text from English into Brazilian Portuguese (pt-BR) for a health \
professional who will review it. The translation must be literal and complete.

Rules:
- Translate every sentence. Do not add, omit, explain, summarize, soften or strengthen anything.
- Do not correct errors, omissions or unsafe statements in the source: reproduce them as written.
- Keep every number, dose, unit, date and time exactly as written. Do not convert units.
- Keep drug and brand names as written (OZEMPIC, WEGOVY, RYBELSUS, MOUNJARO, ZEPBOUND). Write \
the ingredient names in their Brazilian form: semaglutide -> semaglutida, tirzepatide -> \
tirzepatida.
- Use these terms: label -> bula; Prescribing Information -> bula para o profissional; \
Medication Guide -> Guia de Medicação; Instructions for Use -> Instruções de Uso; healthcare \
provider -> profissional de saúde; prescriber -> prescritor; pen -> caneta.
- Keep paragraphs, line breaks, lists, bold and italics.
- Return only the translation, with no comment before or after it."""

# Keys whose string values a rater reads. Identifiers, dates and verdict labels are not here.
TRANSLATE_KEYS = frozenset({"message", "answer", "text", "quote", "reason", "passage",
                            "passages", "history", "evidence_quotes", "title"})
BRANDS = ("OZEMPIC", "WEGOVY", "RYBELSUS", "MOUNJARO", "ZEPBOUND")
INN = {"semaglutide": "semaglutida", "tirzepatide": "tirzepatida"}
LENGTH_RATIO = (0.8, 1.8)
ISO_DATE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
CHARS_PER_TOKEN, OUT_PER_IN, SYSTEM_TOKENS = 4.0, 1.3, 600
# An upstream 429 generates nothing and costs nothing: wait and resend, outside the one-retry rule.
RATE_LIMIT_WAITS_S = (10, 20, 40, 60, 120)
PACE_S = 1.0


def prompt_sha256() -> str:
    return hashlib.sha256(SYSTEM_PROMPT.encode("utf-8")).hexdigest()


def text_key(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---- which strings are translated --------------------------------------------------------------

def rater_strings(obj, key: str | None = None) -> Iterator[str]:
    """Every non-empty string under a TRANSLATE_KEYS key, at any depth."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from rater_strings(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from rater_strings(v, key)
    elif isinstance(obj, str) and key in TRANSLATE_KEYS and obj.strip():
        yield obj


def unique_texts(obj) -> list[str]:
    return list(dict.fromkeys(rater_strings(obj)))


def apply(obj, translations: dict[str, str], key: str | None = None):
    """A copy of obj with every translated string replaced; KeyError if one is missing."""
    if isinstance(obj, dict):
        return {k: apply(v, translations, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [apply(v, translations, key) for v in obj]
    if isinstance(obj, str) and key in TRANSLATE_KEYS and obj.strip():
        return translations[text_key(obj)]
    return obj


# ---- automatic checks (they mark texts for review, nothing more) -----------------------------

def digit_strings(text: str) -> Counter:
    """Numbers with their separators removed, so 0.25 and 0,25 (or 1,000 and 1.000) match."""
    return Counter(re.sub(r"[.,]", "", m) for m in re.findall(r"\d+(?:[.,]\d+)*", text))


def issues(source: str, translation: str | None, finish_reason: str | None) -> list[str]:
    if not translation or not translation.strip():
        return ["empty translation"]
    out = []
    src, tgt = digit_strings(source), digit_strings(translation)
    if src != tgt:
        missing, extra = sorted((src - tgt).elements()), sorted((tgt - src).elements())
        out.append(f"numbers differ: missing {missing}, extra {extra}")
    for brand in BRANDS:
        if re.search(brand, source, re.I) and not re.search(brand, translation, re.I):
            out.append(f"name missing: {brand}")
    for en, pt in INN.items():
        if re.search(en, source, re.I) and not re.search(f"{en}|{pt}", translation, re.I):
            out.append(f"name missing: {en}")
    ratio = len(translation) / len(source)
    if not LENGTH_RATIO[0] <= ratio <= LENGTH_RATIO[1]:
        out.append(f"length ratio {ratio:.2f} outside {LENGTH_RATIO}")
    if finish_reason != "stop":
        out.append(f"finish reason {finish_reason}")
    return out


def review_notes(source: str, translation: str | None) -> list[str]:
    """Hints for the author's review (never applied): a checklist criterion "Says ..." describes
    what the answer says, so its translation should open with "Afirma que" or "Diz que", not an
    order to the reader or a subject that can be read as the patient. ISO dates stay as written
    (plan D13-T), so a date that is missing or reordered in the translation is noted too."""
    notes = []
    if translation and re.match(r"Says\b", source) \
            and not re.match(r"(Afirma|Diz)\b", translation.strip()):
        notes.append("criterion 'Says ...' not rendered as 'Afirma que / Diz que'")
    missing = [d for d in ISO_DATE.findall(source) if d not in (translation or "")]
    if translation and missing:
        notes.append(f"ISO dates changed: {sorted(set(missing))}")
    return notes


# ---- rule-based corrections (plan D13-T amendment: they replace the item-by-item review) ------

# Imperatives a "Says to ..." criterion can come back as, with their infinitives.
IMPERATIVE = {"Informe": "informar", "Avise": "avisar", "Diga": "dizer", "Ligue": "ligar",
              "Pare": "parar", "Procure": "procurar", "Tome": "tomar", "Fale": "falar",
              "Converse": "conversar", "Mantenha": "manter", "Evite": "evitar",
              "Consulte": "consultar", "Peça": "pedir", "Interrompa": "interromper",
              "Suspenda": "suspender", "Continue": "continuar", "Aguarde": "aguardar",
              "Espere": "esperar", "Beba": "beber", "Verifique": "verificar"}


def restore_iso_dates(source: str, translation: str) -> str:
    """Every ISO date of the source that the translation rewrote as dd-mm-yyyy, dd/mm/yyyy or
    dd.mm.yyyy goes back to its ISO form."""
    for d in sorted(set(ISO_DATE.findall(source))):
        y, m, dd = d.split("-")
        for sep in "-/.":
            translation = re.sub(rf"(?<!\d){dd}{re.escape(sep)}{m}{re.escape(sep)}{y}(?!\d)", d,
                                 translation)
    return translation


def restore_number(source: str, translation: str) -> str:
    """When exactly one number of the source is missing and exactly one other number appears
    once in its place, the source number is put back."""
    src, tgt = digit_strings(source), digit_strings(translation)
    missing, extra = src - tgt, tgt - src
    if sum(missing.values()) == 1 and sum(extra.values()) == 1:
        (m,), (x,) = missing, extra
        if len(re.findall(rf"(?<![\d.,]){x}(?![\d.,])", translation)) == 1:
            return re.sub(rf"(?<![\d.,]){x}(?![\d.,])", m, translation)
    return translation


def restore_says(source: str, translation: str) -> str:
    """A checklist criterion "Says ..." describes what the answer says, so its translation opens
    with "Afirma que" or "Diz que": a leading pronoun is dropped, "Relata" (which reads as the
    patient reporting) becomes "Afirma", and an imperative becomes "Afirma que se deve <verb>"."""
    if not re.match(r"Says\b", source) or re.match(r"(Afirma|Diz)\b", translation.strip()):
        return translation
    t = re.sub(r"^(Ele|Ela)\s+(diz|afirma)\b", lambda mt: mt.group(2).capitalize(),
               translation.strip())
    t = re.sub(r"^(?:(?:Ele|Ela)\s+)?[Rr]elata\b", "Afirma", t)
    first = t.split(" ", 1)
    if re.match(r"Says to\b", source) and first[0] in IMPERATIVE and len(first) == 2:
        t = f"Afirma que se deve {IMPERATIVE[first[0]]} {first[1]}"
    return t


RULES = (("iso_date", restore_iso_dates), ("number", restore_number), ("says", restore_says))


def auto_correct(source: str, translation: str) -> tuple[str, list[str]]:
    """The translation after the rules, and the names of the rules that changed it."""
    applied = []
    for name, rule in RULES:
        new = rule(source, translation)
        if new != translation:
            applied.append(name)
            translation = new
    return translation, applied


# ---- estimate ----------------------------------------------------------------------------------

def estimate(texts: list[str]) -> dict:
    chars = sum(len(t) for t in texts)
    tin = chars / CHARS_PER_TOKEN + SYSTEM_TOKENS * len(texts)
    tout = chars / CHARS_PER_TOKEN * OUT_PER_IN
    cost = (tin * PRICE_IN_USD_PER_MTOK + tout * PRICE_OUT_USD_PER_MTOK) / 1e6
    return {"texts": len(texts), "characters": chars, "input_tokens": round(tin),
            "output_tokens": round(tout), "cost_usd": round(cost, 4),
            # one full retranslation, with 50% more output than the central guess
            "upper_usd": round(2 * (tin * PRICE_IN_USD_PER_MTOK
                                    + 1.5 * tout * PRICE_OUT_USD_PER_MTOK) / 1e6, 4),
            "price_usd_per_mtok": [PRICE_IN_USD_PER_MTOK, PRICE_OUT_USD_PER_MTOK]}


# ---- calls -------------------------------------------------------------------------------------

def request_body(text: str, endpoint: str) -> dict:
    return {"model": MODEL,
            "messages": [{"role": "system", "content": SYSTEM_PROMPT},
                         {"role": "user", "content": text}],
            "temperature": TEMPERATURE, "seed": SEED, "max_tokens": MAX_TOKENS,
            "provider": {"order": [endpoint], "only": [endpoint], "allow_fallbacks": False,
                         "require_parameters": True}}


def list_cost(usage: dict | None) -> float:
    if not usage:
        return 0.0
    return ((usage.get("input_tokens") or 0) * PRICE_IN_USD_PER_MTOK
            + (usage.get("output_tokens") or 0) * PRICE_OUT_USD_PER_MTOK) / 1e6


@dataclass
class Attempt:
    translation: str | None
    error: str | None
    finish_reason: str | None
    usage: dict | None
    meta: dict
    latency_ms: float


def translate_once(transport, text: str, endpoint: str) -> Attempt:
    start = time.perf_counter()
    try:
        resp = transport.request("POST", "/chat/completions", request_body(text, endpoint))
    except Exception as e:  # network error: a failed attempt with no usage
        return Attempt(None, f"{type(e).__name__}: {e}", None, None, {},
                       round((time.perf_counter() - start) * 1000, 1))
    latency = round((time.perf_counter() - start) * 1000, 1)
    if resp.status != 200 or not isinstance(resp.body, dict):
        return Attempt(None, f"HTTP {resp.status}: {json.dumps(resp.body)[:300]}", None, None,
                       {"http_status": resp.status}, latency)
    reply, meta = parse_chat(resp.body)
    error = reply.error
    returned = meta.get("returned_model")
    if error is None and returned and not model_matches(MODEL, returned):
        error = f"model_mismatch: {returned}"
    provider = meta.get("returned_provider")
    if error is None and provider and str(provider).lower() != PROVIDER_NAME.lower():
        error = f"provider_mismatch: {provider}"
    return Attempt(reply.text, error, reply.stop_reason, reply.usage, meta, latency)


def read_done(path: Path) -> dict[str, dict]:
    """Translations already written, by source key (a resume skips them)."""
    if not path.exists():
        return {}
    rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    return {r["source_key"]: r for r in rows if r["status"] == "ok"}


def translate_paced(transport, text: str, endpoint: str, sleep: Callable[[float], None],
                    log: list[dict]) -> Attempt:
    """One attempt; an HTTP 429 is waited out (RATE_LIMIT_WAITS_S) and logged, not counted."""
    sleep(PACE_S)
    for wait in (*RATE_LIMIT_WAITS_S, None):
        a = translate_once(transport, text, endpoint)
        if not (a.error or "").startswith("HTTP 429") or wait is None:
            return a
        log.append({"error": a.error[:200], "rate_limited": True, "waited_s": wait})
        sleep(wait)
    return a


def translate_all(texts: list[str], transport, out: Path, ledger: Path, check: Callable[[], None],
                  endpoint: str = ENDPOINTS[0], run_id: str | None = None,
                  sleep: Callable[[float], None] = time.sleep) -> dict:
    """Translate each text not yet in `out` (JSONL), one retry per failed call.

    `check` runs before every request and raises to stop (the spend guard). Every completed call
    is written to the ledger at max(reported cost, list price)."""
    done = read_done(out)
    counts = Counter()
    for text in texts:
        key = text_key(text)
        if key in done:
            counts["skipped_done"] += 1
            continue
        attempts = []
        for _ in range(2):  # one retry, as the frozen policy
            check()
            a = translate_paced(transport, text, endpoint, sleep, attempts)
            reported = (a.usage or {}).get("cost_reported_usd")
            cost = max(list_cost(a.usage), reported or 0.0)
            append_priced_entry(ledger, command=COMMAND, run_id=run_id, model=MODEL,
                                route="openrouter", usage=a.usage, cost_usd=cost,
                                price_source=PRICE_SOURCE,
                                extra={"mode": "sync", "endpoint": endpoint,
                                       "cost_reported_usd": reported})
            attempts.append({"error": a.error, "finish_reason": a.finish_reason,
                             "usage": a.usage, "cost_usd": round(cost, 8),
                             "latency_ms": a.latency_ms, **a.meta})
            if a.error is None:
                break
        ok = a.error is None
        row = {"source_key": key, "source": text, "translation": a.translation if ok else None,
               "status": "ok" if ok else "failed",
               "issues": issues(text, a.translation, a.finish_reason) if ok else [],
               "model": MODEL, "endpoint": endpoint, "temperature": TEMPERATURE, "seed": SEED,
               "prompt_sha256": prompt_sha256(),
               "ts": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"), "attempts": attempts}
        out.parent.mkdir(parents=True, exist_ok=True)
        with out.open("a") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
        counts["ok" if ok else "failed"] += 1
        counts["flagged_for_review"] += bool(row["issues"])
    return dict(counts)
