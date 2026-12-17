import base64
import http.client
import sqlite3
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.parse import urlencode
from audit import AuditedStore
from console import make_server
from test_core import archive


class ConsoleTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name)/'state.db'
        self.store = AuditedStore(self.db)
        self.addCleanup(self.store.close)
        self.req = self.store.stage('demo','a'*40,archive('app/<img src=x>.py'))
        self.server = make_server(self.db,0,'test-secret')
        self.thread = threading.Thread(target=self.server.serve_forever,daemon=True)
        self.thread.start()
        self.addCleanup(self.stop)

    def stop(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def call(self,method='GET',path='/',data=None,auth=True,host=None,origin=None):
        conn = http.client.HTTPConnection('127.0.0.1',self.server.server_port,timeout=5)
        headers={'Host':host or self.server.host_header}
        if auth: headers['Authorization']='Basic '+base64.b64encode(b'operator:test-secret').decode()
        if data is not None:
            headers.update({'Content-Type':'application/x-www-form-urlencoded','Origin':origin or 'http://'+self.server.host_header})
            data=urlencode(data)
        try:
            conn.request(method,path,body=data,headers=headers)
            result=conn.getresponse()
            return result.status,result.read().decode(),dict(result.getheaders())
        finally:
            conn.close()

    def action(self,action,**kw):
        data=dict(csrf=self.server.csrf,action=action,id=self.req['id'],revision=self.req['revision'],digest=self.req['digest'])
        data.update(kw)
        return self.call('POST','/action',data)

    def test_auth_and_host(self):
        self.assertEqual(self.call(auth=False)[0],401)
        self.assertEqual(self.call(host='evil.example')[0],403)
        self.assertEqual(self.call()[0],200)
        self.assertIn('no-store',self.call()[2]['Cache-Control'])

    def test_review_escaped_and_exact(self):
        status,body,headers=self.call(path='/request/'+self.req['id'])
        self.assertEqual(status,200)
        self.assertIn(self.req['digest'],body)
        self.assertIn('&lt;img src=x&gt;',body)
        self.assertNotIn('<img src=x>',body)
        self.assertIn("default-src 'none'",headers['Content-Security-Policy'])

    def test_csrf_origin_and_get_cannot_mutate(self):
        self.assertEqual(self.action('approve',csrf='bad')[0],403)
        data=dict(csrf=self.server.csrf,action='approve',id=self.req['id'],revision=self.req['revision'],digest=self.req['digest'])
        self.assertEqual(self.call('POST','/action',data,origin='http://evil.example')[0],403)
        self.assertEqual(self.call(path='/action')[0],404)
        self.assertEqual(self.store.db.execute('SELECT status FROM requests').fetchone()[0],'pending')

    def test_approval_activation_and_journal(self):
        self.assertEqual(self.action('approve')[0],303)
        self.assertEqual(self.action('apply',previous='none')[0],303)
        self.assertEqual(self.action('apply',previous='none')[0],409)
        self.assertEqual(self.call('POST','/action',dict(csrf=self.server.csrf,action='verify',project='demo'))[0],303)
        with sqlite3.connect(self.db) as db:
            self.assertEqual(db.execute('SELECT action,outcome FROM events ORDER BY seq').fetchall(),[('stage','ok'),('approve','ok'),('apply','ok'),('apply','failed'),('verify','ok')])
        self.assertIn('active',self.call()[1])
        self.assertIn('RELEASE_ALREADY_APPLIED',self.call()[1])

    def test_rejection_terminal_and_bad_digest(self):
        self.assertEqual(self.action('approve',digest='b'*64)[0],409)
        self.assertEqual(self.action('reject')[0],303)
        self.assertEqual(self.action('apply',previous='none')[0],409)
        self.assertEqual(self.action('approve')[0],409)
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM receipts').fetchone()[0],0)

    def test_failed_apply_does_not_log_success(self):
        self.assertEqual(self.action('approve')[0],303)
        self.store.db.execute("CREATE TRIGGER broken BEFORE INSERT ON receipts BEGIN SELECT RAISE(ABORT,'fixture'); END")
        self.assertEqual(self.action('apply',previous='none')[0],503)
        self.assertEqual(self.store.db.execute("SELECT outcome FROM events WHERE action='apply'").fetchall(),[('failed',)])
        self.assertEqual(self.store.db.execute('SELECT COUNT(*) FROM active_releases').fetchone()[0],0)
