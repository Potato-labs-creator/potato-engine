import io
import tarfile
import unittest
from core import ApprovalStore, Refused, verify_archive


def archive(name='app/main.py', data=b'print(1)\n', link=False):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w') as t:
        member = tarfile.TarInfo(name)
        if link:
            member.type = tarfile.SYMTYPE
            member.linkname = 'target'
            t.addfile(member)
        else:
            member.size = len(data)
            t.addfile(member, io.BytesIO(data))
    return out.getvalue()


class TestCore(unittest.TestCase):
    def setUp(self):
        self.s = ApprovalStore(':memory:')
        self.rev = 'a' * 40

    def tearDown(self):
        self.s.close()

    def stage(self, raw=None):
        return self.s.stage('demo', self.rev, raw if raw is not None else archive())

    def decide(self, req, action='approve'):
        return self.s.decide(req['id'], req['revision'], req['digest'], action)

    def test_exact_approval_and_replay(self):
        r = self.stage()
        self.assertEqual(r['status'], 'pending')
        self.assertEqual(self.decide(r), 'approved')
        self.assertEqual(self.stage()['status'], 'approved')
        with self.assertRaises(Refused): self.decide(r)

    def test_rejection_cannot_be_approved(self):
        r = self.stage()
        self.assertEqual(self.decide(r, 'reject'), 'rejected')
        with self.assertRaises(Refused): self.decide(r)

    def test_revision_and_digest_mismatch(self):
        r = self.stage()
        for k, v in [('revision', 'b' * 40), ('digest', 'b' * 64), ('id', 'b' * 64)]:
            with self.assertRaises(Refused): self.decide(dict(r, **{k: v}))
        self.assertEqual(self.decide(r), 'approved')

    def test_revision_conflict(self):
        self.stage()
        with self.assertRaises(Refused): self.stage(archive(data=b'print(2)\n'))

    def test_artifact_drift(self):
        r = self.stage()
        with self.s.db:
            self.s.db.execute('UPDATE requests SET payload=? WHERE id=?', (archive(data=b'print(2)\n'), r['id']))
        with self.assertRaises(Refused): self.decide(r)

    def test_archive_rejects_traversal_and_link(self):
        for raw in [archive('../main.py'), archive('/app/main.py'), archive('app/../main.py'), archive('app/main.py', link=True), archive('app\\main.py')]:
            with self.assertRaises(Refused): verify_archive(raw)

    def test_invalid_source(self):
        for raw in [archive(data=b'def :'), archive(data=b'\x00'), archive('app/readme.txt'), b'not a tar']:
            with self.assertRaises(Refused): verify_archive(raw)

    def test_validation_never_executes(self):
        verify_archive(archive(data=b'raise RuntimeError("not executed")\n'))


if __name__ == '__main__':
    unittest.main()
