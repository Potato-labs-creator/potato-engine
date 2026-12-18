# Changelog

Dates are real. Development started in a private self-hosted lab; that history is not published because it contains host-specific configuration and personal data. The public repository starts on 2026-12-17 with a fresh history.

## v0.1.0 — 2026-12-18

First tagged preview.

- README rewritten as an entry point: what Engine guarantees, a two-second tour, status and limits.
- Added CHANGELOG, CONTRIBUTING and SECURITY.
- Continuous tests on GitHub Actions (standard library only, no secrets).

## 2026-12-17 — public edition

- Repository made public under the Apache License 2.0.
- Real-kernel sandbox qualification passed on a disposable Ubuntu 24.04 amd64 machine as non-root: 4/4 component tests, 9/9 end-to-end tests (no network, read-only root and app, no extra processes, memory, CPU, output and wall-time limits, cleanup).
- `LAYERS.md` and `walkthrough.py`: how Git, the AI assistant and human approval fit together, played end to end.
- `dashboard.py`: read-only Control layer (host health, waiting decisions, active releases, journal), SQLite opened read-only.
- `motion.py`: Motion layer rendering approved scene data (JSON, never code) to PNG frames and MP4.
- `workflow/`: the human–AI working method, copyable templates and a structure checker.

## 2026-12-15 — portable edition R1 to R4 (private review)

- R1: local Git revision staging, archive validation, exact-content approval or refusal.
- R2: transactional release registry, activation bound to the expected previous version, verification receipts.
- R3: loopback-only operator console with ephemeral credentials, Host/Origin/CSRF checks, shared operation journal.
- R4: one-shot execution of an approved release under Bubblewrap, prlimit and a seccomp filter.
- First four files exported to a private review branch through a one-shot, human-approved publisher with a short-lived write token.

## 2026-12-13 — open-source preparation

- Audit of the Engine sources for secrets and host-specific data; decision to publish a rewritten edition rather than the production repository.

## 2026-10-23 to 2026-12 — private lab

- 2026-10-11: lab repository created; an AI assistant develops and documents the lab, driven from a phone.
- 2026-10-23: first autonomous Engine: scans the repository, runs tests as non-root, waits for approval of the exact commit, runs bounded root operations with health checks and rollback.
- Since then: self-update through its own approval queue, per-project operations, roadmaps compiled from Markdown, recovery, and day-to-day use to deploy the lab's own applications.
