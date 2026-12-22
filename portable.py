"""Portable integrated entry point that computes paths from the extraction directory and creates only new user data on first run."""
from __future__ import annotations
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import traceback

ROOT = Path(__file__).resolve().parent
COMFY_DIR = Path('comfyui/ComfyUI_windows_portable')


def runtime_dir(root):
    comfy = root / COMFY_DIR
    return comfy / 'python_embeded' if (comfy / 'ComfyUI/main.py').is_file() else root / 'runtime'


def read_config(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8-sig'))
    except FileNotFoundError:
        return {}
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f'{path.name}: invalid JSON') from exc
    if not isinstance(value, dict):
        raise ValueError(f'{path.name}: expected a JSON object')
    return value

def installation_defaults(root):
    runtime = runtime_dir(root)
    comfy = runtime != root / 'runtime'
    backend = root / COMFY_DIR if comfy else root / 'backend'
    model_root = backend / ('ComfyUI/models' if comfy else 'models')
    checkpoints = model_root / ('checkpoints' if comfy else 'Stable-diffusion')
    loras = model_root / ('loras' if comfy else 'Lora')
    paths = {'webui_dir': str(backend), 'webui_python': str(runtime / 'python.exe'),
             'webui_ckpt_dir': str(checkpoints), 'webui_lora_dir': str(loras)}
    models = sorted(checkpoints.glob('*.safetensors'))
    if comfy:
        models += sorted((model_root / 'diffusion_models').glob('*.safetensors'))
    fallback = models[0].name if models else ''
    preferred = next((p.name for p in models if p.name in
                      ('illustriousXL_v01.safetensors', 'Illustrious-XL-v2.0.safetensors')), fallback)
    defaults = {'default_model': preferred,
                'client_port': 7880, 'mobile_port': 17871, 'webui_port': 17865,
                'auto_sync_loras': False, 'lora_dirs': [str(loras)],
                'mobile_enabled': False, 'update_url': '',
                'guard_idle_unload_seconds': 60,
                'webui_args': ['-u', 'launch.py', '--api', '--nowebui', '--api-server-stop',
                               '--medvram-sdxl', '--xformers', '--skip-prepare-environment',
                               '--no-prompt-history', '--skip-version-check', '--skip-load-model-at-start', '--no-download-sd-model',
                               '--server-name', '127.0.0.1']}
    if comfy:
        defaults['webui_port'] = 18188
        defaults['webui_args'] = []
    return {**paths, **defaults}


def prepare(root=ROOT):
    root = Path(root).resolve()
    defaults = installation_defaults(root)
    backend = Path(defaults['webui_dir'])
    comfy = backend == root / COMFY_DIR
    data = root / 'client/data'
    data.mkdir(exist_ok=True)
    settings_path = data / 'settings.json'
    settings = read_config(settings_path)
    state_path = data / 'bundle-state.json'
    previous = read_config(state_path)
    old_root = previous.get('root', '')
    legacy_backend = root / 'backend'
    migrate = comfy and settings.get('webui_dir') == str(legacy_backend)
    for key in ('webui_dir', 'webui_python', 'webui_ckpt_dir', 'webui_lora_dir'):
        old_path = Path(str(settings.get(key, '')))
        if (not settings.get(key) or (old_root and old_path.is_relative_to(old_root))
                or (migrate and key == 'webui_dir')):
            settings[key] = defaults[key]
    if migrate:
        if settings.get('webui_port') in (0, 7860, 7865):
            settings['webui_port'] = defaults['webui_port']
        if 'launch.py' in settings.get('webui_args', []):
            settings['webui_args'] = []
        (data / 'detected.json').unlink(missing_ok=True)
    if comfy and settings.get('webui_dir') == str(backend) and not previous.get('isolated_ports'):
        if settings.get('webui_port') in (0, 8188):
            settings['webui_port'] = defaults['webui_port']
            (data / 'detected.json').unlink(missing_ok=True)
    if settings.get('mobile_port') == 7871 and not settings.get('mobile_enabled') and not (data / 'pair').exists():
        settings['mobile_port'] = defaults['mobile_port']
    for key, value in defaults.items():
        settings.setdefault(key, value)
    if old_root and old_root != str(root):
        settings['lora_dirs'] = [str(root) + p[len(old_root):] if p.startswith(old_root) else p
                                 for p in settings.get('lora_dirs', [])]
        (data / 'detected.json').unlink(missing_ok=True)
    settings_path.write_text(json.dumps(settings, ensure_ascii=False, indent=2), encoding='utf-8')
    state_path.write_text(json.dumps({'root': str(root), 'isolated_ports': True}), encoding='utf-8')
    env = os.environ.copy()
    for key in ('PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV'):
        env.pop(key, None)
    env.update(SD_WEBUI_DIR=settings['webui_dir'], SD_WEBUI_PYTHON=settings['webui_python'],
               SD_STUDIO_CLIENT_PORT=str(settings['client_port']),
               SD_STUDIO_MOBILE_PORT=str(settings['mobile_port']),
               PYTHONNOUSERSITE='1', PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
               USE_TF='0', USE_FLAX='0', HF_HOME=str(root / 'cache' / 'huggingface'),
               XDG_CACHE_HOME=str(root / 'cache'), TOKENIZERS_PARALLELISM='false',
               GIT_PYTHON_REFRESH='quiet')
    if comfy and settings['webui_dir'] == str(backend):
        env['SD_STUDIO_COMFY_PORT'] = str(settings.get('webui_port') or defaults['webui_port'])
        legacy_models = legacy_backend / 'models'
        if legacy_models.is_dir():
            env['SD_STUDIO_LEGACY_MODELS'] = str(legacy_models)
    return settings, env

def report_startup_error(exc, *, show_dialog):
    detail = f'[{datetime.now().astimezone().isoformat(timespec="seconds")}]\n{traceback.format_exc()}'
    log_path = None
    folders = [ROOT / 'client/data/logs']
    try:
        folders.append(Path(tempfile.gettempdir()) / 'SD-Studio')
    except OSError:
        pass
    for folder in folders:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / 'startup.log'
            with target.open('a', encoding='utf-8', errors='backslashreplace') as log:
                log.write(detail + '\n')
            log_path = target
            break
        except OSError:
            continue

    if sys.stderr is not None:
        print(f'SD Studio: {exc}', file=sys.stderr)
        print(f'Startup log: {log_path}' if log_path else detail, file=sys.stderr)
    elif show_dialog and os.name == 'nt':
        import ctypes
        try:
            language = (ROOT / 'client/data/web-ui-language.txt').read_text(encoding='utf-8').strip()
        except (OSError, UnicodeError):
            language = ''
        if language not in ('zh', 'ja', 'en'):
            language_id = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3ff
            language = {4: 'zh', 17: 'ja'}.get(language_id, 'en')
        heading, label, missing = {
            'zh': ('启动失败', '反馈时请附上这份日志', '无法写入启动日志，请附上这条错误。'),
            'ja': ('起動に失敗しました', '報告時に添付するログ', '起動ログを保存できませんでした。このエラーを報告してください。'),
            'en': ('Startup failed', 'Include this log in your report', 'The startup log could not be written. Include this error in your report.'),
        }[language]
        reference = f'{label}\n{log_path}' if log_path else missing
        ctypes.windll.user32.MessageBoxW(0, f'{heading}\n\n{exc}\n\n{reference}', 'SD Studio', 0x10)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true')
    parser.add_argument('--serve', action='store_true')
    parser.add_argument('--no-window', action='store_true')
    parser.add_argument('--new-window', action='store_true')
    args = parser.parse_args()
    entry = ROOT / 'client' / ('run.py' if args.check or args.serve else 'launcher.py')
    command = ['-c',
               'import runpy,sys; from pathlib import Path; entry=sys.argv.pop(1); '
               'sys.path.insert(0,str(Path(entry).parent)); sys.argv[0]=entry; '
               'runpy.run_path(entry,run_name="__main__")', str(entry)]
    if args.check: command.append('--check')
    elif args.serve: command.append('--no-browser')
    elif args.no_window: command.append('--no-window')
    elif args.new_window: command.append('--new-window')
    try:
        exe = runtime_dir(ROOT) / ('python.exe' if args.check or args.serve else 'pythonw.exe')
        for required in (exe, entry):
            if not required.is_file():
                raise FileNotFoundError(str(required))
        _, env = prepare(ROOT)
        return subprocess.call([str(exe), *command], cwd=str(entry.parent), env=env)
    except Exception as exc:
        report_startup_error(exc, show_dialog=not (args.check or args.serve or args.no_window))
        return 1

if __name__ == '__main__':
    raise SystemExit(main())
