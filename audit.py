"""Local journal: transactional state events and best-effort failure records."""
import re
import sqlite3
from core import DIGEST, Refused
from git_source import SourceRefused, archive_revision
from release import ReleaseStore, valid


class AuditedStore(ReleaseStore):
    def __init__(self, path):
        super().__init__(path)
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS events (
                seq INTEGER PRIMARY KEY, ts INTEGER NOT NULL,
                action TEXT NOT NULL, outcome TEXT NOT NULL,
                request_id TEXT, code TEXT NOT NULL);
            CREATE TRIGGER IF NOT EXISTS journal_stage AFTER INSERT ON requests
            BEGIN INSERT INTO events VALUES(NULL,CAST(strftime('%s','now') AS INTEGER),'stage','ok',NEW.id,'STAGED'); END;
            CREATE TRIGGER IF NOT EXISTS journal_decision AFTER UPDATE OF status ON requests
            WHEN OLD.status='pending' AND NEW.status IN ('approved','rejected')
            BEGIN INSERT INTO events VALUES(NULL,CAST(strftime('%s','now') AS INTEGER),
                CASE NEW.status WHEN 'approved' THEN 'approve' ELSE 'reject' END,
                'ok',NEW.id,'DECISION_RECORDED'); END;
            CREATE TRIGGER IF NOT EXISTS journal_apply AFTER INSERT ON receipts
            BEGIN INSERT INTO events VALUES(NULL,CAST(strftime('%s','now') AS INTEGER),'apply','ok',NEW.request_id,'ACTIVATED'); END;
        ''')

    def record(self, action, outcome, ident, code):
        with self.db:
            self.db.execute("INSERT INTO events VALUES(NULL,CAST(strftime('%s','now') AS INTEGER),?,?,?,?)",
                            (action, outcome, ident if valid(DIGEST, ident) else None, code))

    def run(self, action, *args):
        ident = args[0] if args and action in ('approve', 'reject', 'apply') else None
        try:
            if action == 'stage':
                repo, project, revision = args
                return self.stage(project, revision, archive_revision(repo, revision))
            if action in ('approve', 'reject'):
                return {'status': self.decide(*args, action)}
            if action == 'apply':
                return self.apply(*args)
            if action == 'verify':
                result = self.verify(*args)
                self.record(action, 'ok', result['id'], 'VERIFIED')
                return result
            raise ValueError('unsupported action')
        except (Refused, SourceRefused, OSError, sqlite3.Error) as exc:
            code = str(exc) if isinstance(exc, (Refused, SourceRefused)) else 'LOCAL_STORAGE_OR_SOURCE_ERROR'
            if not re.fullmatch(r'[A-Z_]{1,80}', code):
                code = 'OPERATION_REFUSED'
            try:
                self.record(action, 'failed', ident, code)
            except sqlite3.Error:
                raise Refused('JOURNAL_UNAVAILABLE') from exc
            raise

    def snapshot(self):
        requests = self.db.execute('''SELECT r.id,r.project,r.revision,r.digest,r.status,
            a.request_id,c.request_id FROM requests r
            LEFT JOIN active_releases a ON a.project=r.project
            LEFT JOIN receipts c ON c.request_id=r.id
            ORDER BY CASE WHEN r.status='pending' THEN 0 WHEN r.status='approved' AND c.request_id IS NULL THEN 1 ELSE 2 END,
            r.rowid DESC LIMIT 100''').fetchall()
        active = self.db.execute('SELECT project,request_id FROM active_releases ORDER BY project LIMIT 100').fetchall()
        events = self.db.execute('SELECT seq,ts,action,outcome,request_id,code FROM events ORDER BY seq DESC LIMIT 100').fetchall()
        return requests, active, events
