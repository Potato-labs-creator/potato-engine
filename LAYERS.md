# How Git, the AI and human approval fit together

Potato is built as a stack of small layers. Each layer does one job, trusts the layer below, and **never gains the right to approve**. That is what lets you keep adding capabilities without giving the AI more power.

Run the tour first, it takes two seconds:

    python3 walkthrough.py --yes          # add --execute on a machine with Bubblewrap, as non-root

## The three roles

| Role | Can do | Cannot do |
|---|---|---|
| **AI assistant** | Read the repository, write code and docs, commit, open pull requests, run tests | Approve, activate or run anything on the host |
| **Git** | Hold every version, with an exact identifier (commit SHA) | Decide what is installed |
| **Human operator** | Review an exact commit and its SHA-256 fingerprint, approve or reject it | Approve "whatever comes next": an approval names one fingerprint only |

The link between them is the **fingerprint**. Engine turns a commit into an archive and hashes it. The human approves that hash. Activation and execution recheck the hash. If the AI, or anyone, changes a single byte after approval, the hash no longer matches and the request is refused.

## The layers

```
 7  Journal & receipts   events, receipts, verification          audit.py, release.py
 6  Execution (optional) one-shot run in a sandbox               run_approved.py, sandbox.py
 5  Release              activate approved bytes, verify          release.py
 4  Human decision       approve / reject an exact fingerprint    cli.py, console.py
 3  Guards               refuse anything not approved or altered  core.py
 2  Staging              read a commit, check it, fingerprint it  git_source.py, core.py
 1  Git                  source of truth, written by the AI       any Git repository
 +  Control (read-only)  host health, waiting decisions, journal  dashboard.py
 +  Motion               render approved scene data to video      motion.py
 +  Workflow kit         rules and docs that let any AI resume    workflow/
```

Layers 1 to 5 are the core. Layer 6 is optional and only runs what layer 5 activated. The `+` layers sit on the side: they read, explain or organise, and need no new rights.

## Adding a layer

A new layer is welcome when it follows four rules. The tests in this repository check the first three for the existing layers.

1. **It goes through the decision.** Anything that changes the host consumes an approved, active release identified by request ID, commit and SHA-256. There is no side door.
2. **It reads with the least rights it needs.** The Control dashboard opens the database in SQLite read-only mode, so even a bug in it cannot approve anything (`test_layers.py`).
3. **It writes to the journal.** Successes and refusals are recorded, so the next conversation, human or AI, can see what really happened.
4. **It documents its status honestly.** Planned, implemented, tested, deployed and verified are different words. See the [workflow kit](workflow/README.md).

**Motion is a worked example of a new layer.** It renders a video from `app/scene.json`, a strict data format (shapes, colours, keyframes), so rendering runs no code from the repository. It only renders the active release, after `_verify` has rechecked approval and bytes; a tampered or unapproved scene is refused; each render writes its own receipt table and a `RENDERED` journal event. Try `python3 motion.py demo /tmp/clip`.

Other layers from the private laboratory planned for this edition follow the same pattern: a roadmap page compiled from Markdown, a telemetry collector, and a publisher that exports a selected version to a public repository.
