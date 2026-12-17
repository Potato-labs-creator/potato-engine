import json
import subprocess
import tempfile
import unittest
from pathlib import Path

import motion
from core import Refused


class MotionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.repo = self.tmp / 'repo'
        (self.repo / 'app').mkdir(parents=True)
        self.git('init', '-q')
        self.store = motion.MotionStore(str(self.tmp / 'engine.db'))
        self.addCleanup(self.store.close)

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.repo), *args], check=True,
                              capture_output=True, text=True).stdout.strip()

    def release(self, scene, approve=True):
        (self.repo / 'app' / 'scene.json').write_text(scene if isinstance(scene, str) else json.dumps(scene))
        (self.repo / 'app' / 'main.py').write_text('print(1)\n')
        self.git('add', 'app')
        self.git('-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 's')
        rev = self.git('rev-parse', 'HEAD')
        req = self.store.run('stage', str(self.repo), 'clip', rev)
        if approve:
            self.store.run('approve', req['id'], rev, req['digest'])
            self.store.run('apply', req['id'], rev, req['digest'], None)
        return req

    def test_refused_without_approval(self):
        self.release(motion.DEMO_SCENE, approve=False)
        with self.assertRaises(Refused):
            self.store.render('clip', self.tmp / 'out')
        self.assertFalse((self.tmp / 'out').exists())

    def test_render_is_reproducible_and_journaled(self):
        self.release(motion.DEMO_SCENE)
        a = self.store.render('clip', self.tmp / 'a')
        b = self.store.render('clip', self.tmp / 'b')
        self.assertEqual(a['frames'], 48)
        self.assertEqual(a['frames_sha256'], b['frames_sha256'])
        self.assertTrue((self.tmp / 'a' / 'frame_0047.png').read_bytes().startswith(b'\x89PNG'))
        codes = [r[0] for r in self.store.db.execute("SELECT code FROM events WHERE action='render'")]
        self.assertEqual(codes, ['RENDERED', 'RENDERED'])

    def test_tampered_release_is_refused(self):
        req = self.release(motion.DEMO_SCENE)
        self.store.db.execute("UPDATE release_files SET content=? WHERE path='app/scene.json'", (b'{}',))
        self.store.db.commit()
        with self.assertRaises(Refused):
            self.store.render('clip', self.tmp / 'out')

    def test_invalid_scene_refused_after_approval(self):
        self.release('{"width": 320}')
        with self.assertRaises(Refused) as ctx:
            self.store.render('clip', self.tmp / 'out')
        self.assertEqual(str(ctx.exception), 'SCENE_INVALID')

    def test_scene_limits(self):
        big = dict(motion.DEMO_SCENE, fps=60, duration=60)
        with self.assertRaises(Refused):
            motion.parse_scene(json.dumps(big).encode())
        extra = dict(motion.DEMO_SCENE, script='rm -rf /')
        with self.assertRaises(Refused):
            motion.parse_scene(json.dumps(extra).encode())


if __name__ == '__main__':
    unittest.main()
