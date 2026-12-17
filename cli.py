"""Local approval and release CLI; candidate code is never executed."""
import argparse
import json
import sqlite3
from core import Refused
from git_source import SourceRefused
from audit import AuditedStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db', required=True, help='Private local SQLite database')
    sub = parser.add_subparsers(dest='command', required=True)
    stage = sub.add_parser('stage')
    stage.add_argument('repository')
    stage.add_argument('project')
    stage.add_argument('revision')
    decide = sub.add_parser('decide')
    apply = sub.add_parser('apply')
    for command in (decide, apply):
        command.add_argument('id')
        command.add_argument('revision')
        command.add_argument('digest')
    decide.add_argument('action', choices=('approve', 'reject'))
    apply.add_argument('--previous', required=True, help='Active request ID, or none')
    verify = sub.add_parser('verify')
    verify.add_argument('project')
    args = parser.parse_args()
    store = None
    try:
        store = AuditedStore(args.db)
        if args.command == 'stage':
            result = store.run('stage', args.repository, args.project, args.revision)
        elif args.command == 'decide':
            result = {'id': args.id, 'revision': args.revision, 'digest': args.digest,
                      'status': store.run(args.action, args.id, args.revision, args.digest)['status']}
        elif args.command == 'apply':
            result = store.run('apply', args.id, args.revision, args.digest,
                                 None if args.previous == 'none' else args.previous)
        else:
            result = store.run('verify', args.project)
        print(json.dumps(result, sort_keys=True))
    except (Refused, SourceRefused) as exc:
        parser.exit(2, f'Refused: {exc}\n')
    except (OSError, sqlite3.Error):
        parser.exit(2, 'Local storage or source error\n')
    finally:
        if store is not None:
            store.close()


if __name__ == '__main__':
    main()
