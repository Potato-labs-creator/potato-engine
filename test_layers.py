import http.client
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path

import dashboard
from walkthrough import run


class LayerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name)
        self.trace = run(self.work, lambda label, _r: 'approve' if label == 'v1' else 'reject')
        self.db = self.work / 'engine.db'

    def test_walkthrough_guards_and_journal(self):
        self.assertEqual(self.trace['apply_before_approval'], 'APPROVAL_REQUIRED_OR_MISMATCH')
        self.assertEqual(self.trace['wrong_digest'], 'REQUEST_NOT_PENDING_OR_MISMATCH')
        self.assertEqual((self.trace['v1'], self.trace['v2']), ('approved', 'rejected'))
        codes = [c for _, _, c in self.trace['events']]
        self.assertEqual(codes.count('ACTIVATED'), 1)
        self.assertIn('VERIFIED', codes)

    def test_dashboard_snapshot_is_read_only(self):
        snap = dashboard.snapshot(self.db)
        self.assertEqual(snap['engine']['requests'], {'approved': 1, 'rejected': 1})
        self.assertEqual(snap['engine']['active'][0]['id'], self.trace['active'])
        self.assertIn('disk', snap['host'])
        db = dashboard.open_readonly(self.db)
        self.addCleanup(db.close)
        with self.assertRaises(sqlite3.OperationalError):
            db.execute("UPDATE requests SET status='approved'")

    def test_dashboard_http(self):
        server = dashboard.make_server(self.db)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_port
        for path, status in (('/', 200), ('/status.json', 200), ('/nope', 404)):
            conn = http.client.HTTPConnection('127.0.0.1', port)
            conn.request('GET', path)
            self.assertEqual(conn.getresponse().status, status)
            conn.close()
        conn = http.client.HTTPConnection('127.0.0.1', port)
        conn.request('POST', '/')
        self.assertEqual(conn.getresponse().status, 405)
        conn.close()
        conn = http.client.HTTPConnection('127.0.0.1', port)
        conn.request('GET', '/', headers={'Host': 'evil.example'})
        self.assertEqual(conn.getresponse().status, 421)
        conn.close()


if __name__ == '__main__':
    unittest.main()
