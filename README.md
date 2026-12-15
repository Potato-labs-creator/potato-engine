# Potato Engine • offline approval core

Bind a manual decision to the exact archive someone reviewed. This small Python
prototype stores the bytes in SQLite alongside a project, revision and SHA-256.
Approving a changed payload or deciding twice fails. A revision cannot silently
be reused for different content.

Run with Python 3.11+ from this directory. No packages or network required.

    python3 demo.py
    python3 -m unittest -v

The demo creates an in-memory archive and database, approves a synthetic request
and attempts a replay. Expected output is pending, approved, replay refused.

## Trust boundaries

The caller supplies the revision and protects the database and process.
There is no authentication or proof of Git origin. Static checks inspect selected
source types and parse Python syntax. Other file contents can remain unchecked.
Passing a check does not imply code is safe. Use process resource limits for
untrusted inputs. This library never installs or executes the submitted archive.

This is an experimental extract from Potato Engine. Redistribution rights and
license selection are under review.
