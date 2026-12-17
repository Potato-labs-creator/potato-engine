import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch

import sandbox
import run_approved
from core import Refused


def archive(data=b'print(42)\n'):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode='w') as t:
        m = tarfile.TarInfo('app/main.py')
        m.size = len(data)
        t.addfile(m, io.BytesIO(data))
    return out.getvalue()


class SandboxTests(unittest.TestCase):
    def test_root_refused(self):
        with patch('sandbox.os.getuid', return_value=0), self.assertRaisesRegex(sandbox.SandboxRefused, 'ROOT_EXECUTION_REFUSED'):
            sandbox.preflight()

    def test_missing_dependency_no_launch(self):
        with patch('sandbox.os.getuid', return_value=1000), patch('sandbox.os.geteuid', return_value=1000), patch('sandbox.trusted', side_effect=sandbox.SandboxRefused('SANDBOX_DEPENDENCY_MISSING')), patch('sandbox.subprocess.run') as run:
            with self.assertRaisesRegex(sandbox.SandboxRefused, 'SANDBOX_DEPENDENCY_MISSING'):
                sandbox.execute({'app/main.py': b'print(1)'})
            run.assert_not_called()

    def test_filter_compiles(self):
        with tempfile.TemporaryFile() as f:
            try:
                sandbox.filter_fd(f)
            except sandbox.SandboxRefused as exc:
                self.skipTest(str(exc))
            self.assertGreater(len(f.read()), 0)

    def test_command_is_restrictive(self):
        cmd = sandbox.command(('/usr/bin/bwrap', '/usr/bin/prlimit', '/usr/bin/python3.13', '/usr/lib/python3.13'), Path('/tmp/example/app'), 7)
        for flag in ('--unshare-all', '--unshare-user', '--disable-userns', '--assert-userns-disabled', '--cap-drop', '--new-session', '--die-with-parent', '--clearenv', '--remount-ro', '--seccomp', '--cpu=3', '--as=268435456', '--fsize=65536'):
            self.assertIn(flag, cmd)
        for flag in ('--share-net', '--unshare-user-try', '--bind', '--dev-bind', '--proc', '--not-a-security-boundary'):
            self.assertNotIn(flag, cmd)
        self.assertEqual(cmd[-6:], ['/usr/bin/python3', '-I', '-S', '-B', '-u', '/app/main.py'])
        self.assertNotIn('/home', cmd)
        self.assertNotIn('/etc', cmd)

    def test_materialize_only_inside_app(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            sandbox.materialize({'app/main.py': b'print(1)', 'app/sub/x.txt': b'x'}, root)
            self.assertEqual((root/'app/sub/x.txt').read_bytes(), b'x')
        for name in ('../outside', '/app/x', 'app/../x', 'app//x', 'app\\x'):
            with tempfile.TemporaryDirectory() as d, self.assertRaises(sandbox.SandboxRefused):
                sandbox.materialize({'app/main.py': b'', name: b'x'}, Path(d))

    def test_mocked_exit_and_output_digest(self):
        def fake(cmd, **kw):
            kw['stdout'].write(b'fixture\n')
            return subprocess.CompletedProcess(cmd, 0)
        with patch('sandbox.preflight', return_value=('bwrap', 'prlimit', 'python', 'stdlib')), patch('sandbox.filter_fd', return_value=7), patch('sandbox.subprocess.run', side_effect=fake):
            result = sandbox.execute({'app/main.py': b'print(1)'})
        self.assertEqual(result['status'], 'succeeded')
        self.assertEqual(result['output_sha256'], hashlib.sha256(b'fixture\n').hexdigest())
        self.assertNotIn('output', result)

    def test_mocked_timeout_and_output_limit(self):
        for overflow in (False, True):
            def fake(cmd, **kw):
                if overflow:
                    kw['stdout'].write(b'x'*sandbox.OUTPUT)
                    return subprocess.CompletedProcess(cmd, 0)
                raise subprocess.TimeoutExpired(cmd, 10)
            with patch('sandbox.preflight', return_value=('bwrap', 'prlimit', 'python', 'stdlib')), patch('sandbox.filter_fd', return_value=7), patch('sandbox.subprocess.run', side_effect=fake):
                result = sandbox.execute({'app/main.py': b'print(1)'})
            self.assertEqual(result['status'], 'failed')
            self.assertEqual(result['code'], 'OUTPUT_LIMIT' if overflow else 'TIMEOUT')

    @unittest.skipUnless(os.environ.get('POTATO_TEST_SANDBOX') == '1', 'explicit real sandbox qualification required')
    def test_real_bubblewrap(self):
        source = b'''import os, socket\nassert not os.path.exists('/etc/passwd')\nassert not os.path.exists('/proc/self/status')\nassert not os.path.exists('/home')\ntry:\n socket.socket()\nexcept OSError:\n pass\nelse:\n raise RuntimeError('socket allowed')\ntry:\n open('/app/write-test','w')\nexcept OSError:\n pass\nelse:\n raise RuntimeError('write allowed')\ntry:\n os.fork()\nexcept OSError:\n pass\nelse:\n os._exit(3)\nprint('isolated')\n'''
        result = sandbox.execute({'app/main.py': source})
        self.assertEqual(result['status'], 'succeeded', result)
        self.assertEqual(result['output_sha256'], hashlib.sha256(b'isolated\n').hexdigest())


class ExecutionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)/'state.db'
        self.store = run_approved.ExecutionStore(self.path)
        self.addCleanup(self.store.close)
        self.req = self.store.stage('demo', 'a'*40, archive())
        self.args = tuple(self.req[k] for k in ('id', 'revision', 'digest'))

    def activate(self):
        self.store.decide(*self.args, 'approve')
        self.store.apply(*self.args)

    def test_pending_and_rejected_never_launch(self):
        with patch('run_approved.preflight'), patch('run_approved.execute') as run:
            with self.assertRaises(Refused):
                self.store.execute_active(*self.args)
            self.store.decide(*self.args, 'reject')
            with self.assertRaises(Refused):
                self.store.execute_active(*self.args)
            run.assert_not_called()

    def test_missing_runtime_does_not_consume_claim(self):
        self.activate()
        with patch('run_approved.preflight', side_effect=sandbox.SandboxRefused('SANDBOX_DEPENDENCY_MISSING')), patch('run_approved.execute') as run:
            with self.assertRaises(sandbox.SandboxRefused):
                self.store.execute_active(*self.args)
            run.assert_not_called()
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM executions').fetchone()[0], 0)
        self.assertEqual(self.store.db.execute("SELECT code FROM events WHERE action='execute'").fetchone()[0], 'SANDBOX_DEPENDENCY_MISSING')

    def test_active_exact_receipt_and_replay(self):
        self.activate()
        fake = {'policy': sandbox.POLICY, 'status': 'succeeded', 'code': 'EXIT_ZERO', 'returncode': 0, 'output_bytes': 0, 'output_sha256': hashlib.sha256(b'').hexdigest()}
        with patch('run_approved.preflight'), patch('run_approved.execute', return_value=fake) as run:
            result = self.store.execute_active(*self.args)
            run.assert_called_once_with({'app/main.py': b'print(42)\n'})
            with self.assertRaisesRegex(Refused, 'EXECUTION_ALREADY_CLAIMED'):
                self.store.execute_active(*self.args)
        saved = self.store.db.execute('SELECT result FROM executions').fetchone()[0]
        self.assertEqual(json.loads(saved), result)
        self.assertEqual(result['digest'], self.req['digest'])

    def test_drift_never_launches(self):
        self.activate()
        with self.store.db:
            self.store.db.execute('UPDATE release_files SET content=?', (b'changed',))
        with patch('run_approved.preflight'), patch('run_approved.execute') as run:
            with self.assertRaisesRegex(Refused, 'RELEASE_VERIFICATION_FAILED'):
                self.store.execute_active(*self.args)
            run.assert_not_called()

    def test_setup_failure_persists_and_no_replay(self):
        self.activate()
        with patch('run_approved.preflight'), patch('run_approved.execute', side_effect=sandbox.SandboxRefused('SECCOMP_UNAVAILABLE')):
            result = self.store.execute_active(*self.args)
            self.assertEqual(result['status'], 'failed')
            with self.assertRaisesRegex(Refused, 'EXECUTION_ALREADY_CLAIMED'):
                self.store.execute_active(*self.args)
        self.assertEqual(self.store.db.execute('SELECT result FROM executions').fetchone()[0], json.dumps(result, sort_keys=True))
