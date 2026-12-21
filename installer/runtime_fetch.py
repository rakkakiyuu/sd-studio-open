"""Fetch and restore deferred runtime files from pinned official wheels.

Standard library only.  A package entry comes from ``runtime-assets.json``::

    {"id": "runtime-torch", "name": "PyTorch", "version": "...",
     "size": <wheel bytes>, "sha256": "<wheel sha256>",
     "urls": [...], "path": "installer/.downloads/runtime/<wheel>.whl",
     "required": true, "embedded": false,
     "files": [{"archive_path": "torch/lib/x.dll",
                "path": "runtime/Lib/site-packages/torch/lib/x.dll",
                "size": 123, "sha256": "..."}]}

``install_package`` first trusts an already valid destination tree, then an
optional read-only local cache (an existing installation), and only then asks
the supplied ``download_fn`` for the pinned wheel.  Wheel members are streamed
with a hard expected-size check and a SHA-256 check before an atomic replace,
so an interrupted or tampered extraction never damages an existing file.
"""
from __future__ import annotations

import hashlib
import os
import stat
import time
import zipfile
from pathlib import Path, PurePosixPath

CHUNK = 1024 * 1024
PART_SUFFIX = '.sdstudio-part'
PROGRESS_INTERVAL = 0.2
MAX_COMPRESSION_RATIO = 500


class RuntimeAssetError(ValueError):
    """A manifest, wheel or destination failed validation."""


class RuntimeCancelled(RuntimeAssetError):
    """The caller's cancellation file was observed."""


def _noop_emit(*args, **kwargs):
    pass


def _default_check_cancelled(cancel_file):
    if cancel_file and Path(cancel_file).exists():
        raise RuntimeCancelled('runtime asset fetch cancelled')


def _sha256_hex(value):
    return str(value or '').strip().lower()


def _resolve_relative(root, relative, what):
    """Resolve a relative manifest path below *root*, rejecting escapes."""
    root = Path(root).resolve()
    if not isinstance(relative, str) or not relative.strip():
        raise RuntimeAssetError('%s is empty' % what)
    if '\\' in relative or '\x00' in relative:
        raise RuntimeAssetError('%s contains an unsafe character: %r' % (what, relative))
    pure = PurePosixPath(relative)
    if pure.is_absolute() or '..' in pure.parts:
        raise RuntimeAssetError('%s escapes its root: %r' % (what, relative))
    if not pure.parts or any(part in ('', '.') for part in pure.parts):
        raise RuntimeAssetError('%s is not a clean relative path: %r' % (what, relative))
    if ':' in pure.parts[0]:
        raise RuntimeAssetError('%s contains a drive or stream: %r' % (what, relative))
    target = (root / Path(*pure.parts)).resolve()
    if target != root and root not in target.parents:
        raise RuntimeAssetError('%s escapes its root: %r' % (what, relative))
    return target, pure.as_posix()


def _archive_path_ok(value):
    return _resolve_relative(Path('.'), value, 'archive_path')[1] == value


def _hash_file(path, on_bytes=None, check_cancelled=None):
    digest = hashlib.sha256()
    total = 0
    with open(path, 'rb') as stream:
        for block in iter(lambda: stream.read(CHUNK), b''):
            if check_cancelled is not None:
                check_cancelled()
            digest.update(block)
            total += len(block)
            if on_bytes is not None:
                on_bytes(len(block))
    return digest.hexdigest(), total


class _Progress:
    """Throttled runtime-progress emitter (<=5 Hz)."""

    def __init__(self, emit, package, total):
        self.emit = emit
        self.package_id = package['id']
        self.name = package['name']
        self.total = total
        self.phase = None
        self.phase_started = time.monotonic()
        self.phase_bytes = 0
        self.processed = 0
        self.last_emit = 0.0

    def begin(self, phase):
        if phase == self.phase:
            return
        self.phase = phase
        self.phase_started = time.monotonic()
        self.phase_bytes = 0
        self._emit(force=True)

    def add(self, count):
        self.phase_bytes += count
        self.processed += count
        self._emit()

    def finish(self, phase=None):
        if phase is not None:
            self.phase = phase
        self._emit(force=True)

    def _emit(self, force=False):
        now = time.monotonic()
        if not force and now - self.last_emit < PROGRESS_INTERVAL:
            return
        elapsed = now - self.phase_started
        speed = int(self.phase_bytes / elapsed) if elapsed >= 0.05 and self.phase_bytes else 0
        self.last_emit = now
        self.emit('runtime-progress', id=self.package_id, name=self.name,
                  phase=self.phase, bytes=int(self.processed),
                  total=int(self.total), speed_bps=speed)


def _normalise_files(package):
    files = package.get('files')
    if not isinstance(files, list) or not files:
        raise RuntimeAssetError('package %r has no files' % package.get('id'))
    out = []
    seen_paths = {}
    seen_archives = {}
    for raw in files:
        if not isinstance(raw, dict):
            raise RuntimeAssetError('invalid file entry')
        archive = raw.get('archive_path')
        if not isinstance(archive, str) or not archive or not _archive_path_ok(archive):
            raise RuntimeAssetError('unsafe archive_path: %r' % (archive,))
        dest = raw.get('path')
        if not isinstance(dest, str) or not dest:
            raise RuntimeAssetError('missing destination for %r' % archive)
        size = raw.get('size')
        if not isinstance(size, int) or isinstance(size, bool) or size < 0:
            raise RuntimeAssetError('invalid size for %r' % archive)
        sha = _sha256_hex(raw.get('sha256'))
        if len(sha) != 64 or any(c not in '0123456789abcdef' for c in sha):
            raise RuntimeAssetError('invalid sha256 for %r' % archive)
        item = {'archive_path': archive, 'path': dest, 'size': size, 'sha256': sha}
        if dest in seen_paths:
            previous = seen_paths[dest]
            if (previous['archive_path'], previous['size'], previous['sha256']) != (archive, size, sha):
                raise RuntimeAssetError('conflicting duplicate destination %r' % dest)
            continue
        if archive in seen_archives and seen_archives[archive] != dest:
            raise RuntimeAssetError('conflicting duplicate archive member %r' % archive)
        seen_paths[dest] = item
        seen_archives[archive] = dest
        out.append(item)
    return out


def _valid_destination(path, item, progress, check_cancelled):
    try:
        if not path.is_file() or path.stat().st_size != item['size']:
            return False
    except OSError:
        return False
    sha, _ = _hash_file(path, progress.add if progress else None, check_cancelled)
    return sha == item['sha256']


def _cache_sources(cache, item):
    """Yield candidate cached copies (read-only), newest prefix order."""
    if not cache:
        return
    archive = item['archive_path']
    for entry in str(cache).split(os.pathsep):
        entry = entry.strip()
        if not entry:
            continue
        base = Path(entry)
        for prefix in ('venv/Lib/site-packages', 'runtime/Lib/site-packages', 'Lib/site-packages'):
            source = base / Path(*PurePosixPath(prefix, archive).parts)
            try:
                if source.is_file() and source.stat().st_size == item['size']:
                    yield source
            except OSError:
                continue


def _copy_cached(source, destination, item, progress, check_cancelled, cancel_file=None):
    """Copy a verified cached file into a part file, then atomically replace."""
    part = destination.with_name(destination.name + PART_SUFFIX)
    destination.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    written = 0
    try:
        with open(source, 'rb') as src, open(part, 'wb') as out:
            for block in iter(lambda: src.read(CHUNK), b''):
                check_cancelled()
                out.write(block)
                digest.update(block)
                written += len(block)
                progress.add(len(block))
                if written > item['size']:
                    raise RuntimeAssetError('cache source is larger than expected: %s' % source)
        if written != item['size'] or digest.hexdigest() != item['sha256']:
            raise RuntimeAssetError('cache source failed size/SHA-256: %s' % source)
        os.replace(part, destination)
    except (RuntimeCancelled, KeyboardInterrupt):
        raise
    except BaseException:
        if not _cancel_file_exists(cancel_file):
            try:
                if part.exists():
                    part.unlink()
            except OSError:
                pass
        raise


def _validate_zip_info(info, item):
    name = item['archive_path']
    if info.is_dir() or info.filename.endswith('/'):
        raise RuntimeAssetError('member is a directory: %s' % name)
    if info.flag_bits & 0x1:
        raise RuntimeAssetError('member is encrypted: %s' % name)
    mode = (info.external_attr >> 16) & 0xFFFF
    if mode and stat.S_ISLNK(mode):
        raise RuntimeAssetError('member is a symbolic link: %s' % name)
    if info.file_size != item['size']:
        raise RuntimeAssetError('member size mismatch for %s: wheel %d != manifest %d'
                                % (name, info.file_size, item['size']))
    if info.file_size and info.compress_size > 0:
        if info.file_size / info.compress_size > MAX_COMPRESSION_RATIO:
            raise RuntimeAssetError('member looks like a zip bomb: %s' % name)
    if info.compress_size < 0:
        raise RuntimeAssetError('member has a negative compressed size: %s' % name)


def _cancel_file_exists(cancel_file):
    try:
        return bool(cancel_file) and Path(cancel_file).exists()
    except OSError:
        return False


def _extract_member(zf, info, item, destination, progress, check_cancelled,
                    cancel_file=None):
    """Stream one member to ``destination``; resumable, atomic, hash checked."""
    expected = item['size']
    part = destination.with_name(destination.name + PART_SUFFIX)
    destination.parent.mkdir(parents=True, exist_ok=True)

    def _try(offset):
        digest = hashlib.sha256()
        written = 0
        if offset:
            with open(part, 'rb') as existing:
                for block in iter(lambda: existing.read(CHUNK), b''):
                    check_cancelled()
                    digest.update(block)
                    written += len(block)
                    progress.add(len(block))
        with zf.open(info, 'r') as src:
            skipped = 0
            while skipped < offset:
                block = src.read(min(CHUNK, offset - skipped))
                if not block:
                    raise RuntimeAssetError('truncated resume data for %s' % item['archive_path'])
                skipped += len(block)
            with open(part, 'ab' if offset else 'wb') as out:
                while True:
                    block = src.read(CHUNK)
                    if not block:
                        break
                    out.write(block)
                    digest.update(block)
                    written += len(block)
                    progress.add(len(block))
                    if written > expected:
                        raise RuntimeAssetError('member expands past expected size: %s'
                                                % item['archive_path'])
                    check_cancelled()
                out.flush()
        if written != expected or digest.hexdigest() != item['sha256']:
            raise RuntimeAssetError('member failed size/SHA-256: %s' % item['archive_path'])
        os.replace(part, destination)

    def _discard_part():
        try:
            if part.exists():
                part.unlink()
        except OSError:
            pass

    offset = 0
    if part.exists():
        offset = part.stat().st_size
        if offset > expected:
            part.unlink()
            offset = 0
    if offset:
        try:
            _try(offset)
            return
        except (RuntimeCancelled, KeyboardInterrupt):
            raise
        except BaseException:
            if _cancel_file_exists(cancel_file):
                raise
            _discard_part()
    try:
        _try(0)
    except (RuntimeCancelled, KeyboardInterrupt):
        raise
    except BaseException:
        if not _cancel_file_exists(cancel_file):
            _discard_part()
        raise


def _verify_wheel(wheel, package, check_cancelled):
    expected_size = package.get('size')
    if not isinstance(expected_size, int) or isinstance(expected_size, bool) or expected_size < 0:
        raise RuntimeAssetError('wheel size is invalid')
    if not wheel.is_file() or wheel.stat().st_size != expected_size:
        return False
    sha, _ = _hash_file(wheel, None, check_cancelled)
    return sha == _sha256_hex(package.get('sha256'))


def install_package(root, package, cache=None, cancel_file=None, progress=None,
                    download_fn=None, emit=None, check_cancelled=None, *, embedded_only=False):
    """Ensure every file listed by *package* exists under *root*.

    Returns a small summary dict.  Raises ``RuntimeAssetError`` (or the
    caller's cancellation exception) on failure.  Caches are read-only.
    """
    if not isinstance(package, dict):
        raise RuntimeAssetError('package entry must be an object')
    root = Path(root).resolve()
    emit = emit or _noop_emit
    check_cancelled = check_cancelled or _default_check_cancelled

    def cancel():
        check_cancelled(cancel_file)

    files = _normalise_files(package)
    total = sum(item['size'] for item in files)
    reporter = _Progress(emit, package, total)
    resolved = []
    for item in files:
        destination, clean = _resolve_relative(root, item['path'], 'destination')
        if clean != item['path']:
            raise RuntimeAssetError('destination is not a clean path: %r' % item['path'])
        resolved.append((item, destination))

    summary = {'id': package.get('id'), 'files': len(resolved), 'bytes': total,
               'downloaded': False, 'cached': 0, 'reused': 0}

    # 1. Trust a fully valid destination tree.
    reporter.begin('verify')
    missing = []
    for item, destination in resolved:
        cancel()
        if _valid_destination(destination, item, reporter, cancel):
            summary['reused'] += 1
        else:
            missing.append((item, destination))
    if not missing:
        reporter.finish('verify')
        return summary
    if embedded_only:
        raise RuntimeAssetError('Embedded runtime verification failed: %s' % package['id'])

    # 2. Optional read-only cache of an existing installation.
    still_missing = []
    if cache:
        reporter.begin('cache')
        for item, destination in missing:
            cancel()
            copied = False
            for source in _cache_sources(cache, item):
                candidate_sha, _ = _hash_file(source, None, cancel)
                if candidate_sha != item['sha256']:
                    continue
                _copy_cached(source, destination, item, reporter, cancel, cancel_file)
                summary['cached'] += 1
                copied = True
                break
            if not copied:
                still_missing.append((item, destination))
    else:
        still_missing = list(missing)
    if not still_missing:
        reporter.finish('cache')
        return summary

    # 3. Wheel download (only when something is still missing).
    wheel_path, _ = _resolve_relative(root, package.get('path'), 'wheel path')
    wheel_ok = _verify_wheel(wheel_path, package, cancel)
    if not wheel_ok:
        if wheel_path.exists() and wheel_path.stat().st_size == package.get('size'):
            try:
                wheel_path.unlink()
            except OSError:
                pass
        reporter.begin('verify')
        if download_fn is None:
            raise RuntimeAssetError('wheel is missing and no download function was supplied')
        download_fn(root, package, cache=None, cancel_file=cancel_file, progress=progress)
        summary['downloaded'] = True
        if not _verify_wheel(wheel_path, package, cancel):
            raise RuntimeAssetError('downloaded wheel failed size/SHA-256: %s' % wheel_path)

    reporter.begin('unpack')
    with zipfile.ZipFile(wheel_path) as zf:
        names = [info.filename for info in zf.infolist()]
        if len(names) != len(set(names)):
            raise RuntimeAssetError('wheel contains duplicate member names')
        for item, destination in still_missing:
            cancel()
            try:
                info = zf.getinfo(item['archive_path'])
            except KeyError:
                raise RuntimeAssetError('member missing from wheel: %s' % item['archive_path']) from None
            _validate_zip_info(info, item)
        for item, destination in still_missing:
            cancel()
            info = zf.getinfo(item['archive_path'])
            _extract_member(zf, info, item, destination, reporter, cancel, cancel_file)

    # The wheel is the only download artifact we own; remove it only after a
    # fully successful extraction.
    try:
        wheel_path.unlink()
    except OSError:
        pass
    reporter.finish('unpack')
    return summary
