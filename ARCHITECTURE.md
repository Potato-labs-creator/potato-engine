# Potato Labs — architecture and operating model

## The problem

AI-assisted development can create and revise software quickly, but unrestricted production credentials, unreviewed deployment commands and conversational memory alone are fragile foundations. Potato Labs separates development, qualification, human decisions, execution, evidence and durable documentation.

## The loop

1. A human describes the goal and constraints. The assistant reads repository instructions, architecture decisions, current state and the project roadmap.
2. The assistant proposes or commits code and tests through Git. A reviewable revision becomes the source of truth.
3. Engine scans a specific revision, validates artifacts and prepares an immutable approval request. The scan does not authorize sensitive operations.
4. An authenticated operator reviews the precise revision and artifact digest in the full private system. Approval and execution are distinct events.
5. The execution layer checks the approved content again, performs the authorized operation and checks its result. Failures are retained as failures, not silently reported as deployments.
6. Receipts, decisions and project status inform the next development cycle. Git documentation allows a new assistant conversation to resume without relying on chat memory.

```mermaid
flowchart TD
 H[Human intent] --> A[AI development assistant]
 A --> G[Versioned Git source and tests]
 G --> Q[Engine qualification and staging]
 Q --> D{Human decision}
 D -->|Reject| R[Terminal refusal]
 D -->|Approve exact artifact| E[Controlled execution]
 E --> V[Verification and receipts]
 V --> M[Versioned state, decisions and roadmap]
 M --> A
```

## Ecosystem

| Component | Role in the existing lab | Distribution status |
|---|---|---|
| Engine | Scan, qualification, approval, controlled deployment and recovery | Local Git approval, release registry, loopback console; experimental execution candidate |
| Control | Administrative portal and service inventory | Read-only loopback dashboard (`dashboard.py`): host health, waiting decisions, active releases, journal |
| Roadmaps | Structured Markdown project status and compiled dashboard | Planned adaptation |
| Telemetry | Private operational observations | Generic collector planned; live data excluded |
| Publisher | Explicit export of selected versions | Planned generic adapter |
| Motion | AI-assisted audiovisual production | Minimal layer (`motion.py`): approved scene data → PNG frames → MP4 with ffmpeg if present, receipts and journal |
| Monitor | Time-series collection and reporting | Generic examples planned; personal data excluded |
| Economy | Reproducible simulation experiments | Planned, subject to component maturity |
| Installer / templates | Bootstrap and synthetic test applications | Planned review |

No public deployment, adoption or parity is claimed. The private laboratory's production credentials, host topology, identities, operational manifests, raw logs, personal data and third-party material without redistribution rights are outside the distribution.

## R4 execution boundary (qualified on Ubuntu 24.04)

A separate CLI verifies the active approved byte snapshot and durably reserves one execution before launching the fixed `app/main.py` entrypoint under Bubblewrap (read-only mounts, user/PID/network namespaces, no capabilities, cleared environment, supplementary seccomp restrictions, per-process limits). Registry and runtime receipts are distinct; a crash between reservation and receipt remains an unresolved claim, never replayed automatically. The real-kernel campaign passed on a disposable Ubuntu 24.04 amd64 machine as non-root: 4/4 component tests and 9/9 end-to-end tests. This is evidence for that platform only: the kernel is shared, the filter is not an allowlist and there is no cgroup quota. Do not use it for hostile workloads. See [README](README.md).

## Portable edition boundary

The current code provides static archive validation and local SQLite approval semantics, local Git revision ingestion and transactional activation of approved file bytes. The local adapter uses one write transaction to recheck the approval and expected active revision, store and reread the files, switch the active pointer and record a receipt. A separate verify command compares active files against the approved archive and manifest. This is a real local registry operation, not a Linux service deployment. Failed transactions preserve the previous active release. R3 adds transaction-coupled stage/decision/activation journal entries and failure records written after rollback when storage is available. The HTTP console and CLI share the same audited store. The web adapter is loopback-only with a per-process operator password, exact Host/Origin checks and CSRF token; it is not a production or multi-user access boundary. Security request rejections are not part of the domain journal, and prior events are not reconstructed. Receipts are unsigned and the database is a trusted boundary. The human running the command is trusted. The production implementation has stronger operator and runtime boundaries; those must be separately adapted and tested. Never connect this preview to production privileges. A public release requires a reviewed license, source and history audit, tests, installation instructions and an explicit publication decision.
