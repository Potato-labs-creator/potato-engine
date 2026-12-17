# Working rules

Read this file, `docs/STATE.md` and the relevant `docs/WORK` card before proposing any change. If a file cannot be read, say so.

## Roles
- **Owner:** decides goals and trade-offs, approves deployments of an exact revision, approves sensitive actions.
- **Assistant:** reads, plans, changes the repository through pull requests, runs tests, documents results and limits.
- **Deployment agent:** scans the repository, tests as non-root, waits for approval of the exact revision, runs bounded operations, writes receipts.

## Approval required
Data deletion, destructive operations, security changes (firewall, SSH, access, secrets), spending, privilege increases.

## Delivery
Pull request → tests → merge → scan → approval of the exact SHA → bounded execution → receipt → documentation.
A merge or an accepted request proves neither a test nor a deployment.

## Documentation
- Statuses: `planned`, `in_progress`, `implemented`, `tested`, `deployed`, `verified_runtime`.
- After each significant result, update the WORK card (status, evidence link, limit, next action) and `docs/STATE.md` if the overall situation changed.
- Durable decisions go to `docs/DECISIONS/`, incidents to `docs/INCIDENTS/`.
- Never write a secret anywhere in the repository.
