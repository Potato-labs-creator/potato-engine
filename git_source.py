"""Read an immutable app tree from an operator-trusted local Git repository."""
from pathlib import Path
import os
import re
import subprocess
import tempfile

LIMIT = 2_500_000
SHA = re.compile(r'[0-9a-f]{40}\Z')


class SourceRefused(RuntimeError):
    pass


def archive_revision(repository, revision):
    if not isinstance(revision, str) or not SHA.fullmatch(revision):
        raise SourceRefused('FULL_COMMIT_SHA_REQUIRED')
    repo = Path(repository).resolve(strict=True)
    if not repo.is_dir():
        raise SourceRefused('REPOSITORY_REQUIRED')
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_REPLACE_OBJECTS='1', GIT_CONFIG_NOSYSTEM='1',
               GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT='0',
               GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='')
    git = ['git', '-C', str(repo)]
    try:
        resolved = subprocess.run(git + ['rev-parse', '--verify', revision + '^{commit}'],
                                  env=env, capture_output=True, check=True, timeout=15)
        if resolved.stdout.strip() != revision.encode('ascii'):
            raise SourceRefused('COMMIT_MISMATCH')
        # A regular temporary file avoids accumulating arbitrary output in RAM.
        # This is not a disk quota; only trusted local repositories are supported.
        with tempfile.TemporaryFile() as output:
            subprocess.run(git + ['archive', '--format=tar', revision, '--', 'app'],
                           env=env, stdout=output, stderr=subprocess.DEVNULL,
                           check=True, timeout=30)
            if not 0 < output.tell() <= LIMIT:
                raise SourceRefused('ARCHIVE_SIZE_INVALID')
            output.seek(0)
            return output.read(LIMIT + 1)
    except (subprocess.SubprocessError, OSError) as exc:
        raise SourceRefused('GIT_READ_FAILED') from exc
