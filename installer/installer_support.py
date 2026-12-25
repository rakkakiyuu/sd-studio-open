"""Download, initialize and create shortcuts for the installer, verifying weights chunk by chunk and never overwriting existing different files."""
from __future__ import annotations
import argparse
from contextlib import closing
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BLOCK = 1024 * 1024

class UserCancelled(ValueError):
    pass

def check_cancelled(cancel_file):
    if cancel_file and Path(cancel_file).exists():
        raise UserCancelled('Download cancelled; run setup again to resume')

def sha256(path, progress=None):
    digest = hashlib.sha256()
    read = 0
    last = 0
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(BLOCK), b''):
            digest.update(block)
            read += len(block)
            if progress and time.monotonic()-last >= .2:
                progress(read); last = time.monotonic()
    return digest.hexdigest()

class SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != 'https':
            raise ValueError('Refusing an insecure download redirect')
        redirected = super().redirect_request(req, fp, code, msg, headers, newurl)
        if redirected is not None and urllib.parse.urlsplit(req.full_url).netloc != urllib.parse.urlsplit(newurl).netloc:
            redirected.remove_header('Authorization')
        return redirected

def emit(event, **values):
    print(json.dumps({'event': event, **values}, ensure_ascii=True), flush=True)
    if event == 'progress':
        percent = min(100, int(values['bytes'] * 100 / max(1, values['total'])))
        print('PROGRESS|' + values['name'].replace('|',' ') + '|' + str(percent), flush=True)
    elif event in ('hashing','verified','installed'):
        print('STATUS|' + event + '|' + values['name'].replace('|',' '), flush=True)

def target_path(root, relative):
    root = Path(root).resolve()
    target = (root / relative).resolve()
    if root not in target.parents:
        raise ValueError('Invalid installation path')
    return target

def valid_file(path, item, progress=None):
    return path.is_file() and path.stat().st_size == item['size'] and sha256(path, progress) == item['sha256'].lower()

class TransferProgress:
    def __init__(self, items):
        self.total = sum(item['size'] for item in items)
        self.count = len(items)
        self.completed = 0
        self.index = 0
        self.transferred = 0
        emit('plan', total_bytes=self.total, files=self.count)

    def begin(self, item, phase='connecting'):
        self.index += 1
        self.item = item
        self.transferred = 0
        self.report(phase, 0)

    def report(self, phase, written, speed=0):
        if phase in ('download','cache'):
            self.transferred = max(self.transferred, written)
        emit('transfer', name=self.item['name'], id=self.item['id'], phase=phase,
             bytes=written, total=self.item['size'], speed_bps=max(0,speed),
             overall_bytes=self.completed+self.transferred, overall_total=self.total,
             index=self.index, files=self.count)

    def finish(self):
        self.completed += self.item['size']
        self.transferred = 0
        emit('file_done', name=self.item['name'], id=self.item['id'], overall_bytes=self.completed,
             overall_total=self.total, index=self.index, files=self.count)

def download(root, item, token='', cache=None, opener=None, cancel_file=None, progress=None):
    check_cancelled(cancel_file)
    target = target_path(root, item['path'])
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if valid_file(target, item, (lambda n:progress.report('verify',n)) if progress else None):
            emit('verified', name=item['name'])
            return
        raise ValueError('Existing file differs; preserve it and choose another installation directory: ' + target.name)
    partial = target.with_name(target.name + '.sdstudio-part')
    # Only for tests or user-specified offline cache, still enforcing the same SHA-256 and size checks.
    candidates=[Path(directory)/item['cache_path'] for directory in str(cache).split(os.pathsep)] if cache and item.get('cache_path') else []
    cached=next((candidate for candidate in candidates if valid_file(candidate,item,(lambda n:progress.report('verify_cache',n)) if progress else None)),None)
    if cached:
        start=time.monotonic();written=0;last=0
        with cached.open('rb') as source,partial.open('wb') as output:
            for block in iter(lambda:source.read(BLOCK),b''):
                check_cancelled(cancel_file);output.write(block);written+=len(block)
                if progress and time.monotonic()-last >= .2:
                    progress.report('cache',written,written/max(.001,time.monotonic()-start));last=time.monotonic()
        if progress:progress.report('cache',written,written/max(.001,time.monotonic()-start))
        emit('cache', name=item['name'])
    else:
        opener = opener or urllib.request.build_opener(SafeRedirect())
        complete = False
        last_code = 'network'
        for url in item['urls']:
            host = urllib.parse.urlsplit(url).hostname or ''
            if urllib.parse.urlsplit(url).scheme != 'https':
                raise ValueError('HTTPS is required for model downloads')
            remaining_attempts = 3
            chunk = item.get('download_chunk_bytes')
            while remaining_attempts:
                check_cancelled(cancel_file)
                offset = partial.stat().st_size if partial.exists() else 0
                if offset > item['size']:
                    partial.unlink(); offset = 0
                if offset == item['size']:
                    complete = True
                    break
                headers = {'User-Agent': 'SD-Studio-Setup/1.0.7', 'Accept-Encoding': 'identity'}
                end = min(offset + chunk, item['size']) if chunk else item['size']
                if chunk:
                    headers['Range'] = f'bytes={offset}-{end - 1}'
                elif offset:
                    headers['Range'] = 'bytes=' + str(offset) + '-'
                if token and host == 'civitai.com':
                    headers['Authorization'] = 'Bearer ' + token
                try:
                    request_url = url
                    if chunk:
                        parts = urllib.parse.urlsplit(url)
                        query = urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
                        query.append(('range', f'{offset}-{end - 1}'))
                        request_url = parts._replace(query=urllib.parse.urlencode(query)).geturl()
                    with opener.open(urllib.request.Request(request_url, headers=headers), timeout=90) as source:
                        status = source.status
                        if chunk:
                            exact_range = f"bytes {offset}-{end - 1}/{item['size']}"
                            if status != 206 or source.headers.get('Content-Range') != exact_range:
                                raise ValueError('Unexpected archive range')
                        elif status == 206:
                            if not source.headers.get('Content-Range', '').startswith('bytes ' + str(offset) + '-'):
                                raise ValueError('Invalid resume offset')
                        elif status == 200:
                            offset = 0
                        else:
                            raise ValueError('Unexpected response')
                        content_type = source.headers.get('Content-Type', '').lower()
                        if 'text/html' in content_type or 'application/json' in content_type:
                            raise ValueError('The source returned a page instead of a model file')
                        written = offset; last_report = 0; started=time.monotonic();received=0
                        if progress:progress.report('download',written,0)
                        with partial.open('ab' if offset else 'wb') as output:
                            reader=getattr(source,'read1',source.read)
                            while block := reader(64*1024):
                                check_cancelled(cancel_file)
                                written += len(block)
                                if written > end:
                                    raise ValueError('Download exceeds expected size')
                                output.write(block)
                                received += len(block)
                                if time.monotonic() - last_report >= .2:
                                    if progress:progress.report('download',written,received/max(.001,time.monotonic()-started))
                                    emit('progress', name=item['name'], bytes=written, total=item['size'])
                                    last_report = time.monotonic()
                        if progress:progress.report('download',written,received/max(.001,time.monotonic()-started))
                    if written != end:
                        raise OSError('Incomplete download')
                    if written < item['size']:
                        remaining_attempts = 3
                        continue
                    complete = True
                    break
                except UserCancelled:
                    raise
                except urllib.error.HTTPError as exc:
                    remaining_attempts -= 1
                    if progress:progress.report('retry',partial.stat().st_size if partial.exists() else 0)
                    last_code = str(exc.code)
                    if exc.code in (401, 403, 404):
                        break
                    time.sleep(2)
                except (OSError, ValueError):
                    remaining_attempts -= 1
                    if progress:progress.report('retry',partial.stat().st_size if partial.exists() else 0)
                    last_code = 'network-or-content'
                    time.sleep(2)
            if complete:
                break
        if not complete:
            raise ValueError('Download failed (' + last_code + '): ' + item['name'] + '. Check connection or public source availability, then Retry.')
    check_cancelled(cancel_file)
    emit('hashing', name=item['name'])
    if not valid_file(partial, item,(lambda n:progress.report('verify',n)) if progress else None):
        partial.unlink(missing_ok=True)
        raise ValueError('SHA-256 or size mismatch: ' + item['name'])
    check_cancelled(cancel_file)
    partial.replace(target)
    metadata = item.get('metadata')
    if metadata:
        target.with_suffix(target.suffix + '.civitai.info').write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
    emit('installed', name=item['name'])

CONFIG_FILES = (
    'client/data/bundle-state.json',
    'client/data/settings.json',
    'client/data/web-ui-language.txt',
)


def plain_path(root, path):
    while path != root:
        if path.is_symlink() or path.is_junction():
            return False
        path = path.parent
    return True


def set_default_model_prompts(settings, catalog):
    prompts = settings.setdefault('model_negative_prompts', {})
    for item in catalog['models']:
        if item.get('kind') == 'checkpoint':
            default_neg = item.get('negative_prompt')
            if default_neg is None:
                default_neg = catalog['negative_prompt']
            prompts.setdefault(Path(item['path']).name, default_neg)


def retained_default_hashes(root, settings, language):
    receipt = root / 'retained-data.json'
    paths = [root / rel for rel in CONFIG_FILES]
    if not all(plain_path(root, path) and path.is_file() for path in [receipt, *paths]):
        return {}
    try:
        expected_receipt = {'schema': 1, 'product': 'sd-studio', 'root': str(root), 'kind': 'retained-user-data'}
        if json.loads(receipt.read_text(encoding='utf-8-sig')) != expected_receipt:
            return {}
        state, config, locale = (path.read_bytes() for path in paths)
        if json.loads(state) != {'root': str(root), 'isolated_ports': True}:
            return {}
        if json.dumps(json.loads(config), sort_keys=True) != json.dumps(settings, sort_keys=True):
            return {}
        if locale.decode('utf-8-sig').strip() != language:
            return {}
        return {rel: hashlib.sha256(content).hexdigest()
                for rel, content in zip(CONFIG_FILES, (state, config, locale))}
    except (OSError, ValueError):
        return {}


def configure(root, language):
    root = Path(root).resolve()
    language = language if language in ('en', 'zh', 'ja') else 'en'
    spec = importlib.util.spec_from_file_location('sd_portable_setup', root / 'portable.py')
    module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
    catalog = json.loads((root / 'installer/model-catalog.json').read_text(encoding='utf-8'))
    initial_path = root / 'installer/initial-config.json'
    previous_initial = {}
    if initial_path.is_file() and not initial_path.is_symlink():
        try:
            record = json.loads(initial_path.read_text(encoding='utf-8-sig'))
            if (isinstance(record, dict) and record.get('product') == 'sd-studio'
                    and Path(str(record.get('root', ''))).resolve() == root
                    and isinstance(record.get('files'), dict)):
                previous_initial = {str(k): str(v).lower() for k, v in record['files'].items()}
        except (OSError, ValueError, TypeError):
            previous_initial = {}
    elif not initial_path.exists() and plain_path(root, initial_path):
        # Old uninstall removes the initial verification record but may leave identical default configuration.
        defaults = module.installation_defaults(root)
        set_default_model_prompts(defaults, catalog)
        previous_initial = retained_default_hashes(root, defaults, language)
        if previous_initial:
            emit('retained_default_config_recognized')
    pristine_before = {}
    for rel in CONFIG_FILES:
        candidate = root / rel
        if not candidate.exists():
            pristine_before[rel] = True
        elif candidate.is_file() and not candidate.is_symlink() and rel in previous_initial:
            pristine_before[rel] = sha256(candidate) == previous_initial[rel]
        else:
            pristine_before[rel] = False
    settings, _ = module.prepare(root)
    set_default_model_prompts(settings, catalog)
    (root / 'client/data/settings.json').write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
    language_file = root / 'client/data/web-ui-language.txt'
    if not language_file.exists():
        language_file.write_text(language, encoding='utf-8')
    pristine_files = {}
    for rel in CONFIG_FILES:
        candidate = root / rel
        if pristine_before.get(rel) and candidate.is_file() and not candidate.is_symlink():
            pristine_files[rel] = sha256(candidate)
    if pristine_files:
        initial_path.parent.mkdir(parents=True, exist_ok=True)
        initial_path.write_text(json.dumps({
            'schema': 1, 'product': 'sd-studio', 'root': str(root), 'files': pristine_files,
        }, ensure_ascii=False, indent=2), encoding='utf-8')
    else:
        initial_path.unlink(missing_ok=True)
    version_spec=importlib.util.spec_from_file_location('installed_release_version',root/'client/client_version.py')
    version=importlib.util.module_from_spec(version_spec);version_spec.loader.exec_module(version)
    apk=json.loads((root/'client/dist/android/latest.json').read_text(encoding='utf-8-sig'))
    identity={'product':version.PRODUCT_ID,'public_version':version.PUBLIC_VERSION,'build_version':version.CLIENT_VERSION,
              'channel':version.RELEASE_CHANNEL,'api':version.API_VERSION,'android_version_code':int(apk['version'])}
    (root / 'release-identity.json').write_bytes((json.dumps(identity, indent=2) + '\n').encode('utf-8'))
    (root / 'installed-build.txt').write_text(identity['build_version'] + '\n', encoding='ascii')
    emit('configured', language=language)

def install(root, selection, cache=None, cancel_file=None, embedded_runtime=False):
    selection = json.loads(Path(selection).read_text(encoding='utf-8-sig'))
    catalog = json.loads((Path(root) / 'installer/model-catalog.json').read_text(encoding='utf-8'))
    chosen = set(selection.get('components', []))
    runtime_path=Path(root)/'installer/runtime-assets.json'
    runtime_packages=json.loads(runtime_path.read_text(encoding='utf-8'))['packages'] if runtime_path.exists() else []
    selected = [*runtime_packages, *[
        item for item in catalog['models']
        if item.get('required') or item['id'] in chosen or chosen.intersection(item.get('selected_with', []))
    ]]
    runtime_spec=importlib.util.spec_from_file_location('runtime_fetch',Path(root)/'installer/runtime_fetch.py') if runtime_packages else None
    runtime=None
    if runtime_spec:
        runtime=importlib.util.module_from_spec(runtime_spec);runtime_spec.loader.exec_module(runtime)
    runtime_ids={item['id'] for item in runtime_packages}
    progress=TransferProgress(selected)
    for item in selected:
        is_runtime = item['id'] in runtime_ids
        progress.begin(item, phase='verify' if is_runtime and embedded_runtime else 'connecting')
        if is_runtime:
            runtime.install_package(root,item,cache,cancel_file,progress,download,emit,check_cancelled,
                                    embedded_only=embedded_runtime)
        else:
            download(root, item, selection.get('civitai_key',''), cache, cancel_file=cancel_file,progress=progress)
        progress.finish()
    check_cancelled(cancel_file)
    configure(root, selection.get('language','en'))
    emit('complete')

def record_pristine_runtime(root, destination):
    root = Path(root).resolve()
    data = root / 'client/data'
    logs = data / 'logs'
    files = {}

    def record(path):
        files[path.relative_to(root).as_posix()] = sha256(path)

    database = data / 'gallery.db'
    if plain_path(root, database) and database.is_file() and not any(
        database.with_name(database.name + suffix).exists()
        for suffix in ('-wal', '-shm', '-journal')
    ):
        try:
            with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as connection:
                objects = connection.execute(
                    "SELECT name, type, tbl_name FROM sqlite_schema"
                ).fetchall()
                tables = {name for name, kind, _ in objects if kind == 'table'}
                allowed = {'images', 'comfy_workspace_imports', 'generation_tasks', 'sqlite_sequence'}
                if {'images', 'comfy_workspace_imports'} <= tables <= allowed and all(
                    kind == 'table' or (kind == 'index' and table in tables)
                    for _, kind, table in objects
                ) and all(
                    connection.execute(f'SELECT 1 FROM "{table}" LIMIT 1').fetchone() is None
                    for table in tables
                ):
                    record(database)
        except sqlite3.Error:
            pass

    routine = {
        'guard.log': r'guard 已启动（跑图期间记录资源曲线；空闲超过设定时间会释放底模）',
        'launcher.log': (
            r'--- 启动器启动 dry_run=False no_window=(?:False|True) restart=False pid=\d+'
            r'|解释器：[^\r\n]+|判断：沿用 —— 端口没人监听'
            r'|已启动服务：pythonw?\.exe run\.py --no-browser|端口 \d+ 已就绪'
            r'|已确保托盘在跑|开界面：独立窗口（(?:chrome|edge)）|按要求不开界面'
        ),
        'tray.log': (
            r'托盘启动（pid=\d+，客户端目录 [^\r\n]+）|托盘语言：[a-z]{2}'
            r'|界面上点了退出，托盘跟着收掉|客户端已退出，结束托盘进程并释放单实例锁'
        ),
    }
    for name in ('client.log', 'client.err.log', 'client.pid', 'client-quit.marker', *routine):
        path = logs / name
        if not plain_path(root, path) or not path.is_file() or path.stat().st_size > 65536:
            continue
        try:
            content = path.read_text(encoding='utf-8-sig')
        except (OSError, UnicodeError):
            continue
        if name == 'client.pid':
            generated = re.fullmatch(r'\d+\s*', content)
        elif name == 'client-quit.marker':
            generated = re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d', content)
        elif name in routine:
            generated = all(
                re.fullmatch(r'\d{4}-\d\d-\d\d \d\d:\d\d:\d\d +(?:' + routine[name] + ')', line)
                for line in content.splitlines()
            )
        else:
            generated = not content
        if generated:
            record(path)
    Path(destination).write_text(json.dumps(files), encoding='utf-8')


def shortcut(root):
    root = Path(root).resolve()
    script = root / 'installer/finish_setup.ps1'
    command = [str(Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'System32/WindowsPowerShell/v1.0/powershell.exe'),
               '-NoProfile','-ExecutionPolicy','Bypass','-WindowStyle','Hidden','-File',str(script),'-Root',str(root)]
    return subprocess.call(command, creationflags=0x08000000 if os.name == 'nt' else 0)

def main():
    if sys.stdout is not None:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    parser=argparse.ArgumentParser();parser.add_argument('mode',choices=['install','configure','shortcut','record-pristine-runtime'])
    parser.add_argument('--root',required=True);parser.add_argument('--selection');parser.add_argument('--language',default='en');parser.add_argument('--cache');parser.add_argument('--cancel-file')
    parser.add_argument('--output')
    parser.add_argument('--embedded-runtime', action='store_true')
    args=parser.parse_args()
    try:
        if args.mode=='install':install(args.root,args.selection,args.cache,args.cancel_file,args.embedded_runtime)
        elif args.mode=='configure':configure(args.root,args.language)
        elif args.mode=='record-pristine-runtime':record_pristine_runtime(args.root,args.output)
        else:return shortcut(args.root)
        return 0
    except UserCancelled:
        emit('cancelled')
        return 2
    except Exception as exc:
        emit('error', message=str(exc) if isinstance(exc,ValueError) else type(exc).__name__)
        return 1
    finally:
        if args.selection:
            # Installer retries rewrite later; authentication data stays out of the install directory and logs.
            Path(args.selection).unlink(missing_ok=True)

if __name__=='__main__':
    raise SystemExit(main())
