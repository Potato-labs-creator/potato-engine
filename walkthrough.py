"""Narrated end-to-end tour: Git -> AI assistant -> human approval -> release -> receipts.

Everything happens in a throwaway directory. Run it and read the output:

    python3 walkthrough.py            # asks you to approve or reject
    python3 walkthrough.py --yes      # non-interactive: approves v1, rejects v2
"""
import argparse
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from audit import AuditedStore
from core import Refused

AI = ('-c', 'user.name=AI assistant', '-c', 'user.email=assistant@example.invalid')


def say(layer, text):
    print(f'\n[{layer}] {text}')


def commit(repo, code, message):
    """Layer 1-2: the assistant can only do this: write code and commit it."""
    (repo / 'app').mkdir(exist_ok=True)
    (repo / 'app' / 'main.py').write_text(code, encoding='utf-8')
    subprocess.run(['git', '-C', str(repo), 'add', 'app'], check=True)
    subprocess.run(['git', '-C', str(repo), *AI, 'commit', '-qm', message], check=True)
    return subprocess.run(['git', '-C', str(repo), 'rev-parse', 'HEAD'], check=True,
                          capture_output=True, text=True).stdout.strip()


def run(work, decide, execute=False):
    """Play the whole loop. `decide(label, request)` returns 'approve' or 'reject'."""
    work = Path(work)
    repo = work / 'repo'
    repo.mkdir()
    subprocess.run(['git', 'init', '-q', str(repo)], check=True)
    store = AuditedStore(str(work / 'engine.db'))
    trace = {}
    try:
        say('1 Git', 'The repository is the source of truth. The AI assistant writes a commit, nothing more.')
        v1 = commit(repo, 'print("hello from v1")\n', 'feat: first version')
        print(f'    commit {v1}')

        say('2 Staging', 'Engine reads that exact commit, checks the archive and fingerprints it (SHA-256).')
        r1 = store.run('stage', str(repo), 'demo', v1)
        print(f'    request {r1["id"][:16]}…  archive sha256 {r1["digest"][:16]}…  status {r1["status"]}')

        say('3 Guard', 'Staging authorizes nothing. Trying to activate before a human decision is refused:')
        try:
            store.run('apply', r1['id'], v1, r1['digest'], None)
        except Refused as exc:
            print(f'    refused: {exc}')
            trace['apply_before_approval'] = str(exc)

        say('3 Guard', 'An approval is bound to the exact bytes. A decision quoting another fingerprint is refused:')
        try:
            store.run('approve', r1['id'], v1, '0' * 64)
        except Refused as exc:
            print(f'    refused: {exc}')
            trace['wrong_digest'] = str(exc)

        choice = decide('v1', r1)
        say('4 Human decision', f'The operator reviews commit and fingerprint, then decides: {choice}.')
        trace['v1'] = store.run(choice, r1['id'], v1, r1['digest'])['status']
        if trace['v1'] == 'approved':
            say('5 Release', 'Only the approved bytes are activated. A receipt records what was installed.')
            receipt = store.run('apply', r1['id'], v1, r1['digest'], None)
            print(f'    receipt: {receipt["file_count"]} file(s), manifest {receipt["manifest"][:16]}…')
            print(f'    verify: {store.run("verify", "demo")["status"]}')
            trace['active'] = r1['id']

        say('1 Git', 'The assistant proposes a second version.')
        v2 = commit(repo, 'print("hello from v2")\n', 'feat: second version')
        r2 = store.run('stage', str(repo), 'demo', v2)
        choice = decide('v2', r2)
        say('4 Human decision', f'New commit, new fingerprint, new decision: {choice}.')
        trace['v2'] = store.run(choice, r2['id'], v2, r2['digest'])['status']
        if trace['v2'] == 'approved':
            store.run('apply', r2['id'], v2, r2['digest'], trace.get('active'))
            trace['active'] = r2['id']
        else:
            print('    A refusal is final. The active version does not change.')

        if execute and trace.get('active'):
            say('6 Execution', 'Optional layer: run the active version once, inside the sandbox.')
            from run_approved import ExecutionStore
            ex = ExecutionStore(str(work / 'engine.db'))
            try:
                row = ex.db.execute('SELECT revision,digest FROM requests WHERE id=?', (trace['active'],)).fetchone()
                result = ex.execute_active(trace['active'], *row)
                print(f'    {result["status"]} · exit {result["returncode"]} · output sha256 {str(result["output_sha256"])[:16]}…')
                trace['execution'] = result['status']
            except Exception as exc:  # sandbox missing or running as root: explain, do not fall back
                print(f'    skipped: {exc}')
                trace['execution'] = 'skipped'
            finally:
                ex.close()

        say('7 Journal', 'Every step, including refusals, is in the operation journal:')
        events = store.db.execute('SELECT action,outcome,code FROM events ORDER BY seq').fetchall()
        for action, outcome, code in events:
            print(f'    {action:8} {outcome:7} {code}')
        trace['events'] = [list(e) for e in events]
        return trace
    finally:
        store.close()


def ask(label, request):
    answer = input(f'\n>>> Approve {label} (sha256 {request["digest"][:16]}…)? [y/N] ')
    return 'approve' if answer.strip().lower() in ('y', 'yes', 'o', 'oui') else 'reject'


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--yes', action='store_true', help='Approve v1 and reject v2 without asking')
    parser.add_argument('--execute', action='store_true', help='Also run the active version in the sandbox (R4)')
    parser.add_argument('--keep', action='store_true', help='Keep the work directory (to open it with dashboard.py)')
    args = parser.parse_args()
    decide = (lambda label, _req: 'approve' if label == 'v1' else 'reject') if args.yes else ask
    work = tempfile.mkdtemp(prefix='potato-walkthrough-')
    try:
        run(work, decide, args.execute)
    finally:
        if args.keep:
            print(f'\nKept {work}. Try: python3 dashboard.py --db {os.path.join(work, "engine.db")}')
        else:
            shutil.rmtree(work)


if __name__ == '__main__':
    main()
