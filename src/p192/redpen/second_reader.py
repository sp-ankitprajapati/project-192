"""LLM second reader: a language model reads the report for the same seven questions as the
checklist, and every answer must point at evidence we can verify.

The checklist (checks.py) matches words, so it misses paraphrases ("the technician made a
mistake") and is fooled by negations ("other batches were not evaluated"). The second reader
asks a model to judge the meaning instead. Its output is never trusted as is:

- only the known check ids RP001 to RP007 are kept;
- a finding that something is wrong *in* a paragraph (RP001, RP004, RP006) must name that
  paragraph and quote it word for word; the quote is checked against the report text;
- a finding that something is *missing* (RP002, RP003, RP005, RP007) cites no paragraph;
- anything else is dropped and counted, so the evaluation shows how often the model strays.

Findings are suggestions for a qualified reviewer, labelled with their source, never a
quality decision (see decision 0009). Reports must be de-identified: they are sent to the
model provider. Two providers are supported (decision 0010): Anthropic, with the key in
P192_ANTHROPIC_API_KEY, and Google Gemini, with the key in P192_GEMINI_API_KEY. P192_PROVIDER
picks one; without it, whichever key is set is used, Anthropic first.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from p192.redpen.report import Report

API_URL = "https://api.anthropic.com/v1/messages"
DEFAULT_MODEL = "claude-haiku-4-5"
KEY_ENV = "P192_ANTHROPIC_API_KEY"
GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta"
GEMINI_URL = GEMINI_BASE + "/models/{model}:generateContent"
GEMINI_DEFAULT_MODEL = "gemini-flash-latest"  # Google's alias; pick_gemini_model() finds others
GEMINI_KEY_ENV = "P192_GEMINI_API_KEY"
PROVIDER_ENV = "P192_PROVIDER"
MODEL_ENV = "P192_MODEL"
_RETRY_WAITS_S = (20, 40, 60)  # free tiers allow few requests a minute
GEMINI_TIMEOUT_S = 300  # thinking models can take minutes on the free tier
PROMPT_VERSION = "2026-12-25.1"

# What each check asks, in words a model can apply. Kept in step with checks.py.
QUESTIONS: dict[str, str] = {
    "RP001": (
        "The report names human or personnel error (in any wording) as the root cause, without "
        "showing that equipment, materials, method and process causes were examined and ruled out."
    ),
    "RP002": (
        "The report does not show that other batches or products that could share the cause "
        "were actually assessed. Saying they were not assessed counts as not assessed."
    ),
    "RP003": (
        "The report has no written conclusion: no statement of what the investigation "
        "determined about cause, product impact or disposition."
    ),
    "RP004": (
        "Every corrective or preventive action is training, coaching, re-reading or awareness; "
        "none changes a procedure, record, equipment or process."
    ),
    "RP005": (
        "Corrective or preventive actions are recorded, but nothing says how or when their "
        "effectiveness will be checked."
    ),
    "RP006": (
        "After an out-of-specification (OOS) result, the original result is replaced, retested, "
        "re-analysed, averaged or invalidated without a documented assignable cause."
    ),
    "RP007": "The report records no corrective or preventive action at all.",
}
IN_PARAGRAPH = frozenset({"RP001", "RP004", "RP006"})  # must cite and quote a paragraph
MISSING = frozenset({"RP002", "RP003", "RP005", "RP007"})  # absence: no paragraph to cite

SYSTEM = (
    "You review de-identified pharmaceutical deviation and OOS investigation reports the way "
    "an FDA investigator would, for a qualified quality reviewer. You only answer the numbered "
    "questions given. You never invent text: every quote you give is copied exactly from the "
    "numbered paragraph you cite. Reply with JSON only."
)


@dataclass(frozen=True)
class Finding:
    check_id: str
    paragraph: int | None
    quote: str | None
    reason: str


@dataclass(frozen=True)
class SecondReading:
    doc_id: str
    model: str
    findings: tuple[Finding, ...]
    rejected: tuple[str, ...]  # why each dropped item was dropped

    @property
    def check_ids(self) -> frozenset[str]:
        return frozenset(f.check_id for f in self.findings)


def build_prompt(report: Report) -> str:
    lines = ["Report paragraphs, numbered, with their section:", ""]
    for p in report.paragraphs:
        lines.append(f"[P{p.number}] ({p.section or 'untitled'}) {p.text}")
    lines += ["", "Questions. Answer each one that applies to this report:"]
    for check_id, question in QUESTIONS.items():
        kind = "cite the paragraph" if check_id in IN_PARAGRAPH else "something is missing"
        lines.append(f"- {check_id} ({kind}): {question}")
    lines += [
        "",
        "Return a JSON array, empty if nothing applies. One object per issue found:",
        '{"check_id": "RP001", "paragraph": 4, "quote": "exact words from that paragraph", '
        '"reason": "one sentence"}',
        "For RP002, RP003, RP005 and RP007 use null for paragraph and quote.",
        "For RP001, RP004 and RP006 the quote must be copied exactly from the cited paragraph.",
    ]
    return "\n".join(lines)


Transport = Callable[[str, str, str], str]  # (system, user prompt, model) -> reply text


def anthropic_transport(system: str, prompt: str, model: str) -> str:
    key = os.environ.get(KEY_ENV)
    if not key:
        raise RuntimeError(f"Set {KEY_ENV} to use the second reader.")
    body = json.dumps(
        {
            "model": model,
            "max_tokens": 1500,
            "temperature": 0,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        }
    ).encode()
    request = urllib.request.Request(
        API_URL,
        data=body,
        headers={
            "x-api-key": key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=90) as response:
        reply = json.load(response)
    return "".join(block.get("text", "") for block in reply.get("content", []))


def gemini_text(reply: dict) -> str:
    """The text of a Gemini generateContent reply (thought parts skipped)."""
    candidates = reply.get("candidates") or []
    if not candidates:
        return ""
    parts = (candidates[0].get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts if not p.get("thought"))


def gemini_transport(system: str, prompt: str, model: str) -> str:
    key = os.environ.get(GEMINI_KEY_ENV)
    if not key:
        raise RuntimeError(f"Set {GEMINI_KEY_ENV} to use the second reader with Gemini.")
    body = json.dumps(
        {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json"},
        }
    ).encode()
    request = urllib.request.Request(
        GEMINI_URL.format(model=model),
        data=body,
        headers={"x-goog-api-key": key, "content-type": "application/json"},
    )
    for wait in (*_RETRY_WAITS_S, None):
        try:
            with urllib.request.urlopen(request, timeout=GEMINI_TIMEOUT_S) as response:
                return gemini_text(json.load(response))
        except TimeoutError as err:
            if wait is None:
                raise RuntimeError(f"Gemini {model}: no reply in {GEMINI_TIMEOUT_S} s") from err
            time.sleep(wait)
        except urllib.error.HTTPError as err:
            detail = err.read().decode("utf-8", "replace")[:500]
            daily = "per day" in detail.lower() or "PerDay" in detail
            if err.code not in (429, 503) or wait is None or daily:
                raise RuntimeError(f"Gemini {model}: HTTP {err.code}: {detail}") from err
            time.sleep(wait)
    raise AssertionError("unreachable")


_SKIP_MODEL_WORDS = ("tts", "image", "live", "audio", "embedding", "vision", "robotics")


def gemini_candidates(models: list[dict]) -> list[str]:
    """Flash text models that support generateContent, newest and full-size first."""
    names = []
    for m in models:
        name = str(m.get("name", "")).removeprefix("models/")
        if "generateContent" not in m.get("supportedGenerationMethods", []):
            continue
        if "flash" not in name or any(w in name for w in _SKIP_MODEL_WORDS):
            continue
        names.append(name)

    def key(name: str) -> tuple:
        version = tuple(int(x) for x in re.findall(r"\d+", name.split("-flash")[0]))
        return ("latest" not in name, "lite" in name, "preview" in name, [-v for v in version])

    return sorted(set(names), key=key)


def pick_gemini_model(log=print) -> str:
    """The first Gemini flash model this key can call, found by listing and trying them."""
    key = os.environ.get(GEMINI_KEY_ENV)
    if not key:
        raise RuntimeError(f"Set {GEMINI_KEY_ENV}.")
    request = urllib.request.Request(
        GEMINI_BASE + "/models?pageSize=1000", headers={"x-goog-api-key": key}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        models = json.load(response).get("models", [])
    candidates = gemini_candidates(models)
    log(f"flash models for this key: {', '.join(candidates) or 'none'}")
    for name in candidates:
        try:
            gemini_transport("Reply with an empty JSON array.", "[]", name)
        except RuntimeError as err:
            log(f"skip {name}: {str(err)[:160]}")
            continue
        log(f"using {name}")
        return name
    raise RuntimeError("no Gemini flash model answered with this key")


def provider() -> str:
    chosen = os.environ.get(PROVIDER_ENV, "").strip().lower()
    if chosen:
        if chosen not in ("anthropic", "gemini"):
            raise RuntimeError(f"{PROVIDER_ENV} must be anthropic or gemini, not {chosen!r}")
        return chosen
    if os.environ.get(KEY_ENV):
        return "anthropic"
    if os.environ.get(GEMINI_KEY_ENV):
        return "gemini"
    return "anthropic"


def default_model(name: str) -> str:
    return GEMINI_DEFAULT_MODEL if name == "gemini" else DEFAULT_MODEL


def transport_for(name: str) -> Transport:
    return gemini_transport if name == "gemini" else anthropic_transport


def cached(transport: Transport, cache_dir: Path) -> Transport:
    """Wrap a transport so the same prompt and model are only ever sent once."""

    def call(system: str, prompt: str, model: str) -> str:
        digest = hashlib.sha256(f"{PROMPT_VERSION}\n{model}\n{system}\n{prompt}".encode())
        path = cache_dir / f"{digest.hexdigest()[:24]}.txt"
        if path.exists():
            return path.read_text(encoding="utf-8")
        text = transport(system, prompt, model)
        cache_dir.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return text

    return call


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def parse_reply(text: str) -> list[dict]:
    """The JSON array in the reply, tolerating a code fence or words around it."""
    start, end = text.find("["), text.rfind("]")
    if start == -1 or end < start:
        raise ValueError("no JSON array in the model's reply")
    items = json.loads(text[start : end + 1])
    if not isinstance(items, list):
        raise ValueError("the reply is not a JSON array")
    return items


def validate(items: list, report: Report) -> tuple[list[Finding], list[str]]:
    """Keep only findings whose id is known and whose evidence checks out."""
    paragraphs = {p.number: p.text for p in report.paragraphs}
    kept: dict[str, Finding] = {}
    rejected: list[str] = []
    for item in items:
        if not isinstance(item, dict):
            rejected.append("not an object")
            continue
        check_id = str(item.get("check_id", "")).strip().upper()
        reason = str(item.get("reason", "")).strip()
        if check_id not in QUESTIONS:
            rejected.append(f"unknown check id {check_id!r}")
            continue
        if check_id in MISSING:
            kept.setdefault(check_id, Finding(check_id, None, None, reason))
            continue
        number, quote = item.get("paragraph"), item.get("quote")
        if not isinstance(number, int) or number not in paragraphs:
            rejected.append(f"{check_id}: cites no paragraph of the report")
            continue
        if not isinstance(quote, str) or len(_norm(quote)) < 4:
            rejected.append(f"{check_id}: no quote")
            continue
        if _norm(quote) not in _norm(paragraphs[number]):
            rejected.append(f"{check_id}: quote not found in paragraph {number}")
            continue
        kept.setdefault(check_id, Finding(check_id, number, quote.strip(), reason))
    return sorted(kept.values(), key=lambda f: f.check_id), rejected


def read(
    report: Report,
    transport: Transport | None = None,
    model: str | None = None,
) -> SecondReading:
    name = provider()
    transport = transport or transport_for(name)
    model = model or os.environ.get(MODEL_ENV) or default_model(name)
    text = transport(SYSTEM, build_prompt(report), model)
    try:
        items = parse_reply(text)
    except (ValueError, json.JSONDecodeError) as err:
        return SecondReading(report.doc_id, model, (), (f"unreadable reply: {err}",))
    findings, rejected = validate(items, report)
    return SecondReading(report.doc_id, model, tuple(findings), tuple(rejected))


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["pick-gemini-model"]:
        print(pick_gemini_model(log=lambda line: print(line, file=sys.stderr)))
    else:
        print("usage: python -m p192.redpen.second_reader pick-gemini-model", file=sys.stderr)
        sys.exit(2)
