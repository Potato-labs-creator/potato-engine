# Human–AI workflow kit

This kit packages the working method behind Potato Labs: a human owner and an AI coding assistant build and operate a self-hosted server together, through version control, without giving the assistant unrestricted access to the machine. It is independent of any AI vendor and needs no service.

## The loop

1. **Conversation.** The owner states a goal, often from a phone. The assistant reads the repository before proposing anything.
2. **Repository as source of truth.** Code, decisions, incidents and the current state live in Git. A new conversation must be able to resume from the files alone, never from chat history.
3. **Pull requests and tests.** The assistant changes the repository through pull requests and runs the relevant tests. Merging is not deploying.
4. **Exact-revision approval.** A deployment agent on the server scans the repository, runs tests as a non-root user, and shows the exact commit SHA and archive digest. The owner approves that exact content; nothing else can be installed with that approval.
5. **Bounded execution and receipts.** The approved operation runs with limits, health checks and rollback, then writes a receipt (what ran, on which digest, outcome).
6. **Documentation feedback.** The assistant records the result, its evidence and its limits, then updates the state file with the next action.

Potato Engine in this repository is a portable, tested implementation of steps 4 and 5.

## Rules that make it work

- **Separate statuses.** Always distinguish planned, implemented, tested (where and how), deployed, and verified on the real host. A merged PR or an HTTP 202 proves neither a test nor a deployment.
- **Separate evidence.** Say whether a claim comes from a repository link, a local test, output pasted by the owner, or a direct check.
- **Never claim success without confirmation.** If a document or tool was not reachable, say so.
- **Explicit approval** for data deletion, destructive operations, security changes (firewall, SSH, access, secrets), spending and privilege increases. Everything else is autonomous, through PRs.
- **No secrets in Git, docs or conversations.** Secrets are entered by the owner on the host.
- **Immutable operations.** An operation plan that was submitted is never edited; a new one is created.
- **Short state file.** `docs/STATE.md` stays under 20,000 characters: resume point, status per project, last ten log entries. History moves to an archive.

## Layout

Copy [templates/](templates/) into a new repository:

| File | Purpose |
|---|---|
| `AGENTS.md` | Rules every assistant reads first |
| `docs/STATE.md` | Short resume point and status table |
| `docs/WORK/NN-project.md` | One roadmap card per project, milestone by milestone |
| `docs/DECISIONS/NNNN-title.md` | Architecture decision records |
| `docs/INCIDENTS/YYYY-MM-DD-title.md` | Diagnosis, resolution, prevention |

Check the structure with:

    python3 check_docs.py path/to/repository

It verifies that the required files exist, that `docs/STATE.md` stays under the size limit, and that every milestone marker in `docs/WORK` uses a known status. Tests: `python3 -m unittest -v test_check_docs`.
