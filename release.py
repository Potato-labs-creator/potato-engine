"""Transactional local release adapter. Candidate files are data, never code."""
import hashlib
import io
import json
import tarfile
import time
from core import ApprovalStore, DIGEST, ID, LIMIT, SHA, Refused, verify_archive


def digest_of(data):
    return hashlib.sha256(data).hexdigest()


def files_of(raw):
    verify_archive(raw)
    files, total = {}, 0
    with tarfile.open(fileobj=io.BytesIO(raw), mode='r:') as archive:
        for member in archive:
            if member.isfile():
                total += member.size
                if total > LIMIT or member.issparse():
                    raise Refused('RELEASE_SIZE_OR_TYPE_REFUSED')
                content = archive.extractfile(member).read()
                if len(content) != member.size:
                    raise Refused('FILE_LENGTH_MISMATCH')
                files[member.name] = content
    return files


def manifest_digest(files):
    manifest = [[name, len(data), digest_of(data)]
                for name, data in sorted(files.items())]
    return digest_of(json.dumps(manifest, ensure_ascii=True,
                                separators=(',', ':')).encode('ascii'))


def valid(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


class ReleaseStore(ApprovalStore):
    def __init__(self, path):
        super().__init__(path)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS release_files (
                request_id TEXT NOT NULL, path TEXT NOT NULL, content BLOB NOT NULL,
                PRIMARY KEY(request_id,path));
            CREATE TABLE IF NOT EXISTS receipts (
                request_id TEXT PRIMARY KEY, project TEXT NOT NULL,
                revision TEXT NOT NULL, digest TEXT NOT NULL, previous_id TEXT,
                manifest TEXT NOT NULL, file_count INTEGER NOT NULL,
                completed_at INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS active_releases (
                project TEXT PRIMARY KEY, request_id TEXT NOT NULL);
        ''')

    def _approved(self, ident, revision, digest):
        row = self.db.execute('SELECT project,revision,digest,payload,status '
                              'FROM requests WHERE id=?', (ident,)).fetchone()
        if row is None or row[1:3] != (revision, digest) or row[4] != 'approved':
            raise Refused('APPROVAL_REQUIRED_OR_MISMATCH')
        project, _, _, raw, _ = row
        if (not valid(ID, project) or not isinstance(raw, bytes)
                or digest_of(raw) != digest
                or digest_of(f'{project}:{revision}:{digest}'.encode('ascii')) != ident):
            raise Refused('ARTIFACT_DRIFT')
        return project, files_of(raw)

    def _active(self, project):
        row = self.db.execute('SELECT request_id FROM active_releases WHERE project=?',
                              (project,)).fetchone()
        return row[0] if row else None

    def _files(self, ident):
        return dict(self.db.execute('SELECT path,content FROM release_files '
                                    'WHERE request_id=?', (ident,)))

    def _receipt(self, ident):
        row = self.db.execute('SELECT request_id,project,revision,digest,previous_id,'
                              'manifest,file_count,completed_at FROM receipts '
                              'WHERE request_id=?', (ident,)).fetchone()
        if row is None:
            raise Refused('RECEIPT_MISSING')
        return dict(zip(('id', 'project', 'revision', 'digest', 'previous_id',
                         'manifest', 'file_count', 'completed_at'), row))

    def apply(self, ident, revision, digest, previous=None):
        if (not valid(DIGEST, ident) or not valid(SHA, revision)
                or not valid(DIGEST, digest)
                or (previous is not None and not valid(DIGEST, previous))):
            raise Refused('RELEASE_IDENTITY_INVALID')
        with self.db:
            self.db.execute('BEGIN IMMEDIATE')
            project, files = self._approved(ident, revision, digest)
            if self.db.execute('SELECT 1 FROM receipts WHERE request_id=?', (ident,)).fetchone():
                raise Refused('RELEASE_ALREADY_APPLIED')
            if self._active(project) != previous:
                raise Refused('ACTIVE_RELEASE_MISMATCH')
            self.db.executemany('INSERT INTO release_files VALUES(?,?,?)',
                                ((ident, name, data) for name, data in files.items()))
            if self._files(ident) != files:
                raise Refused('RELEASE_READBACK_FAILED')
            self.db.execute('INSERT INTO active_releases VALUES(?,?) '
                            'ON CONFLICT(project) DO UPDATE SET request_id=excluded.request_id',
                            (project, ident))
            self.db.execute('INSERT INTO receipts VALUES(?,?,?,?,?,?,?,?)',
                            (ident, project, revision, digest, previous,
                             manifest_digest(files), len(files), int(time.time())))
            result = self._verify(project)
        return result

    def _verify(self, project):
        ident = self._active(project)
        if ident is None:
            raise Refused('ACTIVE_RELEASE_MISSING')
        receipt = self._receipt(ident)
        revision, digest = receipt['revision'], receipt['digest']
        if not valid(DIGEST, ident) or not valid(SHA, revision) or not valid(DIGEST, digest):
            raise Refused('RECEIPT_IDENTITY_INVALID')
        source_project, files = self._approved(ident, revision, digest)
        if (source_project != project or receipt['project'] != project
                or self._files(ident) != files or receipt['file_count'] != len(files)
                or receipt['manifest'] != manifest_digest(files)):
            raise Refused('RELEASE_VERIFICATION_FAILED')
        return receipt | {'status': 'verified'}

    def verify(self, project):
        if not valid(ID, project):
            raise Refused('INVALID_IDENTITY')
        with self.db:
            self.db.execute('BEGIN')
            return self._verify(project)
