"""Motion layer: render a video from an approved scene description.

The scene is data (app/scene.json), never code, so rendering it runs nothing
the operator did not see. Only the active, approved and verified release of a
project is rendered; each render leaves a receipt and a journal event.

    python3 motion.py --db engine.db render PROJECT OUT_DIR
    python3 motion.py demo OUT_DIR        # full loop in a throwaway directory

Scene format (all numbers, linear motion between keyframes):

    {"width": 320, "height": 180, "fps": 24, "duration": 2,
     "background": [16, 16, 43],
     "shapes": [{"type": "circle", "color": [198, 244, 50],
                 "keys": [{"t": 0, "x": 40, "y": 90, "size": 20},
                          {"t": 2, "x": 280, "y": 90, "size": 40}]}]}
"""
import argparse
import hashlib
import json
import shutil
import struct
import subprocess
import time
import zlib
from pathlib import Path

from audit import AuditedStore
from core import ID, Refused

MAX_W, MAX_H, MAX_FRAMES, MAX_SHAPES = 640, 360, 480, 32
SCENE = 'app/scene.json'


def _num(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not low <= value <= high:
        raise Refused('SCENE_INVALID')
    return value


def _color(value):
    if not isinstance(value, list) or len(value) != 3:
        raise Refused('SCENE_INVALID')
    return bytes(int(_num(c, 0, 255)) for c in value)


def parse_scene(raw):
    """Strict validation: unknown keys, wrong types or oversize scenes are refused."""
    try:
        scene = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise Refused('SCENE_INVALID') from None
    if not isinstance(scene, dict) or set(scene) != {'width', 'height', 'fps', 'duration', 'background', 'shapes'}:
        raise Refused('SCENE_INVALID')
    w, h = int(_num(scene['width'], 16, MAX_W)), int(_num(scene['height'], 16, MAX_H))
    fps, duration = int(_num(scene['fps'], 1, 60)), _num(scene['duration'], 0.1, 60)
    frames = round(fps * duration)
    if frames > MAX_FRAMES or not isinstance(scene['shapes'], list) or len(scene['shapes']) > MAX_SHAPES:
        raise Refused('SCENE_TOO_LARGE')
    shapes = []
    for shape in scene['shapes']:
        if (not isinstance(shape, dict) or set(shape) != {'type', 'color', 'keys'}
                or shape['type'] not in ('rect', 'circle') or not isinstance(shape['keys'], list)
                or not 1 <= len(shape['keys']) <= 64):
            raise Refused('SCENE_INVALID')
        keys = []
        for key in shape['keys']:
            if not isinstance(key, dict) or set(key) != {'t', 'x', 'y', 'size'}:
                raise Refused('SCENE_INVALID')
            keys.append((_num(key['t'], 0, 60), _num(key['x'], -MAX_W, 2 * MAX_W),
                         _num(key['y'], -MAX_H, 2 * MAX_H), _num(key['size'], 0, MAX_W)))
        if any(a[0] >= b[0] for a, b in zip(keys, keys[1:])):
            raise Refused('SCENE_INVALID')
        shapes.append((shape['type'], _color(shape['color']), keys))
    return {'w': w, 'h': h, 'fps': fps, 'frames': frames, 'bg': _color(scene['background']), 'shapes': shapes}


def _at(keys, t):
    if t <= keys[0][0]:
        return keys[0][1:]
    for (t0, *a), (t1, *b) in zip(keys, keys[1:]):
        if t <= t1:
            k = (t - t0) / (t1 - t0)
            return tuple(p + (q - p) * k for p, q in zip(a, b))
    return keys[-1][1:]


def render_frame(scene, index):
    w, h = scene['w'], scene['h']
    rows = [bytearray(scene['bg'] * w) for _ in range(h)]
    t = index / scene['fps']
    for kind, color, keys in scene['shapes']:
        x, y, size = _at(keys, t)
        r = size / 2
        for row in range(max(0, int(y - r)), min(h, int(y + r) + 1)):
            if kind == 'rect':
                half = r
            else:
                d = r * r - (row + 0.5 - y) ** 2
                if d < 0:
                    continue
                half = d ** 0.5
            x0, x1 = max(0, int(x - half)), min(w, int(x + half) + 1)
            if x0 < x1:
                rows[row][3 * x0:3 * x1] = color * (x1 - x0)
    return rows


def png(rows, w, h):
    chunk = lambda tag, data: struct.pack('>I', len(data)) + tag + data + struct.pack('>I', zlib.crc32(tag + data))
    raw = b''.join(b'\x00' + bytes(r) for r in rows)
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw, 6)) + chunk(b'IEND', b''))


class MotionStore(AuditedStore):
    def __init__(self, path):
        super().__init__(path)
        self.db.execute('''CREATE TABLE IF NOT EXISTS motion_renders (
            seq INTEGER PRIMARY KEY, request_id TEXT NOT NULL, scene_sha256 TEXT NOT NULL,
            frames INTEGER NOT NULL, frames_sha256 TEXT NOT NULL, video TEXT, finished INTEGER NOT NULL)''')
        self.db.commit()

    def render(self, project, out_dir):
        if not isinstance(project, str) or not ID.fullmatch(project):
            raise Refused('INVALID_IDENTITY')
        try:
            with self.db:
                self.db.execute('BEGIN')
                receipt = self._verify(project)  # active + approved + bytes unchanged
                files = self._files(receipt['id'])
            if SCENE not in files:
                raise Refused('SCENE_MISSING')
            scene = parse_scene(files[SCENE])
        except Refused as exc:
            self.record('render', 'failed', None, str(exc))
            raise
        out = Path(out_dir)
        out.mkdir(parents=True, exist_ok=True)
        frames_hash = hashlib.sha256()
        for i in range(scene['frames']):
            rows = render_frame(scene, i)
            frames_hash.update(b''.join(rows))
            (out / f'frame_{i:04d}.png').write_bytes(png(rows, scene['w'], scene['h']))
        video = None
        if shutil.which('ffmpeg'):
            target = out / f'{project}.mp4'
            done = subprocess.run(['ffmpeg', '-loglevel', 'error', '-y', '-framerate', str(scene['fps']),
                                   '-i', str(out / 'frame_%04d.png'), '-pix_fmt', 'yuv420p', str(target)])
            video = target.name if done.returncode == 0 else None
        result = {'id': receipt['id'], 'revision': receipt['revision'], 'project': project,
                  'scene_sha256': hashlib.sha256(files[SCENE]).hexdigest(), 'frames': scene['frames'],
                  'frames_sha256': frames_hash.hexdigest(), 'video': video}
        with self.db:
            self.db.execute('INSERT INTO motion_renders VALUES(NULL,?,?,?,?,?,?)',
                            (result['id'], result['scene_sha256'], result['frames'],
                             result['frames_sha256'], video, int(time.time())))
            self.db.execute("INSERT INTO events VALUES(NULL,CAST(strftime('%s','now') AS INTEGER),'render','ok',?,'RENDERED')",
                            (result['id'],))
        return result


DEMO_SCENE = {
    'width': 320, 'height': 180, 'fps': 24, 'duration': 2, 'background': [21, 16, 43],
    'shapes': [
        {'type': 'rect', 'color': [60, 40, 110], 'keys': [{'t': 0, 'x': 160, 'y': 360, 'size': 400}]},
        {'type': 'circle', 'color': [198, 244, 50],
         'keys': [{'t': 0, 'x': 30, 'y': 120, 'size': 24}, {'t': 1, 'x': 160, 'y': 50, 'size': 40},
                  {'t': 2, 'x': 290, 'y': 120, 'size': 24}]},
    ],
}


def demo(out_dir):
    """Assistant commits a scene, a human approves it, Motion renders only that."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / 'repo'
        (repo / 'app').mkdir(parents=True)
        (repo / 'app' / 'scene.json').write_text(json.dumps(DEMO_SCENE), encoding='utf-8')
        # Engine's core expects at least one Python source in app/; this one is never run by Motion.
        (repo / 'app' / 'main.py').write_text('print("Motion project: see scene.json")\n', encoding='utf-8')
        git = lambda *a: subprocess.run(['git', '-C', str(repo), *a], check=True, capture_output=True, text=True).stdout.strip()
        git('init', '-q')
        git('add', 'app')
        git('-c', 'user.name=AI assistant', '-c', 'user.email=assistant@example.invalid', 'commit', '-qm', 'scene')
        revision = git('rev-parse', 'HEAD')
        store = MotionStore(str(Path(tmp) / 'engine.db'))
        try:
            req = store.run('stage', str(repo), 'clip', revision)
            try:
                store.render('clip', out_dir)
            except Refused as exc:
                print(f'Before approval, render refused: {exc}')
            store.run('approve', req['id'], revision, req['digest'])
            store.run('apply', req['id'], revision, req['digest'], None)
            result = store.render('clip', out_dir)
            print(json.dumps(result, indent=2))
            return result
        finally:
            store.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--db')
    sub = parser.add_subparsers(dest='command', required=True)
    r = sub.add_parser('render')
    r.add_argument('project')
    r.add_argument('out_dir')
    d = sub.add_parser('demo')
    d.add_argument('out_dir')
    args = parser.parse_args()
    if args.command == 'demo':
        demo(args.out_dir)
        return 0
    if not args.db:
        parser.error('--db is required for render')
    store = MotionStore(args.db)
    try:
        print(json.dumps(store.render(args.project, args.out_dir), sort_keys=True))
        return 0
    except Refused as exc:
        parser.exit(2, f'Refused: {exc}\n')
    finally:
        store.close()


if __name__ == '__main__':
    raise SystemExit(main())
