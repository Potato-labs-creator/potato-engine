import concurrent.futures
import sqlite3
import tempfile
import unittest
from pathlib import Path
from core import Refused
from release import ReleaseStore
from test_core import archive


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'state.db'
        self.store = ReleaseStore(self.path)
        self.addCleanup(self.store.close)

    def request(self, revision='a', action='approve', project='demo'):
        raw = archive(data=b'raise RuntimeError("never execute")\n')
        req = self.store.stage(project, revision * 40, raw)
        if action:
            self.store.decide(*self.args(req), action)
        return req

    @staticmethod
    def args(req):
        return req['id'], req['revision'], req['digest']

    def test_release_and_reopen(self):
        req = self.request()
        receipt = self.store.apply(*self.args(req))
        self.assertEqual(receipt['status'], 'verified')
        self.assertEqual(receipt['file_count'], 1)
        other = ReleaseStore(self.path)
        try:
            self.assertEqual(other.verify('demo'), receipt)
            self.assertIn(b'never execute', other._files(req['id'])['app/main.py'])
        finally:
            other.close()

    def test_pending_rejected_and_wrong_digest(self):
        for revision, action in [('a', None), ('b', 'reject')]:
            req = self.request(revision, action)
            with self.assertRaises(Refused):
                self.store.apply(*self.args(req))
        req = self.request('c')
        with self.assertRaises(Refused):
            self.store.apply(req['id'], req['revision'], 'f' * 64)
        with self.assertRaises(Refused):
            self.store.verify('demo')

    def test_replay_and_compare_and_swap(self):
        first = self.request()
        self.store.apply(*self.args(first))
        second = self.request('b')
        with self.assertRaisesRegex(Refused, 'RELEASE_ALREADY_APPLIED'):
            self.store.apply(*self.args(first))
        with self.assertRaisesRegex(Refused, 'ACTIVE_RELEASE_MISMATCH'):
            self.store.apply(*self.args(second))
        result = self.store.apply(*self.args(second), previous=first['id'])
        self.assertEqual(result['previous_id'], first['id'])
        self.assertEqual(self.store.verify('demo')['id'], second['id'])
        self.assertEqual(self.store._receipt(first['id'])['id'], first['id'])

    def test_drift_after_approval(self):
        req = self.request()
        with self.store.db:
            self.store.db.execute('UPDATE requests SET payload=? WHERE id=?',
                                  (archive(data=b'print(4)\n'), req['id']))
        with self.assertRaisesRegex(Refused, 'ARTIFACT_DRIFT'):
            self.store.apply(*self.args(req))

    def test_independent_verification_detects_corruption(self):
        req = self.request()
        self.store.apply(*self.args(req))
        with self.store.db:
            self.store.db.execute('UPDATE release_files SET content=?', (b'changed',))
        with self.assertRaisesRegex(Refused, 'RELEASE_VERIFICATION_FAILED'):
            self.store.verify('demo')

    def test_failed_transaction_preserves_previous_release(self):
        first = self.request()
        self.store.apply(*self.args(first))
        second = self.request('b')
        self.store.db.execute("CREATE TRIGGER fail_receipt BEFORE INSERT ON receipts "
                              "BEGIN SELECT RAISE(ABORT,'fixture failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.apply(*self.args(second), previous=first['id'])
        self.assertEqual(self.store.verify('demo')['id'], first['id'])
        self.assertEqual(self.store._files(second['id']), {})
        with self.assertRaisesRegex(Refused, 'RECEIPT_MISSING'):
            self.store._receipt(second['id'])

    def test_concurrent_apply_only_one_succeeds(self):
        req = self.request()
        def attempt():
            store = ReleaseStore(self.path)
            try:
                return store.apply(*self.args(req))['status']
            except Refused as exc:
                return str(exc)
            finally:
                store.close()
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            results = list(pool.map(lambda _: attempt(), range(2)))
        self.assertCountEqual(results, ['verified', 'RELEASE_ALREADY_APPLIED'])

    def test_projects_are_independent(self):
        first = self.request(project='demo')
        second = self.request(project='other')
        self.store.apply(*self.args(first))
        self.store.apply(*self.args(second))
        self.assertEqual(self.store.verify('demo')['id'], first['id'])
        self.assertEqual(self.store.verify('other')['id'], second['id'])
