"""Component and opt-in end-to-end checks; use only disposable test hosts."""
import ctypes
import errno
import hashlib
import os
from pathlib import Path
import platform
import socket
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import sandbox


def kernel_probe():
    # Trusted fixture only. Install the exact exported BPF on this child, not
    # the test runner. First prove that these operations work before filtering.
    if os.getuid() == 0 or os.geteuid() == 0:
        raise RuntimeError('non-root required')
    with socket.socket():
        pass
    pid = os.fork()
    if pid == 0:
        os._exit(0)
    if os.waitpid(pid, 0)[1] != 0:
        raise RuntimeError('baseline fork failed')
    with tempfile.TemporaryFile() as stream:
        sandbox.filter_fd(stream)
        raw = stream.read()
    if not raw or len(raw) % 8:
        raise RuntimeError('invalid BPF length')
    class Program(ctypes.Structure):
        _fields_ = [('length', ctypes.c_ushort), ('filter', ctypes.c_void_p)]
    buf = ctypes.create_string_buffer(raw)
    prog = Program(len(raw) // 8, ctypes.cast(buf, ctypes.c_void_p))
    libc = ctypes.CDLL(None, use_errno=True)
    libc.prctl.argtypes = [ctypes.c_int, ctypes.c_ulong, ctypes.c_ulong,
                           ctypes.c_ulong, ctypes.c_ulong]
    libc.prctl.restype = ctypes.c_int
    for op, arg, pointer in ((38, 1, 0), (22, 2, ctypes.addressof(prog))):
        if libc.prctl(op, arg, pointer, 0, 0) != 0:
            raise OSError(ctypes.get_errno(), 'prctl failed')
    for fn in (socket.socket, socket.socketpair, os.fork):
        try:
            value = fn()
        except OSError as exc:
            if exc.errno != errno.EPERM:
                raise
        else:
            if isinstance(value, int):
                if value == 0:
                    os._exit(3)
                os.waitpid(value, 0)
            elif isinstance(value, tuple):
                for sock in value:
                    sock.close()
            else:
                value.close()
            raise RuntimeError('operation not denied')
    print('KERNEL_FILTER_OK')


@unittest.skipUnless(os.environ.get('POTATO_TEST_COMPONENTS') == '1',
                     'explicit component qualification required')
class ComponentTests(unittest.TestCase):
    def test_kernel_filter_nonroot(self):
        self.assertEqual(platform.machine(), 'x86_64')
        result = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                                 '--kernel-probe'], capture_output=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors='replace'))
        self.assertEqual(result.stdout, b'KERNEL_FILTER_OK\n')

    def test_prlimit_memory(self):
        result = subprocess.run(['/usr/bin/prlimit', '--as=268435456', '--',
                                 sys.executable, '-I', '-S', '-c',
                                 'import sys\ntry: bytearray(300*1024*1024)\nexcept MemoryError: sys.exit(0)\nsys.exit(1)'],
                                capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_prlimit_file_size(self):
        with tempfile.TemporaryFile() as output:
            result = subprocess.run(['/usr/bin/prlimit', '--fsize=65536', '--core=0', '--',
                                     sys.executable, '-I', '-S', '-c',
                                     'import os\nos.write(1,b"x"*131072)\nos.write(1,b"x")'],
                                    stdout=output, stderr=subprocess.DEVNULL, timeout=5)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(output.seek(0, 2), 65536)

    def test_prlimit_cpu(self):
        result = subprocess.run(['/usr/bin/prlimit', '--cpu=3', '--core=0', '--',
                                 sys.executable, '-I', '-S', '-c', 'while True: pass'],
                                capture_output=True, timeout=8)
        self.assertLess(result.returncode, 0)


@unittest.skipUnless(os.environ.get('POTATO_TEST_SANDBOX') == '1',
                     'explicit real sandbox qualification required')
class EndToEndTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Require a positive control before interpreting failure cases.
        result = sandbox.execute({'app/main.py': b"print('baseline')\n"})
        if (result['status'] != 'succeeded'
                or result['output_sha256'] != hashlib.sha256(b'baseline\n').hexdigest()):
            raise AssertionError(f'positive control failed: {result}')

    def run_source(self, source):
        return sandbox.execute({'app/main.py': source.encode('utf-8')})

    def success(self, source, expected):
        result = self.run_source(source)
        self.assertEqual(result['status'], 'succeeded', result)
        self.assertEqual(result['output_sha256'], hashlib.sha256(expected).hexdigest())
        self.assertEqual(result['output_bytes'], len(expected))

    def test_host_canary_and_environment(self):
        with tempfile.TemporaryDirectory() as d:
            canary = Path(d) / 'canary'
            canary.write_text('synthetic fixture')
            with patch.dict(os.environ, {'POTATO_HOST_CANARY': 'synthetic fixture'}):
                self.success(f'''import os
assert not os.path.exists({str(canary)!r})
assert not os.path.exists('/home')
assert not os.path.exists('/etc/passwd')
assert not os.path.exists('/proc/self/status')
assert 'POTATO_HOST_CANARY' not in os.environ
print('host hidden')
''', b'host hidden\n')
            self.assertEqual(canary.read_text(), 'synthetic fixture')

    def test_root_and_app_readonly(self):
        self.success('''import errno
for path in ('/write-test', '/app/write-test'):
 try:
  with open(path,'wb') as f: f.write(b'x')
 except OSError as exc:
  assert exc.errno in (errno.EROFS,errno.EACCES,errno.EPERM)
 else:
  raise RuntimeError('write allowed')
print('readonly')
''', b'readonly\n')

    def test_network_processes(self):
        self.success('''import errno, os, socket
for fn in (socket.socket, socket.socketpair, os.fork):
 try:
  fn()
 except OSError as exc:
  assert exc.errno == errno.EPERM
 else:
  raise RuntimeError('operation allowed')
print('denied')
''', b'denied\n')

    def test_memory_limit(self):
        self.success('''try:
 bytearray(300*1024*1024)
except MemoryError:
 print('memory limited')
else:
 raise RuntimeError('allocation allowed')
''', b'memory limited\n')

    def test_output_limit(self):
        result = self.run_source("print('x'*131072)")
        self.assertEqual(result['status'], 'failed', result)
        self.assertEqual(result['code'], 'OUTPUT_LIMIT', result)
        self.assertLessEqual(result['output_bytes'], sandbox.OUTPUT)

    def test_nonzero_exit(self):
        result = self.run_source('raise SystemExit(7)')
        self.assertEqual(result['status'], 'failed', result)
        self.assertEqual(result['returncode'], 7, result)

    def test_cpu_limit(self):
        result = self.run_source('while True: pass')
        self.assertEqual(result['status'], 'failed', result)
        self.assertEqual(result['code'], 'NONZERO_EXIT', result)
        self.assertIn(result['returncode'], (-9, -24, 137, 152), result)

    def test_wall_timeout_and_cleanup(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(tempfile, 'tempdir', d):
                result = self.run_source('import time; time.sleep(20)')
            self.assertEqual(result['status'], 'failed', result)
            self.assertEqual(result['code'], 'TIMEOUT', result)
            self.assertEqual(list(Path(d).iterdir()), [])


if __name__ == '__main__':
    if sys.argv[1:] == ['--kernel-probe']:
        kernel_probe()
    else:
        unittest.main()
