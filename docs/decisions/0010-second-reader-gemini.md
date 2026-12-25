# 0010: Gemini as a second provider for the second reader

Date: 2026-12-25. Status: accepted.

## Context

Decision 0009 sends reports to Anthropic's API. The owner has no API credit yet, and the
evaluation set is 16 synthetic reports, so a free tier is enough to measure the second reader.

## Decision

`second_reader.py` also calls Google's Gemini API (`generateContent`, standard library only),
with the key in `P192_GEMINI_API_KEY` (GitHub secret `GEMINI_API_KEY`), default model
`gemini-2.5-flash`, temperature 0 and JSON output mode. `P192_PROVIDER` (`anthropic` or
`gemini`) picks the provider; without it, whichever key is set is used, Anthropic first. On
HTTP 429 or 503 the call waits 20, 40 and 60 seconds before giving up, because free tiers
allow few requests a minute. Validation, caching and scoring are unchanged and identical for
both providers.

Update, same day: the free tier allowed 20 requests a day for `gemini-flash-latest`
(then `gemini-3.8-flash`), which the first runs used up. The eval workflow now defaults to
`gemini-flash-lite-latest`, whose free daily quota is separate and larger, and a daily-quota
429 fails at once instead of being retried.

## Consequences

- Results name the model that produced them, so scores from different providers are never mixed.
- Google's free tier may use submitted prompts to improve its products. Only synthetic eval
  reports go to it; real plant reports never do (CLAUDE.md), and a paid tier or a provider
  under a data agreement is required before any customer data is involved.
