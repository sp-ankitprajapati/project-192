# 0001: Cloud-only development environment

Date: 2026-11-06. Status: accepted.

## Decision

- All development happens in GitHub Codespaces from this repo's dev container. Laptops only run
  the editor window.
- Claude Code (VS Code extension and CLI) runs inside the codespace, signed in with a Claude
  subscription account.
- The repository is private. `main` changes only through pull requests with passing CI.
- No customer data in GitHub or Codespaces. Phase 0 uses public regulatory documents and synthetic
  examples only.

## Why

- Same environment every time, nothing to maintain locally, works from any machine.
- Pull requests plus CI give a reviewable record of every change Claude makes.
- Pharma customers will ask where their data lives; the honest answer must be "not here" until
  there is a contract and a separate secure environment.

## Revisit when

- The first plant shares real (even redacted) documents.
- Codespaces usage regularly exceeds the plan's included hours.
