# Security policy

## Supported versions

Only the latest release on `main` receives fixes. This is a development preview: do not use it on production hosts or to run untrusted code.

## Reporting a vulnerability

Please use GitHub's private vulnerability reporting: open the **Security** tab of this repository and choose **Report a vulnerability**. Do not open a public issue for a security problem. You should get an answer within a week.

## Scope and known limits

In scope: bypassing the approval (activating or running bytes that were not approved), forging or hiding journal events, escaping the R4 sandbox, the console accepting requests from another origin or host.

Known and documented limits, not vulnerabilities by themselves: the SQLite database and the local operator are trusted; receipts are not signed; the sandbox shares the kernel and uses a deny-list seccomp filter, without cgroup quotas; the console is loopback-only with a single ephemeral credential.
