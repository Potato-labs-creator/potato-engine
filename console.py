"""Loopback-only single-operator preview. Never expose through a proxy."""
import argparse
import base64
import hmac
import secrets
import sqlite3
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs
from audit import AuditedStore
from core import DIGEST, Refused
from release import digest_of, files_of, valid

CSS = '''body{font:15px system-ui,sans-serif;background:#f4f6f8;color:#182330;margin:0}main{max-width:980px;margin:auto;padding:24px}header{background:#172536;color:white;padding:22px;border-radius:12px}section,article{background:white;border:1px solid #dce1e7;border-radius:10px;padding:16px;margin:12px 0}h1,h2,h3{margin:0 0 12px}small{color:#64748b}code{overflow-wrap:anywhere}button{background:#2356a0;color:white;border:0;border-radius:6px;padding:10px 16px;margin:5px 5px 5px 0;cursor:pointer}button.reject{background:#8c3441}form{display:inline}a{color:#2356a0}table{width:100%;border-collapse:collapse;table-layout:fixed}td,th{text-align:left;padding:8px;border-bottom:1px solid #ddd;overflow-wrap:anywhere}.ok{color:#17643b}.failed{color:#a12738}@media(max-width:600px){main{padding:10px}td,th{padding:5px;font-size:12px}}'''


def esc(value):
    return escape(str(value), quote=True)


def form(csrf, action, **fields):
    inputs = ''.join(f'<input type="hidden" name="{esc(k)}" value="{esc(v)}">'
                     for k, v in dict(csrf=csrf, action=action, **fields).items())
    return f'<form method="post" action="/action">{inputs}<button class="{esc(action)}">{esc(action.title())}</button></form>'


def page(store, csrf, path):
    requests, active, events = store.snapshot()
    body = '<header><h1>Potato Engine</h1>Local operator console · approved release registry</header>'
    if path == '/':
        body += '<section><h2>Requests</h2><small>Stage a Git revision using the CLI. Review it here before deciding.</small>'
        for ident, project, rev, digest, status, current, receipt in requests:
            state = ('active' if current == ident else 'released') if receipt else status
            body += f'<article><h3>{esc(project)} · {esc(state)}</h3><code>{esc(rev)}</code><p><a href="/request/{esc(ident)}">Review request and hashes</a></p></article>'
        body += '</section><section><h2>Active releases</h2>'
        for project, ident in active:
            body += f'<p>{esc(project)} · <a href="/request/{esc(ident)}">{esc(ident[:12])}</a> {form(csrf,"verify",project=project)}</p>'
        body += '</section><section><h2>Operation journal</h2><small>Latest 100 recorded events; pre-R3 activity is not backfilled.</small><table><tr><th>Seq / UTC epoch</th><th>Action</th><th>Result</th><th>Request / code</th></tr>'
        for seq, ts, action, outcome, ident, code in events:
            body += f'<tr><td>{esc(seq)} / {esc(ts)}</td><td>{esc(action)}</td><td class="{esc(outcome)}">{esc(outcome)}</td><td>{esc((ident or "")[:12])} {esc(code)}</td></tr>'
        body += '</table></section>'
    else:
        ident = path.removeprefix('/request/')
        if not path.startswith('/request/') or not valid(DIGEST, ident):
            raise Refused('NOT_FOUND')
        row = store.db.execute('SELECT project,revision,digest,payload,status FROM requests WHERE id=?',(ident,)).fetchone()
        if not row:
            raise Refused('NOT_FOUND')
        project, rev, digest, raw, status = row
        if digest_of(raw) != digest or digest_of(f'{project}:{rev}:{digest}'.encode('ascii')) != ident:
            raise Refused('ARTIFACT_DRIFT')
        files = files_of(raw)
        current = store._active(project)
        receipt = store.db.execute('SELECT 1 FROM receipts WHERE request_id=?',(ident,)).fetchone()
        fields = dict(id=ident, revision=rev, digest=digest)
        body += f'<p><a href="/">Back to console</a></p><section><h2>{esc(project)} · {esc(status)}</h2><p>Request: <code>{esc(ident)}</code></p><p>Commit: <code>{esc(rev)}</code></p><p>Archive SHA-256: <code>{esc(digest)}</code></p><p>Current active: <code>{esc(current or "none")}</code></p><p>Review the exact commit in Git before approval.</p><table><tr><th>File</th><th>Bytes</th><th>SHA-256</th></tr>'
        for name, data in sorted(files.items()):
            body += f'<tr><td>{esc(name)}</td><td>{len(data)}</td><td><code>{digest_of(data)}</code></td></tr>'
        body += '</table>'
        if status == 'pending':
            body += form(csrf,'approve',**fields)+form(csrf,'reject',**fields)
        if status == 'approved' and not receipt:
            body += form(csrf,'apply',previous=current or 'none',**fields)
        if receipt:
            body += '<h3>Stored receipt</h3>' + ''.join(f'<p>{esc(k)}: <code>{esc(v)}</code></p>' for k,v in store._receipt(ident).items())
        body += '</section>'
    return '<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Potato Engine</title><style>'+CSS+'</style><main>'+body+'</main></html>'


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def log_message(self, *_):
        pass

    def reply(self, status, body='', **headers):
        raw = body.encode('utf-8')
        self.send_response(status)
        for key, value in {'Content-Type':'text/html; charset=utf-8','Content-Length':str(len(raw)),
                           'Cache-Control':'no-store','X-Content-Type-Options':'nosniff',
                           'Referrer-Policy':'no-referrer','X-Frame-Options':'DENY',
                           'Content-Security-Policy':"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'", **headers}.items():
            self.send_header(key,value)
        self.end_headers()
        self.wfile.write(raw)

    def authorized(self):
        if self.headers.get_all('Host') != [self.server.host_header]:
            self.reply(403,'Invalid host'); return False
        auth = self.headers.get('Authorization','')
        if not hmac.compare_digest(auth.encode('utf-8'),self.server.auth):
            self.reply(401,'Authentication required',**{'WWW-Authenticate':'Basic realm="Potato local"'}); return False
        return True

    def do_GET(self):
        if not self.authorized(): return
        store = None
        try:
            store = AuditedStore(self.server.db_path)
            self.reply(200,page(store,self.server.csrf,self.path))
        except Refused as exc:
            self.reply(404 if str(exc)=='NOT_FOUND' else 409,esc(exc))
        except (sqlite3.Error,OSError):
            self.reply(503,'Local storage unavailable')
        finally:
            if store is not None:
                store.close()

    def do_POST(self):
        if not self.authorized(): return
        if (self.path != '/action' or self.headers.get_all('Origin') != ['http://'+self.server.host_header]
                or self.headers.get_content_type() != 'application/x-www-form-urlencoded'
                or self.headers.get('Transfer-Encoding') is not None):
            self.reply(403,'Invalid action origin or content'); return
        try:
            lengths = self.headers.get_all('Content-Length')
            if not lengths or len(lengths)!=1 or not 0<int(lengths[0])<=4096: raise ValueError()
            raw = self.rfile.read(int(lengths[0]))
            if len(raw) != int(lengths[0]): raise ValueError()
            data = parse_qs(raw.decode('utf-8'),strict_parsing=True,max_num_fields=7,keep_blank_values=True)
            if any(len(v)!=1 for v in data.values()): raise ValueError()
            fields = {k:v[0] for k,v in data.items()}
            if not hmac.compare_digest(fields.pop('csrf','').encode('utf-8'),self.server.csrf.encode('ascii')):
                self.reply(403,'Invalid CSRF token'); return
            action = fields.pop('action','')
            keys = {'approve':('id','revision','digest'),'reject':('id','revision','digest'),
                    'apply':('id','revision','digest','previous'),'verify':('project',)}.get(action)
            if keys is None or set(fields)!=set(keys): raise ValueError()
            args = [fields[k] for k in keys]
            if action=='apply' and args[-1]=='none': args[-1]=None
        except (ValueError,UnicodeError,TimeoutError):
            self.reply(400,'Invalid form'); return
        store = None
        try:
            store = AuditedStore(self.server.db_path)
            store.run(action,*args)
            self.reply(303,Location='/')
        except Refused as exc:
            self.reply(409,esc(exc)+' <a href="/">Back</a>')
        except (sqlite3.Error,OSError):
            self.reply(503,'Local storage unavailable')
        finally:
            if store is not None:
                store.close()


def make_server(db_path,port,token):
    server = HTTPServer(('127.0.0.1',port),Handler)
    server.db_path = db_path
    server.host_header = f'127.0.0.1:{server.server_port}'
    server.auth = b'Basic '+base64.b64encode(('operator:'+token).encode('ascii'))
    server.csrf = secrets.token_urlsafe(32)
    return server


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',required=True)
    parser.add_argument('--port',type=int,default=8765)
    args=parser.parse_args()
    token=secrets.token_urlsafe(32)
    with make_server(args.db,args.port,token) as server:
        print(f'Open http://{server.host_header}/ · user: operator · password: {token}',flush=True)
        server.serve_forever()


if __name__=='__main__':
    main()
