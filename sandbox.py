"""Experimental, fail-closed Bubblewrap runner for a single Python entrypoint."""
import ctypes
import errno
import hashlib
import os
from pathlib import Path, PurePosixPath
import platform
import re
import stat
import subprocess
import tempfile

POLICY = 'bwrap-python-amd64-v1'
OUTPUT = 65536
TIMEOUT = 10
DENIED = ('clone', 'clone3', 'fork', 'vfork', 'socket', 'socketpair', 'io_uring_setup',
          'io_uring_enter', 'io_uring_register', 'ptrace', 'bpf', 'userfaultfd',
          'keyctl', 'add_key', 'request_key', 'unshare', 'setns', 'mount', 'umount2',
          'open_by_handle_at', 'process_vm_readv', 'process_vm_writev', 'perf_event_open')


class SandboxRefused(RuntimeError):
    pass


def trusted(path):
    try:
        resolved = Path(path).resolve(strict=True)
        for item in (resolved, *resolved.parents):
            info = item.stat()
            if info.st_uid != 0 or info.st_mode & 0o022:
                raise SandboxRefused('UNTRUSTED_RUNTIME')
        if not resolved.is_file() or resolved.stat().st_mode & (stat.S_ISUID | stat.S_ISGID):
            raise SandboxRefused('UNTRUSTED_RUNTIME')
        return str(resolved)
    except OSError as exc:
        raise SandboxRefused('SANDBOX_DEPENDENCY_MISSING') from exc


def preflight():
    if os.getuid() == 0 or os.geteuid() == 0:
        raise SandboxRefused('ROOT_EXECUTION_REFUSED')
    if platform.system() != 'Linux' or platform.machine() != 'x86_64':
        raise SandboxRefused('PLATFORM_UNSUPPORTED')
    bwrap = trusted('/usr/bin/bwrap')
    prlimit = trusted('/usr/bin/prlimit')
    python = trusted('/usr/bin/python3')
    version = Path(python).name
    if not re.fullmatch(r'python3\.\d+', version):
        raise SandboxRefused('PYTHON_RUNTIME_UNSUPPORTED')
    stdlib = '/usr/lib/' + version
    for directory in (stdlib, '/usr/lib/x86_64-linux-gnu', '/usr/lib64'):
        if not Path(directory).is_dir():
            raise SandboxRefused('PYTHON_RUNTIME_UNSUPPORTED')
    return bwrap, prlimit, python, stdlib


def filter_fd(stream):
    try:
        lib = ctypes.CDLL('libseccomp.so.2')
        lib.seccomp_init.argtypes = [ctypes.c_uint32]
        lib.seccomp_init.restype = ctypes.c_void_p
        lib.seccomp_syscall_resolve_name.argtypes = [ctypes.c_char_p]
        lib.seccomp_syscall_resolve_name.restype = ctypes.c_int
        lib.seccomp_rule_add.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_int, ctypes.c_uint]
        lib.seccomp_export_bpf.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.seccomp_release.argtypes = [ctypes.c_void_p]
        ctx = lib.seccomp_init(0x7fff0000)  # ALLOW; supplementary deny filter, not an allowlist
        if not ctx:
            raise SandboxRefused('SECCOMP_UNAVAILABLE')
        try:
            for name in DENIED:
                nr = lib.seccomp_syscall_resolve_name(name.encode('ascii'))
                if nr < 0 or lib.seccomp_rule_add(ctx, 0x00050000 | errno.EPERM, nr, 0) != 0:
                    raise SandboxRefused('SECCOMP_UNAVAILABLE')
            if lib.seccomp_export_bpf(ctx, stream.fileno()) != 0:
                raise SandboxRefused('SECCOMP_UNAVAILABLE')
        finally:
            lib.seccomp_release(ctx)
        stream.seek(0)
        return stream.fileno()
    except (OSError, AttributeError) as exc:
        raise SandboxRefused('SECCOMP_UNAVAILABLE') from exc


def materialize(files, root):
    if 'app/main.py' not in files:
        raise SandboxRefused('ENTRYPOINT_MISSING')
    for name, data in files.items():
        path = PurePosixPath(name)
        if (len(path.parts) < 2 or path.parts[0] != 'app' or '..' in path.parts
                or str(path) != name or '\\' in name):
            raise SandboxRefused('PATH_REFUSED')
        target = root.joinpath(*path.parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open('xb') as f:
            f.write(data)


def command(runtime, app, fd):
    bwrap, prlimit, python, stdlib = runtime
    return [prlimit, '--as=268435456', '--cpu=3', '--fsize=65536', '--core=0',
            '--nofile=64', '--', bwrap, '--unshare-all', '--unshare-user',
            '--disable-userns', '--assert-userns-disabled', '--cap-drop', 'ALL',
            '--new-session', '--die-with-parent', '--clearenv', '--setenv', 'LANG', 'C.UTF-8',
            '--ro-bind', python, '/usr/bin/python3', '--ro-bind', stdlib, stdlib,
            '--ro-bind', '/usr/lib/x86_64-linux-gnu', '/usr/lib/x86_64-linux-gnu',
            '--ro-bind', '/usr/lib64', '/usr/lib64', '--symlink', 'usr/lib', '/lib',
            '--symlink', 'usr/lib64', '/lib64', '--ro-bind', str(app), '/app',
            '--remount-ro', '/', '--chdir', '/app', '--seccomp', str(fd), '--',
            '/usr/bin/python3', '-I', '-S', '-B', '-u', '/app/main.py']


def execute(files):
    runtime = preflight()
    with tempfile.TemporaryDirectory() as work, tempfile.TemporaryFile() as filt, tempfile.TemporaryFile() as output:
        root = Path(work)
        materialize(files, root)
        fd = filter_fd(filt)
        try:
            result = subprocess.run(command(runtime, root / 'app', fd), stdin=subprocess.DEVNULL,
                                    stdout=output, stderr=subprocess.STDOUT, pass_fds=(fd,),
                                    env={'LANG': 'C.UTF-8'}, timeout=TIMEOUT, check=False)
            status, code = ('succeeded', 'EXIT_ZERO') if result.returncode == 0 else ('failed', 'NONZERO_EXIT')
            returncode = result.returncode
        except subprocess.TimeoutExpired:
            status, code, returncode = 'failed', 'TIMEOUT', None
        except OSError as exc:
            raise SandboxRefused('SANDBOX_START_FAILED') from exc
        output.seek(0)
        data = output.read(OUTPUT + 1)
        if len(data) >= OUTPUT:
            status, code = 'failed', 'OUTPUT_LIMIT'
        return {'policy': POLICY, 'status': status, 'code': code, 'returncode': returncode,
                'output_bytes': len(data), 'output_sha256': hashlib.sha256(data).hexdigest()}
