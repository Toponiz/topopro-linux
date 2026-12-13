"""Independent Schedule storage. Legacy Agent settings are read only, if present."""
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path
import shutil

from topopro_i18n import current_language as _lang

BASE_DIR = Path(os.environ.get('PROGRAMDATA', str(Path.home()))) / 'TopoPro'
GENERATOR_DIR = BASE_DIR / 'Schedule' / 'Generator'
SETTINGS_FILE = GENERATOR_DIR / 'settings.json'
LEGACY_SETTINGS_FILE = BASE_DIR / 'Agent' / 'schedule_generator_config.json'


def atomic_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix='.tmp')
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary): os.unlink(temporary)


def load_settings():
    source = SETTINGS_FILE if SETTINGS_FILE.exists() else LEGACY_SETTINGS_FILE
    if not source.exists(): return {}
    data = json.loads(source.read_text(encoding='utf-8'))
    if not isinstance(data, dict): raise ValueError({'en': 'The generator settings are not valid.', 'pt': 'A configuração do gerador não é válida.'}.get(_lang(), 'La configuración del generador no es válida.'))
    return data


def commit_series_progress(progress):
    """Confirma el próximo capítulo sólo cuando Schedule fue publicado."""
    data = load_settings()
    series = list(data.get('scheduled_series') or [])
    for item in progress or []:
        folder = str(item.get('folder') or '')
        index = int(item.get('index', -1))
        target = next((entry for entry in series if folder and str(entry.get('folder') or '') == folder), None)
        if target is None and 0 <= index < len(series):
            target = series[index]
        if target is not None:
            target['next_episode'] = max(0, int(item.get('next_episode', 0)))
    data['scheduled_series'] = series
    atomic_json(SETTINGS_FILE, data)


def backup_draft(payload):
    path = GENERATOR_DIR / 'backups' / ('editor-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.json')
    atomic_json(path, payload)
    return path


def backup_published(path):
    path = Path(path)
    if path.exists():
        target = GENERATOR_DIR / 'backups' / (path.stem + '-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.json')
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
        return target
