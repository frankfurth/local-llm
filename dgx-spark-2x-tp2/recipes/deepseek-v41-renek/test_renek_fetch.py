"""Offline tests for renek_fetch.py (local HTTP servers stand in for Hugging Face and the registry)."""
import hashlib
import http.server
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path

os.environ['RENEK_MIBS'] = '1000'
import renek_fetch as rf

FILES = {'big.safetensors': os.urandom(3 * 1024**2 + 17), 'config.json': b'{"a": 1}\n'}


class Handler(http.server.BaseHTTPRequestHandler):
    calls = []

    def do_GET(self):
        name = self.path.rsplit('/', 1)[-1]
        data = FILES[name]
        start = int(self.headers.get('Range', 'bytes=0-')[6:].rstrip('-'))
        self.calls.append((name, start))
        self.send_response(206 if start else 200)
        self.send_header('Content-Length', str(len(data) - start))
        self.end_headers()
        self.wfile.write(data[start:])

    def log_message(self, *args):
        pass


class FetchTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        rf.BASE = f'http://127.0.0.1:{cls.server.server_port}'

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        big = FILES['big.safetensors']
        cfg = FILES['config.json']
        self.manifest = {'repo': 'o/r', 'revision': 'abc', 'total_bytes': len(big) + len(cfg), 'files': [
            {'name': 'big.safetensors', 'size': len(big), 'sha256': hashlib.sha256(big).hexdigest(), 'git_oid': None},
            {'name': 'config.json', 'size': len(cfg), 'sha256': None,
             'git_oid': hashlib.sha1(b'blob %d\0' % len(cfg) + cfg).hexdigest()}]}
        (self.root / 'manifest.json').write_text(json.dumps(self.manifest))
        Handler.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def test_downloads_verifies_and_marks_complete(self):
        rf.download(self.root, 2)
        for name, data in FILES.items():
            self.assertEqual((self.root / 'weights' / name).read_bytes(), data)
        self.assertTrue((self.root / 'PACKET_COMPLETE').exists())

    def test_resumes_partial_file_with_range_and_full_hash(self):
        part = self.root / 'weights' / 'big.safetensors.part'
        part.parent.mkdir()
        part.write_bytes(FILES['big.safetensors'][:1000])
        rf.download(self.root, 1)
        self.assertIn(('big.safetensors', 1000), Handler.calls)
        self.assertEqual((self.root / 'weights' / 'big.safetensors').read_bytes(), FILES['big.safetensors'])

    def test_wrong_hash_discards_part_and_fails(self):
        self.manifest['files'][0]['sha256'] = '0' * 64
        (self.root / 'manifest.json').write_text(json.dumps(self.manifest))
        with self.assertRaises(RuntimeError):
            rf.download(self.root, 1)
        self.assertFalse((self.root / 'weights' / 'big.safetensors').exists())
        self.assertFalse((self.root / 'weights' / 'big.safetensors.part').exists())
        self.assertFalse((self.root / 'PACKET_COMPLETE').exists())

    def test_registry_blobs_use_entry_url_and_own_dir(self):
        self.manifest['dir'] = 'oci/blobs/sha256'
        for e in self.manifest['files']:
            e['url'] = f"{rf.BASE}/v2/x/blobs/{e['name']}"
        (self.root / 'manifest.json').write_text(json.dumps(self.manifest))
        rf.download(self.root, 2)
        self.assertEqual((self.root / 'oci/blobs/sha256/big.safetensors').read_bytes(), FILES['big.safetensors'])

    # Manifest paths must stay inside the package
    def _foreign(self):
        other = tempfile.TemporaryDirectory()
        self.addCleanup(other.cleanup)
        victim = Path(other.name) / 'config.json'
        victim.write_bytes(b'foreign')
        return Path(other.name), victim

    def _expect_refused(self, name, victim):
        self.manifest['files'][1]['name'] = name
        (self.root / 'manifest.json').write_text(json.dumps(self.manifest))
        with self.assertRaises(ValueError):
            rf.download(self.root, 1)
        self.assertEqual(victim.read_bytes(), b'foreign')
        self.assertEqual(Handler.calls, [])

    def test_absolute_manifest_path_is_refused(self):
        _, victim = self._foreign()
        self._expect_refused(str(victim), victim)

    def test_dotdot_manifest_path_is_refused(self):
        other, victim = self._foreign()
        self._expect_refused(os.path.relpath(victim, self.root / 'weights'), victim)

    def test_symlink_out_of_package_is_refused(self):
        other, victim = self._foreign()
        (self.root / 'weights').symlink_to(other)
        self._expect_refused('config.json', victim)

    def test_foreign_oversized_part_is_not_deleted(self):
        other, _ = self._foreign()
        part = other / 'big.safetensors.part'
        part.write_bytes(b'x' * (len(FILES['big.safetensors']) + 1))
        (self.root / 'weights').symlink_to(other)
        with self.assertRaises(ValueError):
            rf.download(self.root, 1)
        self.assertTrue(part.exists())

    # Skip only with a matching hash in the marker; PACKET_COMPLETE only after verification
    def test_marker_without_matching_hash_is_not_trusted(self):
        w = self.root / 'weights'
        w.mkdir()
        (w / 'big.safetensors').write_bytes(b'B' * len(FILES['big.safetensors']))
        (self.root / 'verified').mkdir()
        (self.root / 'verified' / 'big.safetensors.json').write_text('{}')
        rf.download(self.root, 1)
        self.assertEqual((w / 'big.safetensors').read_bytes(), FILES['big.safetensors'])
        self.assertTrue((self.root / 'PACKET_COMPLETE').exists())

    def test_file_changed_after_verification_is_fetched_again(self):
        rf.download(self.root, 2)
        f = self.root / 'weights' / 'big.safetensors'
        f.write_bytes(b'C' * len(FILES['big.safetensors']))
        rf.download(self.root, 2)
        self.assertEqual(f.read_bytes(), FILES['big.safetensors'])

    def test_failed_rerun_withdraws_old_complete_marker(self):
        (self.root / 'PACKET_COMPLETE').write_text('old\n')
        self.manifest['files'][0]['sha256'] = '0' * 64
        (self.root / 'manifest.json').write_text(json.dumps(self.manifest))
        with self.assertRaises(RuntimeError):
            rf.download(self.root, 1)
        self.assertFalse((self.root / 'PACKET_COMPLETE').exists())

    def test_hash_direct_matches_hashlib(self):
        p = self.root / 'x.bin'
        p.write_bytes(FILES['big.safetensors'])
        out = self.root / 'h.json'
        try:
            rf.hash_direct(out, [str(p)])
        except OSError:
            self.skipTest('O_DIRECT not available on this file system')
        self.assertEqual(json.loads(out.read_text())[str(p)]['sha256'],
                         hashlib.sha256(FILES['big.safetensors']).hexdigest())


# A freshly built image package is a complete OCI layout plus a `docker save` style manifest.json
CONFIG = b'{"rootfs": {"type": "layers"}}'
LAYER = os.urandom(4096)
IMG = {'schemaVersion': 2, 'mediaType': 'application/vnd.docker.distribution.manifest.v2+json',
       'config': {'digest': 'sha256:' + hashlib.sha256(CONFIG).hexdigest(), 'size': len(CONFIG)},
       'layers': [{'digest': 'sha256:' + hashlib.sha256(LAYER).hexdigest(), 'size': len(LAYER)}]}
IMG_RAW = json.dumps(IMG).encode()
IMG_DIGEST = 'sha256:' + hashlib.sha256(IMG_RAW).hexdigest()
BLOBS = {IMG['config']['digest']: CONFIG, IMG['layers'][0]['digest']: LAYER}


class Registry(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith('/token'):
            data = b'{"token": "anonymous"}'
        elif '/manifests/' in self.path:
            data = IMG_RAW
        else:
            data = BLOBS[self.path.rsplit('/', 1)[-1]]
        start = int(self.headers.get('Range', 'bytes=0-')[6:].rstrip('-'))
        self.send_response(206 if start else 200)
        self.send_header('Content-Length', str(len(data) - start))
        self.end_headers()
        self.wfile.write(data[start:])

    def log_message(self, *args):
        pass


class ImageLoadTest(unittest.TestCase):
    def test_generated_layout_is_loadable(self):
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Registry)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        old, rf.REGISTRY = rf.REGISTRY, f'http://127.0.0.1:{server.server_port}'
        self.addCleanup(setattr, rf, 'REGISTRY', old)
        with tempfile.TemporaryDirectory() as tmp:
            img = Path(tmp) / 'image'
            rf.build_image_manifest(img, 'o/r', IMG_DIGEST, 'v1')
            rf.download(img, 1)
            oci = img / 'oci'
            self.assertTrue((img / 'PACKET_COMPLETE').exists())
            self.assertTrue((oci / 'oci-layout').exists())
            index = json.loads((oci / 'index.json').read_text())
            self.assertEqual(index['manifests'][0]['digest'], IMG_DIGEST)
            saved = json.loads((oci / 'manifest.json').read_text())
            self.assertEqual(saved[0]['RepoTags'], ['ghcr.io/o/r:v1'])
            for ref in [saved[0]['Config'], *saved[0]['Layers']]:
                self.assertTrue((oci / ref).is_file(), ref)


if __name__ == '__main__':
    unittest.main()
