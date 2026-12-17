"""Explicit one-shot execution of an already active, approved release."""
import argparse
import json
import sqlite3
import time
from audit import AuditedStore
from core import DIGEST, SHA, Refused
from release import valid
from sandbox import POLICY, SandboxRefused, execute, preflight


class ExecutionStore(AuditedStore):
    def __init__(self, path):
        super().__init__(path)
        self.db.execute('''CREATE TABLE IF NOT EXISTS executions (
            request_id TEXT PRIMARY KEY, policy TEXT NOT NULL, started INTEGER NOT NULL,
            finished INTEGER, result TEXT)''')

    def execute_active(self, ident, revision, digest):
        if not all((valid(DIGEST, ident), valid(SHA, revision), valid(DIGEST, digest))):
            raise Refused('EXECUTION_IDENTITY_INVALID')
        try:
            preflight()  # No claim or launch if the host cannot satisfy basic requirements.
            with self.db:
                self.db.execute('BEGIN IMMEDIATE')
                project, files = self._approved(ident, revision, digest)
                if self._verify(project)['id'] != ident:
                    raise Refused('ACTIVE_RELEASE_MISMATCH')
                if 'app/main.py' not in files:
                    raise Refused('ENTRYPOINT_MISSING')
                if self.db.execute('SELECT 1 FROM executions WHERE request_id=?', (ident,)).fetchone():
                    raise Refused('EXECUTION_ALREADY_CLAIMED')
                self.db.execute('INSERT INTO executions VALUES(?,?,?,NULL,NULL)', (ident, POLICY, int(time.time())))
                self.db.execute("INSERT INTO events VALUES(NULL,CAST(strftime('%s','now') AS INTEGER),'execute','started',?,'CLAIMED')", (ident,))
        except (Refused, SandboxRefused) as exc:
            self.record('execute', 'failed', ident, str(exc))
            raise
        try:
            result = execute(files)
        except (SandboxRefused, OSError):
            result = {'policy': POLICY, 'status': 'failed', 'code': 'SANDBOX_SETUP_FAILED',
                      'returncode': None, 'output_bytes': None, 'output_sha256': None}
        result |= {'id': ident, 'revision': revision, 'digest': digest}
        with self.db:
            changed = self.db.execute('UPDATE executions SET finished=?,result=? WHERE request_id=? AND result IS NULL',
                                      (int(time.time()), json.dumps(result, sort_keys=True), ident))
            if changed.rowcount != 1:
                raise Refused('EXECUTION_RECEIPT_CONFLICT')
            self.db.execute("INSERT INTO events VALUES(NULL,CAST(strftime('%s','now') AS INTEGER),'execute',?,?,?)",
                            ('ok' if result['status'] == 'succeeded' else 'failed', ident, result['code']))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', required=True)
    parser.add_argument('--experimental', action='store_true', required=True,
                        help='Acknowledge this is an unqualified sandbox preview')
    parser.add_argument('id')
    parser.add_argument('revision')
    parser.add_argument('digest')
    args = parser.parse_args()
    store = None
    try:
        store = ExecutionStore(args.db)
        result = store.execute_active(args.id, args.revision, args.digest)
        print(json.dumps(result, sort_keys=True))
        return 0 if result['status'] == 'succeeded' else 2
    except (Refused, SandboxRefused) as exc:
        parser.exit(2, f'Refused: {exc}\n')
    except (OSError, sqlite3.Error):
        parser.exit(2, 'Local storage or runtime error\n')
    finally:
        if store is not None:
            store.close()


if __name__ == '__main__':
    raise SystemExit(main())
