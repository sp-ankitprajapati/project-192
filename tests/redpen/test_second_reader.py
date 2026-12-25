import json
from pathlib import Path

from p192.redpen.evaluate import checklist_ids, load_cases, run, score
from p192.redpen.report import parse_report
from p192.redpen.second_reader import build_prompt, cached, parse_reply, read, validate

REPORT = parse_report(
    "## Root cause\nThe technician made a mistake when setting the timer.\n\n"
    "## CAPA\nThe technician was coached by his supervisor.\n",
    "DEV-T",
)


def fake(reply):
    calls = []

    def transport(system, prompt, model):
        calls.append(prompt)
        return reply if isinstance(reply, str) else json.dumps(reply)

    transport.calls = calls
    return transport


def test_prompt_numbers_paragraphs_and_lists_every_check():
    prompt = build_prompt(REPORT)
    assert "[P1] (root_cause) The technician made a mistake" in prompt
    for check_id in ("RP001", "RP004", "RP007"):
        assert check_id in prompt


def test_verified_quotes_are_kept():
    reply = [
        {"check_id": "RP001", "paragraph": 1, "quote": "made a  mistake", "reason": "r"},
        {"check_id": "rp004", "paragraph": 2, "quote": "coached by his supervisor", "reason": "r"},
        {"check_id": "RP005", "paragraph": None, "quote": None, "reason": "no check"},
    ]
    reading = read(REPORT, fake(reply), "m")
    assert reading.check_ids == {"RP001", "RP004", "RP005"}
    assert reading.rejected == ()


def test_invented_quotes_unknown_ids_and_missing_paragraphs_are_dropped():
    items = [
        {"check_id": "RP001", "paragraph": 1, "quote": "the operator was careless"},
        {"check_id": "RP006", "paragraph": 9, "quote": "retest"},
        {"check_id": "RP099", "paragraph": None},
        {"check_id": "RP004", "paragraph": 2},
        "text",
    ]
    findings, rejected = validate(items, REPORT)
    assert findings == []
    assert len(rejected) == 5
    assert any("quote not found" in r for r in rejected)


def test_reply_with_fence_parses_and_garbage_is_reported_not_raised():
    assert parse_reply('```json\n[{"check_id": "RP003"}]\n```') == [{"check_id": "RP003"}]
    reading = read(REPORT, fake("I cannot help with that."), "m")
    assert reading.findings == () and "unreadable reply" in reading.rejected[0]


def test_duplicate_findings_collapse_to_one():
    items = [{"check_id": "RP002"}, {"check_id": "RP002", "reason": "again"}]
    findings, _ = validate(items, REPORT)
    assert [f.check_id for f in findings] == ["RP002"]


def test_cache_sends_each_prompt_once(tmp_path: Path):
    transport = fake([])
    wrapped = cached(transport, tmp_path)
    read(REPORT, wrapped, "m")
    read(REPORT, wrapped, "m")
    assert len(transport.calls) == 1


def test_eval_labels_load_and_checklist_scores_are_stable():
    cases = load_cases()
    assert len(cases) == 16
    assert sum(len(c.expected) for c in cases) == 16
    systems, notes = run(cases, None)
    s = score(systems["checklist"])
    assert (s.tp, s.fp, s.fn) == (11, 4, 5)
    assert notes == []


def test_union_with_a_perfect_reader_reaches_full_recall():
    cases = load_cases()
    expected = {c.report.doc_id: c.expected for c in cases}

    class Perfect:
        def __call__(self, report):
            from p192.redpen.second_reader import Finding, SecondReading

            ids = expected[report.doc_id]
            return SecondReading(
                report.doc_id, "oracle", tuple(Finding(i, None, None, "") for i in ids), ()
            )

    systems, _ = run(cases, Perfect())
    assert score(systems["checklist + second reader"]).recall == 1.0
    assert checklist_ids(cases[0].report) == frozenset()


def test_cli_lines_show_only_new_suggestions_with_evidence():
    from p192.redpen.__main__ import second_reader_json, second_reader_lines
    from p192.redpen.checks import review
    from p192.redpen.second_reader import Finding, SecondReading

    flags = review(REPORT)
    reading = SecondReading(
        "DEV-T",
        "m",
        (Finding("RP001", 1, "made a mistake", "paraphrased human error"),),
        ("RP006: quote not found in paragraph 1",),
    )
    text = "\n".join(second_reader_lines(reading, flags))
    assert 'paragraph 1: "made a mistake"' in text and "1 model item(s) dropped" in text
    assert second_reader_json(reading, flags)["findings"][0]["checklist_agrees"] is False


def test_provider_follows_keys_and_override(monkeypatch):
    from p192.redpen import second_reader as sr

    for name in (sr.KEY_ENV, sr.GEMINI_KEY_ENV, sr.PROVIDER_ENV):
        monkeypatch.delenv(name, raising=False)
    assert sr.provider() == "anthropic"
    monkeypatch.setenv(sr.GEMINI_KEY_ENV, "g")
    assert sr.provider() == "gemini"
    assert sr.default_model("gemini") == "gemini-flash-latest"
    assert sr.transport_for("gemini") is sr.gemini_transport
    monkeypatch.setenv(sr.KEY_ENV, "a")
    assert sr.provider() == "anthropic"
    monkeypatch.setenv(sr.PROVIDER_ENV, "Gemini")
    assert sr.provider() == "gemini"


def test_gemini_reply_text_skips_thoughts():
    from p192.redpen.second_reader import gemini_text

    reply = {
        "candidates": [
            {"content": {"parts": [{"text": "thinking", "thought": True}, {"text": "[]"}]}}
        ]
    }
    assert gemini_text(reply) == "[]"
    assert gemini_text({}) == ""


def test_gemini_transport_sends_key_header_and_json_mode(monkeypatch):
    import io
    import urllib.request

    from p192.redpen import second_reader as sr

    seen = {}

    def fake_urlopen(request, timeout):
        seen["url"] = request.full_url
        seen["key"] = request.get_header("X-goog-api-key")
        seen["body"] = json.loads(request.data)
        reply = {"candidates": [{"content": {"parts": [{"text": '[{"check_id": "RP003"}]'}]}}]}
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setenv(sr.GEMINI_KEY_ENV, "secret")
    monkeypatch.setattr(urllib.request, "urlopen", fake_urlopen)
    text = sr.gemini_transport("sys", "prompt", "gemini-2.5-flash")
    assert text == '[{"check_id": "RP003"}]'
    assert seen["url"].endswith("/models/gemini-2.5-flash:generateContent")
    assert seen["key"] == "secret"
    assert seen["body"]["generationConfig"] == {
        "temperature": 0,
        "responseMimeType": "application/json",
    }


def test_gemini_candidates_prefer_newest_full_flash_text_models():
    from p192.redpen.second_reader import gemini_candidates

    gen = ["generateContent"]
    models = [
        {"name": "models/gemini-2.5-flash", "supportedGenerationMethods": gen},
        {"name": "models/gemini-3.6-flash", "supportedGenerationMethods": gen},
        {"name": "models/gemini-3.5-flash-lite", "supportedGenerationMethods": gen},
        {"name": "models/gemini-3.6-flash-tts", "supportedGenerationMethods": gen},
        {"name": "models/gemini-3.6-pro", "supportedGenerationMethods": gen},
        {"name": "models/gemini-flash-latest", "supportedGenerationMethods": gen},
        {"name": "models/text-embedding-9", "supportedGenerationMethods": ["embedContent"]},
    ]
    assert gemini_candidates(models) == [
        "gemini-flash-latest",
        "gemini-3.6-flash",
        "gemini-2.5-flash",
        "gemini-3.5-flash-lite",
    ]


def test_gemini_transport_retries_after_timeout(monkeypatch):
    import io
    import urllib.request

    from p192.redpen import second_reader as sr

    calls = []

    def flaky(request, timeout):
        calls.append(timeout)
        if len(calls) == 1:
            raise TimeoutError("slow")
        reply = {"candidates": [{"content": {"parts": [{"text": "[]"}]}}]}
        return io.BytesIO(json.dumps(reply).encode())

    monkeypatch.setenv(sr.GEMINI_KEY_ENV, "k")
    monkeypatch.setattr(urllib.request, "urlopen", flaky)
    monkeypatch.setattr(sr.time, "sleep", lambda s: None)
    assert sr.gemini_transport("s", "p", "m") == "[]"
    assert calls == [sr.GEMINI_TIMEOUT_S, sr.GEMINI_TIMEOUT_S]


def test_gemini_daily_quota_fails_fast(monkeypatch):
    import io
    import urllib.error
    import urllib.request

    import pytest

    from p192.redpen import second_reader as sr

    calls = []

    def quota(request, timeout):
        calls.append(1)
        body = io.BytesIO(b'{"message": "Generate content requests per day limit exceeded"}')
        raise urllib.error.HTTPError(request.full_url, 429, "Too Many Requests", {}, body)

    monkeypatch.setenv(sr.GEMINI_KEY_ENV, "k")
    monkeypatch.setattr(urllib.request, "urlopen", quota)
    monkeypatch.setattr(sr.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="per day"):
        sr.gemini_transport("s", "p", "m")
    assert calls == [1]
