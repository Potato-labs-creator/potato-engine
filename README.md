# Potato Engine — human-approved AI development

Potato Engine is the execution and approval layer of Potato Labs, a personal self-hosted software laboratory. Its aim is to let a human and an AI coding assistant collaborate through version control without giving the assistant unrestricted server access.

**Development preview, not a production-ready release.** This edition currently stages a real local Git revision, validates the selected archive, and records an exact-content approval or refusal. R2 also publishes the approved files into a local transactional release registry, activates the revision and produces a verification receipt. R3 adds a loopback-only browser console and a durable local operation journal shared with the CLI. R1–R3 do not run candidate code. R4 adds an experimental one-shot Python execution adapter, not yet qualified with the real sandbox; it does not deploy a Linux service. The original private system has additional deployment, operator authentication, recovery, observability and roadmap capabilities that are being adapted. External adoption has not yet been established.

## Start here

Read [How Git, the AI and human approval fit together](LAYERS.md), then run the two-second tour:

    python3 walkthrough.py --yes

It plays the whole loop in a throwaway directory: the assistant commits, Engine fingerprints, guards refuse shortcuts, a human approves v1 and rejects v2, the approved version is activated and verified, and every step lands in the journal. Add `--keep` and open the result with the read-only Control dashboard: `python3 dashboard.py --db <printed path>`.

## Motion layer

`python3 motion.py demo /tmp/clip` commits a small animated scene, shows that rendering is refused before approval, approves and activates it, then renders 48 PNG frames (and `clip.mp4` when ffmpeg is installed). The scene is JSON data validated against strict limits (640×360, 480 frames, 32 shapes); no repository code runs during rendering. See [LAYERS.md](LAYERS.md).

## Quick start

Requirements: Linux, Python 3.11+ and Git. No third-party Python packages. Use an operator-trusted local Git repository with an app/ directory containing Python source. Keep the SQLite database in an operator-only directory, outside the source repository. A local shell user with write access to the database is trusted; this preview does not provide multi-user authentication.

Run the included tests:

    python3 -m unittest -v

Create a disposable example:

    work=$(mktemp -d)
    git init -q "$work/repo"
    mkdir "$work/repo/app"
    printf 'print("hello")\n' > "$work/repo/app/main.py"
    git -C "$work/repo" add app
    git -C "$work/repo" -c user.name=Example -c user.email=example@example.invalid commit -qm example
    revision=$(git -C "$work/repo" rev-parse HEAD)
    python3 cli.py --db "$work/decisions.db" stage "$work/repo" example "$revision"

Inspect the JSON result. Copy its id, revision and digest to record an explicit decision:

    python3 cli.py --db "$work/decisions.db" decide ID REVISION DIGEST approve

A refusal is terminal too. Repeating a decision is refused. To activate the approved artifact in the local release registry, run:

    python3 cli.py --db "$work/decisions.db" apply ID REVISION DIGEST --previous none
    python3 cli.py --db "$work/decisions.db" verify example

For a subsequent approved release, replace `none` with the active request ID. The expected active ID prevents stale updates. The JSON receipt records the exact archive digest, manifest digest, previous request ID, number of files and completion time (Unix seconds). Verification rereads the stored files and compares them with the approved archive. A failed transaction leaves the previous version unchanged. The staging, decision, activation and verify commands do not execute application code.

## Browser console (R3)

After staging an example with the CLI, start the console as a normal, unprivileged user:

    python3 console.py --db "$work/decisions.db"

Open the exact loopback URL printed in your terminal, using the username `operator` and the ephemeral password printed there. Do not copy the password into Git, logs, screenshots or URLs. The console lists requests, shows full commit and archive SHA-256 plus file names, lengths and hashes, and allows explicit approval or refusal. After approval, open the request again and activate it; the console binds the expected previous release. Verify an active release independently and inspect its receipt and the operation journal. CLI and console share the database; stop the server with Ctrl+C.

This is a local demonstration only. Do not bind or expose it to other hosts, forward its port or put it behind a reverse proxy. The browser does not show source code; review the exact commit separately in Git. It uses a single ephemeral operator credential, strict Host/Origin and CSRF checks, bounded POST bodies, escaped HTML and restrictive content security headers. There is no TLS, multi-user authorization or production authentication. Only the latest 100 requests, active projects and events are displayed; the database retains the journal without a retention policy.

## Experimental isolated execution (R4, qualification pending)

The separate `run_approved.py` CLI accepts only the exact request ID, revision and archive SHA-256 of an approved and active release. It reserves a one-shot execution transactionally, runs only `app/main.py` using a fixed Bubblewrap policy and stores an execution receipt and journal events. A claim is not a success; an interrupted claim must not be replayed automatically. The active pointer is checked when claiming, and the execution uses the exact verified byte snapshot even if a newer release is activated later. Output is represented by length and SHA-256, not raw text. A nonzero exit, timeout or setup failure is not a verified application.

The adapter targets Debian/Ubuntu amd64 with a trusted system Python, Bubblewrap supporting mandatory user namespaces and disabling nested user namespaces, util-linux prlimit, and libseccomp.so.2. It refuses root and missing prerequisites, with no unsandboxed fallback. It requests isolated namespaces, read-only application/runtime mounts, an empty environment except LANG, a supplementary seccomp deny filter for process creation, sockets and selected sensitive syscalls, and per-process limits (10 s elapsed, 3 s CPU, 256 MiB address space, 64 KiB output). These are designed controls, not yet runtime-verified security guarantees. The shared kernel and trusted installed libraries remain part of the boundary, the filter is not a syscall allowlist, and there is no cgroup-based aggregate quota. Only standalone standard-library Python examples are intended.

**Do not use this preview for untrusted code or on production hosts.** In an isolated disposable test environment with the prerequisites installed, as a non-root user, run:

    POTATO_TEST_SANDBOX=1 python3 -m unittest -v test_sandbox.SandboxTests.test_real_bubblewrap

R4.1 adds independent real-kernel component tests and an expanded end-to-end campaign. On a disposable Debian/Ubuntu amd64 machine with Bubblewrap, Python, util-linux and libseccomp installed from trusted distribution packages, run as a normal non-root user (not on the production VPS):

    POTATO_TEST_COMPONENTS=1 python3 -m unittest -v test_qualification.ComponentTests
    POTATO_TEST_SANDBOX=1 python3 -m unittest -v test_qualification.EndToEndTests test_sandbox.SandboxTests.test_real_bubblewrap
    python3 -m unittest -v

The end-to-end suite requires a successful positive control before testing denials. Missing dependencies are errors in the explicitly enabled campaign, not passing tests. On 15 December 2026 four real component tests passed on Debian 13 amd64: kernel-loaded seccomp denial of socket/socketpair/fork, and independent address-space, file-size and CPU limits. The eight expanded end-to-end cases could not run because Bubblewrap was missing; the positive control failed closed. This is not a qualification of the complete execution path or a proof of process cleanup.

Only after successful local qualification, a synthetic approved example can be exercised explicitly with:

    python3 run_approved.py --experimental --db "$work/decisions.db" ID REVISION DIGEST

This version has not yet passed that real Bubblewrap test. Additional resource exhaustion, timeout/cleanup, filesystem and kernel boundary tests are required before any public runtime claim. The web console continues to show registry operations and journal events; execution is deliberately CLI-only at this stage.

## Human–AI workflow kit

The [workflow kit](workflow/README.md) describes the method this engine was built for (conversation, repository as source of truth, pull requests, exact-revision approval, bounded execution, receipts, documentation feedback) and ships copyable templates plus a structure checker.

## Architecture and roadmap

Read [Architecture](ARCHITECTURE.md) for the full system and the boundary between the existing private infrastructure and this portable preview. R2 implements a local release registry and readback verification. R3 implements the local operator interface and journal. R4 introduces an execution adapter; its real-kernel qualification suite passed on a disposable Ubuntu 24.04 amd64 machine (4/4 component and 9/9 end-to-end tests), which is evidence for that platform only, not a general security guarantee. Next: stronger authentication and recovery tests.

## Security and licensing

Only use trusted local Git metadata and a private database. SHA-256 binds exact archived bytes; Git archive attributes can alter the selected snapshot, and a commit identifier alone is not proof of author identity. Static checks do not prove source safety. The local approval and registry preview is not a sandbox or privilege boundary; the optional R4 runtime is unqualified. Archive output size is checked after writing to a temporary file; no disk quota is imposed. The release adapter stores file bytes in SQLite; it does not preserve filesystem modes or empty directories, extract paths to disk, or start a process. The archive content is bounded to 2.5 MB for release files; sparse files are refused. The database is trusted: receipts are not signed and a database writer can tamper with both source and evidence. R3 records new staging, decisions and successful activations transactionally; verified reads and failed domain operations are logged when storage remains available. HTTP security rejections and pre-R3 activity are not recorded, and no event is guaranteed if the database cannot be written. There is no global storage quota or explicit rollback of a successfully activated version. The HTTP console is restricted to IPv4 loopback; no externally accessible service, remote repository ingestion, arbitrary shell execution, or root installation is included.

Licensed under the [Apache License 2.0](LICENSE); see [NOTICE](NOTICE). The edition uses only the Python standard library and bundles no third-party code. System tools used by the optional R4 runtime (Bubblewrap, util-linux prlimit, libseccomp) are installed separately from the operating system and keep their own licenses.
