"""Offline approval prototype. No command execution or deployment."""
from __future__ import annotations

import ast
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import sqlite3
import tarfile

LIMIT = 2_500_000
SHA = re.compile(r'[a-f0-9]{40}\Z')
ID = re.compile(r'[a-z][a-z0-9-]{1,39}\Z')
DIGEST = re.compile(r'[a-f0-9]{64}\Z')


class Refused(RuntimeError):
    pass


def verify_archive(raw: bytes) -> None:
    """Validate text source and Python syntax, never extract or run code."""
    if not isinstance(raw, bytes) or not 0 < len(raw) <= LIMIT:
        raise Refused('ARCHIVE_SIZE_INVALID')
    seen, python_files = set(), 0
    try:
        with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as archive:
            for i, member in enumerate(archive, 1):
                path = PurePosixPath(member.name)
                if (i > 1000 or not path.parts or path.parts[0] != 'app'
                        or member.name != str(path) or '\\' in member.name
                        or '..' in path.parts or str(path) in seen
                        or not (member.isfile() or member.isdir())
                        or not 0 <= member.size <= LIMIT):
                    raise Refused('ARCHIVE_MEMBER_REFUSED')
                seen.add(str(path))
                if member.isfile() and member.name.endswith(('.py', '.js', '.css', '.html')):
                    stream = archive.extractfile(member)
                    if stream is None:
                        raise Refused('ARCHIVE_MEMBER_REFUSED')
                    data = stream.read(LIMIT + 1)
                    if len(data) != member.size or b'\x00' in data:
                        raise Refused('STATIC_ASSET_INVALID')
                    decoded = data.decode('utf8')
                    if member.name.endswith('.py'):
                        ast.parse(decoded, filename=member.name)
                        python_files += 1
        if not python_files:
            raise Refused('PYTHON_SOURCE_MISSING')
    except (tarfile.TarError, UnicodeError, SyntaxError, OSError, ValueError) as exc:
        raise Refused('STATIC_TEST_FAILED') from exc


class ApprovalStore:
    """Local SQLite staging and exact-content decisions; no identity service."""

    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute('''CREATE TABLE IF NOT EXISTS requests (
            id TEXT PRIMARY KEY, project TEXT NOT NULL, revision TEXT NOT NULL,
            digest TEXT NOT NULL, payload BLOB NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')),
            UNIQUE(project, revision))''')

    def close(self):
        self.db.close()

    def stage(self, project, revision, raw):
        if (not isinstance(project, str) or not ID.fullmatch(project)
                or not isinstance(revision, str) or not SHA.fullmatch(revision)):
            raise Refused('INVALID_IDENTITY')
        verify_archive(raw)
        digest = hashlib.sha256(raw).hexdigest()
        ident = hashlib.sha256(f'{project}:{revision}:{digest}'.encode('ascii')).hexdigest()
        with self.db:
            self.db.execute('INSERT OR IGNORE INTO requests VALUES(?,?,?,?,?,?)',
                            (ident, project, revision, digest, raw, 'pending'))
            row = self.db.execute('SELECT id,digest,payload,status FROM requests WHERE project=? AND revision=?',
                                  (project, revision)).fetchone()
            if row is None or row[:3] != (ident, digest, raw):
                raise Refused('REVISION_CONTENT_CONFLICT')
        return {'id': ident, 'revision': revision, 'digest': digest, 'status': row[3]}

    def decide(self, ident, revision, digest, action):
        if (not isinstance(ident, str) or not DIGEST.fullmatch(ident)
                or not isinstance(revision, str) or not SHA.fullmatch(revision)
                or not isinstance(digest, str) or not DIGEST.fullmatch(digest)
                or action not in ('approve', 'reject')):
            raise Refused('DECISION_INVALID')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            row = self.db.execute('SELECT project,revision,digest,payload,status FROM requests WHERE id=?', (ident,)).fetchone()
            if row is None or row[1:3] != (revision, digest) or row[4] != 'pending':
                raise Refused('REQUEST_NOT_PENDING_OR_MISMATCH')
            expected = hashlib.sha256(f'{row[0]}:{revision}:{digest}'.encode('ascii')).hexdigest()
            if expected != ident or hashlib.sha256(row[3]).hexdigest() != digest:
                raise Refused('ARTIFACT_DRIFT')
            status = 'approved' if action == 'approve' else 'rejected'
            changed = self.db.execute('UPDATE requests SET status=? WHERE id=? AND status=?',
                                      (status, ident, 'pending'))
            if changed.rowcount != 1:
                raise Refused('REQUEST_NOT_PENDING_OR_MISMATCH')
        return status
