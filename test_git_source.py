import io
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from git_source import archive_revision, SourceRefused


class GitSourceTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name)
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        (self.repo / 'app').mkdir()
        (self.repo / 'app/main.py').write_text('print(1)\n')
        (self.repo / 'private.txt').write_text('excluded')
        self.git('add', '.')
        self.git('commit', '-qm', 'fixture')
        self.rev = self.git('rev-parse', 'HEAD').strip()

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args], text=True)

    def test_exact_commit_and_scope(self):
        (self.repo / 'app/main.py').write_text('print(2)\n')
        self.git('commit', '-qam', 'next')
        with tarfile.open(fileobj=io.BytesIO(archive_revision(self.repo, self.rev))) as tar:
            self.assertEqual(tar.extractfile('app/main.py').read(), b'print(1)\n')
            self.assertNotIn('private.txt', tar.getnames())

    def test_repeatable(self):
        self.assertEqual(archive_revision(self.repo, self.rev), archive_revision(self.repo, self.rev))

    def test_reject_ref_and_missing_commit(self):
        for revision in ('HEAD', self.rev[:8], '0' * 40, '--help'):
            with self.subTest(revision=revision), self.assertRaises(SourceRefused):
                archive_revision(self.repo, revision)

    def test_replacement_object_ignored(self):
        (self.repo / 'app/main.py').write_text('print(3)\n')
        self.git('commit', '-qam', 'replacement')
        self.git('replace', self.rev, 'HEAD')
        with tarfile.open(fileobj=io.BytesIO(archive_revision(self.repo, self.rev))) as tar:
            self.assertEqual(tar.extractfile('app/main.py').read(), b'print(1)\n')

    def test_size_limit(self):
        (self.repo / 'app/big.bin').write_bytes(b'x' * 2_500_000)
        self.git('add', '.')
        self.git('commit', '-qm', 'oversize')
        with self.assertRaisesRegex(SourceRefused, 'ARCHIVE_SIZE_INVALID'):
            archive_revision(self.repo, self.git('rev-parse', 'HEAD').strip())
