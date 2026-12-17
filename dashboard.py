"""Control layer: a read-only, loopback-only status page for the host and Engine.

It opens the Engine database in SQLite read-only mode, so it cannot approve,
reject, activate or run anything. It is an example of a layer added on top of
the core without widening its rights.

    python3 dashboard.py --db engine.db           # http://127.0.0.1:8766/
    python3 dashboard.py --db engine.db --once    # print the JSON snapshot
"""
import argparse
import json
import shutil
import sqlite3
import time
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path


def host_status(root='/'):
    """Basic health from /proc and the filesystem; no command is executed."""
    status = {'time': int(time.time())}
    try:
        status['load'] = [float(x) for x in Path('/proc/loadavg').read_text().split()[:3]]
        status['uptime_s'] = int(float(Path('/proc/uptime').read_text().split()[0]))
        mem = dict(line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines() if ':' in line)
        total, avail = (int(mem[k].split()[0]) * 1024 for k in ('MemTotal', 'MemAvailable'))
        status['memory'] = {'total': total, 'available': avail}
    except (OSError, KeyError, ValueError):
        status['proc'] = 'unavailable'
    disk = shutil.disk_usage(root)
    status['disk'] = {'total': disk.total, 'free': disk.free}
    return status


def open_readonly(db_path):
    if not Path(db_path).is_file():
        raise FileNotFoundError(db_path)
    return sqlite3.connect(f'{Path(db_path).resolve().as_uri()}?mode=ro', uri=True)


def engine_status(db):
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    out = {'requests': {}, 'pending': [], 'active': [], 'events': [], 'executions': []}
    if 'requests' in tables:
        out['requests'] = dict(db.execute('SELECT status,COUNT(*) FROM requests GROUP BY status'))
        out['pending'] = [dict(zip(('id', 'project', 'revision', 'digest'), r)) for r in db.execute(
            "SELECT id,project,revision,digest FROM requests WHERE status='pending' ORDER BY rowid DESC LIMIT 20")]
    if 'active_releases' in tables:
        out['active'] = [dict(zip(('project', 'id', 'revision'), r)) for r in db.execute(
            'SELECT a.project,a.request_id,r.revision FROM active_releases a JOIN requests r ON r.id=a.request_id ORDER BY a.project')]
    if 'events' in tables:
        out['events'] = [dict(zip(('seq', 'ts', 'action', 'outcome', 'code'), r)) for r in db.execute(
            'SELECT seq,ts,action,outcome,code FROM events ORDER BY seq DESC LIMIT 20')]
    if 'executions' in tables:
        out['executions'] = [{'id': i, 'result': json.loads(r) if r else None} for i, r in db.execute(
            'SELECT request_id,result FROM executions ORDER BY started DESC LIMIT 10')]
    return out


def snapshot(db_path):
    db = open_readonly(db_path)
    try:
        return {'host': host_status(), 'engine': engine_status(db)}
    finally:
        db.close()


def gib(n):
    return f'{n / 2**30:.1f} GiB'


def render(snap):
    e, h = snap['engine'], snap['host']
    rows = lambda items, keys: ''.join('<tr>' + ''.join(f'<td>{escape(str(i.get(k, ""))[:16])}</td>' for k in keys) + '</tr>' for i in items)
    mem = h.get('memory', {})
    return f'''<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Potato Control</title><style>body{{font:15px system-ui;margin:0;background:#f4f6f8}}main{{max-width:900px;margin:auto;padding:16px}}
section{{background:#fff;border:1px solid #dce1e7;border-radius:10px;padding:14px;margin:10px 0}}td,th{{padding:4px 8px;text-align:left}}</style>
<main><h1>Potato Control <small>read-only</small></h1>
<section><h2>Host</h2>Load {escape(str(h.get("load", "?")))} · memory available {gib(mem.get("available", 0))} / {gib(mem.get("total", 0))} · disk free {gib(h["disk"]["free"])} / {gib(h["disk"]["total"])}</section>
<section><h2>Waiting for a human decision ({len(e["pending"])})</h2><table><tr><th>Project</th><th>Commit</th><th>SHA-256</th></tr>{rows(e["pending"], ("project", "revision", "digest"))}</table>
<p><small>Decisions are made in the Engine console or CLI, never here.</small></p></section>
<section><h2>Active releases</h2><table><tr><th>Project</th><th>Commit</th></tr>{rows(e["active"], ("project", "revision"))}</table></section>
<section><h2>Latest events</h2><table><tr><th>#</th><th>Action</th><th>Result</th><th>Code</th></tr>{rows(e["events"], ("seq", "action", "outcome", "code"))}</table></section></main>'''


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.headers.get('Host') != self.server.host_header:
            return self.send_error(421)
        try:
            snap = snapshot(self.server.db_path)
        except (OSError, sqlite3.Error):
            return self.send_error(503, 'Engine database unavailable')
        if self.path == '/status.json':
            body, kind = json.dumps(snap).encode(), 'application/json'
        elif self.path == '/':
            body, kind = render(snap).encode(), 'text/html; charset=utf-8'
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header('Content-Type', kind)
        self.send_header('Content-Security-Policy', "default-src 'none'; style-src 'unsafe-inline'")
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        self.send_error(405)


def make_server(db_path, port=0):
    server = HTTPServer(('127.0.0.1', port), Handler)
    server.db_path = db_path
    server.host_header = f'127.0.0.1:{server.server_port}'
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db', required=True)
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--once', action='store_true')
    args = parser.parse_args()
    if args.once:
        print(json.dumps(snapshot(args.db), indent=2))
        return
    with make_server(args.db, args.port) as server:
        print(f'Open http://{server.host_header}/ (read-only)', flush=True)
        server.serve_forever()


if __name__ == '__main__':
    main()
