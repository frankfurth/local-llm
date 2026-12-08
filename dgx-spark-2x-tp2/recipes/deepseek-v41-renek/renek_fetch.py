#!/usr/bin/env python3
"""Download and verify a model or image package with a throttle, without growing the page cache.

On GB10 (DGX Spark) CPU and GPU share one memory pool and CUDA does not reclaim page cache; a plain
download next to a running server can push the server out of memory. This tool therefore writes every
file with fdatasync and POSIX_FADV_DONTNEED every 64 MiB and hashes while writing (no second read).

  renek_fetch.py manifest <dir> <hf-repo> <revision>             HF API -> <dir>/manifest.json
  renek_fetch.py image <dir> <ghcr-repo> <manifest-digest> <tag> registry -> <dir>/manifest.json (OCI layout)
  renek_fetch.py download <dir> [--workers 4] [--mibs 50]        fetch missing files into <dir>/<manifest.dir>
  renek_fetch.py hash <out.json> <file>...                       SHA-256 via O_DIRECT, throttled

Shared budget: --mibs (or RENEK_MIBS, default 50) MiB/s across all threads. While <dir>/PAUSE exists,
all threads wait. `download` writes <dir>/PACKET_COMPLETE only when every file matches the manifest
(size plus LFS SHA-256 or git blob id). Standard library only; public repositories, no token.

An image package is loaded with:  tar -C <dir>/oci -c . | docker load
"""
import hashlib
import json
import mmap
import os
import sys
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

CHUNK = 1024**2
FLUSH_EVERY = 64 * CHUNK
RATE = float(os.environ.get('RENEK_MIBS', '50')) * 1024**2
BASE = os.environ.get('RENEK_HF_BASE', 'https://huggingface.co')
REGISTRY = os.environ.get('RENEK_REGISTRY', 'https://ghcr.io')

_lock = threading.Lock()
_next = 0.0


def pace(size):
    global _next
    with _lock:
        now = time.monotonic()
        _next = max(now, _next) + size / RATE
        delay = _next - now
    time.sleep(delay)


def wait_pause(root):
    while (root / 'PAUSE').exists():
        time.sleep(10)


def log(msg):
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {msg}", flush=True)


def git_blob_sha1(path):
    h = hashlib.sha1(b'blob %d\0' % path.stat().st_size)
    with path.open('rb') as f:
        for block in iter(lambda: f.read(CHUNK), b''):
            h.update(block)
    return h.hexdigest()


def drop(fd, sync=True):
    if sync:
        os.fdatasync(fd)
    os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)


def build_manifest(root, repo, revision):
    url = f'{BASE}/api/models/{repo}/revision/{revision}?blobs=true'
    with urllib.request.urlopen(url, timeout=60) as r:
        info = json.load(r)
    if info['sha'] != revision:
        raise SystemExit(f"revision {info['sha']} instead of {revision}")
    files = []
    for s in info['siblings']:
        lfs = s.get('lfs') or {}
        files.append({'name': s['rfilename'], 'size': s['size'],
                      'sha256': lfs.get('sha256'), 'git_oid': None if lfs else s.get('blobId')})
    manifest = {'repo': repo, 'revision': revision, 'files': files,
                'total_bytes': sum(f['size'] for f in files)}
    root.mkdir(parents=True, exist_ok=True)
    (root / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n')
    log(f"manifest: {len(files)} files, {manifest['total_bytes']} bytes")


def build_image_manifest(root, repo, digest, tag):
    accept = 'application/vnd.docker.distribution.manifest.v2+json'
    req = urllib.request.Request(f'{REGISTRY}/v2/{repo}/manifests/{digest}',
                                 headers={'Authorization': 'Bearer ' + ghcr_token(repo), 'Accept': accept})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read()
    if 'sha256:' + hashlib.sha256(raw).hexdigest() != digest:
        raise SystemExit('manifest digest does not match')
    image = json.loads(raw)
    blobs = root / 'oci' / 'blobs' / 'sha256'
    blobs.mkdir(parents=True, exist_ok=True)
    (blobs / digest[7:]).write_bytes(raw)
    (root / 'oci' / 'oci-layout').write_text('{"imageLayoutVersion": "1.0.0"}\n')
    # Further tags of the same repo share layers: index and blob list are extended, not replaced.
    index_path = root / 'oci' / 'index.json'
    index = json.loads(index_path.read_text()) if index_path.exists() else {'schemaVersion': 2, 'manifests': []}
    index['manifests'] = [m for m in index['manifests'] if m['digest'] != digest] + [
        {'mediaType': accept, 'digest': digest, 'size': len(raw),
         'annotations': {'io.containerd.image.name': f'ghcr.io/{repo}:{tag}', 'org.opencontainers.image.ref.name': tag}}]
    index_path.write_text(json.dumps(index) + '\n')
    write_docker_manifest(root / 'oci', index)
    old = json.loads((root / 'manifest.json').read_text()) if (root / 'manifest.json').exists() else {'files': []}
    files = {f['name']: f for f in old['files']}
    for d in [image['config'], *image['layers']]:
        files[d['digest'][7:]] = {'name': d['digest'][7:], 'size': d['size'], 'sha256': d['digest'][7:], 'git_oid': None,
                                  'url': f"{REGISTRY}/v2/{repo}/blobs/{d['digest']}"}
    files = list(files.values())
    manifest = {'repo': repo, 'revision': ' '.join(m['digest'] for m in index['manifests']), 'dir': 'oci/blobs/sha256',
                'ghcr_repo': repo, 'files': files, 'total_bytes': sum(f['size'] for f in files)}
    (root / 'manifest.json').write_text(json.dumps(manifest, indent=1) + '\n')
    log(f"image manifest: {len(files)} blobs, {manifest['total_bytes']} bytes")


def write_docker_manifest(oci, index):
    """manifest.json in `docker save` format: Docker with the overlay2 store does not load a bare OCI layout."""
    entries = []
    for m in index['manifests']:
        image = json.loads((oci / 'blobs' / 'sha256' / m['digest'][7:]).read_text())
        entries.append({'Config': 'blobs/sha256/' + image['config']['digest'][7:],
                        'RepoTags': [m['annotations']['io.containerd.image.name']],
                        'Layers': ['blobs/sha256/' + d['digest'][7:] for d in image['layers']]})
    (oci / 'manifest.json').write_text(json.dumps(entries) + '\n')


def ghcr_token(repo):
    url = f'{REGISTRY}/token?scope=repository:{repo}:pull'
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)['token']


def verify(path, entry, sha256=None):
    if path.stat().st_size != entry['size']:
        return 'size'
    if entry['sha256']:
        return None if sha256 == entry['sha256'] else 'SHA-256'
    if entry['git_oid']:
        return None if git_blob_sha1(path) == entry['git_oid'] else 'Git-Blob'
    return 'no checksum in manifest'


def inside(root, rel):
    """Path from the manifest, only inside root: no absolute path, no '..', no symlink leading outside."""
    p = Path(rel)
    if not rel or p.is_absolute() or '..' in p.parts:
        raise ValueError(f'path outside the package: {rel!r}')
    base = os.path.realpath(root)
    target = Path(base) / p
    if not os.path.realpath(target).startswith(base + os.sep):
        raise ValueError(f'path leads out of the package: {rel!r}')
    return target


def paths(root, manifest, entry):
    for part in (manifest.get('dir', 'weights'), entry['name']):  # each part on its own, '/' would hide the error
        inside(root, part)
    rel = f"{manifest.get('dir', 'weights')}/{entry['name']}"
    return inside(root, rel), inside(root, rel + '.part'), inside(root, f"verified/{entry['name']}.json")


def verified(final, done, entry):
    """Trusted only if the marker carries the checksum of the current manifest and the file is unchanged since."""
    try:
        mark = json.loads(done.read_text())
        st = final.stat()
    except (OSError, ValueError):
        return False
    if mark.get('size') != entry['size'] or st.st_size != entry['size'] or mark.get('mtime_ns') != st.st_mtime_ns:
        return False
    if entry['sha256']:
        return mark.get('sha256') == entry['sha256']
    return bool(entry['git_oid']) and mark.get('git_oid') == entry['git_oid']


def fetch(root, manifest, entry):
    final, part, done = paths(root, manifest, entry)
    if verified(final, done, entry):
        return 0
    done.unlink(missing_ok=True)
    part.parent.mkdir(parents=True, exist_ok=True)
    h = hashlib.sha256()
    have = part.stat().st_size if part.exists() else 0
    if have > entry['size']:
        part.unlink()
        have = 0
    if have:  # hash the partial file again without keeping it in the page cache
        with part.open('rb') as f:
            for block in iter(lambda: f.read(FLUSH_EVERY), b''):
                h.update(block)
                os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
    url = entry.get('url') or f"{BASE}/{manifest['repo']}/resolve/{manifest['revision']}/{entry['name']}"
    with part.open('ab') as out:
        fd = out.fileno()
        while have < entry['size']:
            wait_pause(root)
            headers = {'Range': f'bytes={have}-', 'User-Agent': 'local-llm-fetch'}
            if manifest.get('ghcr_repo'):  # anonymous short-lived pull token per request
                headers['Authorization'] = 'Bearer ' + ghcr_token(manifest['ghcr_repo'])
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=60) as r:
                if have and r.status != 206:
                    raise RuntimeError(f"{entry['name']}: server ignores Range ({r.status})")
                unflushed = 0
                for block in iter(lambda: r.read(CHUNK), b''):
                    pace(len(block))
                    out.write(block)
                    h.update(block)
                    have += len(block)
                    unflushed += len(block)
                    if unflushed >= FLUSH_EVERY:
                        out.flush()
                        drop(fd)
                        unflushed = 0
                        wait_pause(root)
            out.flush()
            drop(fd)
    error = verify(part, entry, h.hexdigest())
    if error:
        part.unlink()
        raise RuntimeError(f"{entry['name']}: {error} mismatch, partial file discarded")
    part.rename(final)
    done.parent.mkdir(parents=True, exist_ok=True)
    done.write_text(json.dumps({'name': entry['name'], 'size': entry['size'], 'sha256': h.hexdigest(),
                                'git_oid': entry['git_oid'], 'mtime_ns': final.stat().st_mtime_ns,
                                'checked': entry['sha256'] and 'lfs-sha256' or 'git-blob'}) + '\n')
    log(f"verified {entry['name']} ({entry['size']} bytes)")
    return entry['size']


def download(root, workers):
    manifest = json.loads((root / 'manifest.json').read_text())
    for e in manifest['files']:  # check every path before anything is written
        paths(root, manifest, e)
    (root / 'PACKET_COMPLETE').unlink(missing_ok=True)
    (root / 'download.pid').write_text(f'{os.getpid()}\n')
    log(f"start: {len(manifest['files'])} files, {workers} in parallel, {RATE / 1024**2:.0f} MiB/s total")
    entries = sorted(manifest['files'], key=lambda e: -e['size'])
    with ThreadPoolExecutor(workers) as pool:
        list(pool.map(lambda e: fetch(root, manifest, e), entries))
    missing = []
    for e in manifest['files']:  # PACKET_COMPLETE only when every file is hash-verified
        final, _, done = paths(root, manifest, e)
        if not verified(final, done, e):
            missing.append(e['name'])
    if missing:
        raise SystemExit(f'incomplete: {missing[:5]}')
    (root / 'PACKET_COMPLETE').write_text(
        f"{manifest['repo']}@{manifest['revision']}: {len(manifest['files'])} files, "
        f"{manifest['total_bytes']} bytes, sizes and LFS SHA-256 or git blob id verified\n")
    log('PACKET_COMPLETE')


def hash_direct(out, paths):
    result = json.loads(out.read_text()) if out.exists() else {}
    buf = mmap.mmap(-1, 16 * CHUNK)
    for p in map(Path, paths):
        if str(p) in result:
            continue
        h = hashlib.sha256()
        fd = os.open(p, os.O_RDONLY | os.O_DIRECT)
        try:
            while n := os.readv(fd, [buf]):
                pace(n)
                h.update(memoryview(buf)[:n])
        finally:
            os.close(fd)
        result[str(p)] = {'size': p.stat().st_size, 'sha256': h.hexdigest()}
        out.write_text(json.dumps(result, indent=1) + '\n')
        log(f'SHA-256 {p}: {h.hexdigest()}')


def main(argv):
    mode = argv[1]
    if mode == 'manifest':
        build_manifest(Path(argv[2]), argv[3], argv[4])
    elif mode == 'image':
        build_image_manifest(Path(argv[2]), argv[3], argv[4], argv[5])
    elif mode == 'download':
        global RATE
        workers = int(argv[argv.index('--workers') + 1]) if '--workers' in argv else 4
        if '--mibs' in argv:
            RATE = float(argv[argv.index('--mibs') + 1]) * 1024**2
        download(Path(argv[2]), workers)
    elif mode == 'hash':
        hash_direct(Path(argv[2]), argv[3:])
    else:
        raise SystemExit(__doc__)


if __name__ == '__main__':
    main(sys.argv)
