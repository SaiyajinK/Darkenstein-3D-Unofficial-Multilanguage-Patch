"""Normalize only language indexes that vanilla cannot represent, on restore."""
import json, os, re, tempfile
from pathlib import Path
from datetime import datetime, timezone

REG_PATH = r'Software\Rowye\Darkenstein3D'
SAVE_PATHS = (('Darkenstein Save.json', 'options'),
              ('LocalSaves/Darkenstein Local Settings.json', 'localSettings'))


def normalize_json(raw, section):
    # The paid build's SaveSectionData has ints[] with IntEntry {key,value}.
    data = json.loads(raw.decode('utf-8-sig'))
    obj = data.get(section)
    if obj is None:
        return raw
    if not isinstance(obj, dict):
        raise ValueError(f'Unexpected save section: {section}')
    ints = obj.get('ints') or []
    if not isinstance(ints, list):
        raise ValueError(f'Unexpected integer settings: {section}')
    changed = False
    for entry in ints:
        if isinstance(entry, dict) and entry.get('key') == 'languageIndex':
            value = entry.get('value')
            if type(value) is not int:
                raise ValueError('Unexpected languageIndex type')
            if value not in (0, 1):
                entry['value'] = 0
                changed = True
    if not changed:
        return raw
    return (json.dumps(data, ensure_ascii=False, indent=4) + '\n').encode('utf-8')


def atomic_bytes(path, data):
    fd, name = tempfile.mkstemp(prefix='.' + path.name + '.language-', dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def normalize_vanilla_preferences(backup_root, save_root=None, registry=None):
    # On Windows, PlayerPrefs is stored under HKCU with Unity's hashed suffix.
    if save_root is None:
        if os.name != 'nt':
            return 0
        save_root = Path(os.environ['USERPROFILE']) / 'AppData' / 'LocalLow' / 'Rowye' / 'Darkenstein3D'
    save_root = Path(save_root)
    if registry is None and os.name == 'nt':
        import winreg as registry
    changes = []
    for rel, section in SAVE_PATHS:
        path = save_root / rel
        if path.is_file():
            old = path.read_bytes(); new = normalize_json(old, section)
            if old != new:
                changes.append((path, rel, old, new))
    reg_changes = []
    if registry is not None:
        try:
            key = registry.OpenKey(registry.HKEY_CURRENT_USER, REG_PATH, 0, registry.KEY_QUERY_VALUE | registry.KEY_SET_VALUE)
        except FileNotFoundError:
            key = None
        if key is not None:
            try:
                count = registry.QueryInfoKey(key)[1]
                for i in range(count):
                    name, value, kind = registry.EnumValue(key, i)
                    if re.fullmatch(r'languageIndex(?:_h\d+)?', name) and kind == registry.REG_DWORD and value not in (0, 1):
                        reg_changes.append((name, value, kind))
            finally:
                registry.CloseKey(key)
    if not changes and not reg_changes:
        return 0
    # Keep original preferences independently of the original game-file backup.
    root = Path(backup_root) / 'user-settings'
    root.mkdir(parents=True, exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-'), dir=root))
    for _, rel, old, _ in changes:
        p = backup / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_bytes(old)
    if reg_changes:
        (backup/'PlayerPrefs-language.json').write_text(json.dumps(reg_changes, indent=2), encoding='utf-8')
    done_files = []; done_reg = []
    try:
        for path, _, old, new in changes:
            if path.read_bytes() != old:
                raise RuntimeError(f'Settings changed during restore: {path.name}')
            atomic_bytes(path, new); done_files.append((path, old))
        if reg_changes:
            key = registry.OpenKey(registry.HKEY_CURRENT_USER, REG_PATH, 0, registry.KEY_QUERY_VALUE | registry.KEY_SET_VALUE)
            try:
                for name, old, kind in reg_changes:
                    if registry.QueryValueEx(key, name) != (old, kind):
                        raise RuntimeError(f'PlayerPrefs changed during restore: {name}')
                    registry.SetValueEx(key, name, 0, kind, 0); done_reg.append((name, old, kind))
                registry.FlushKey(key)
            finally:
                registry.CloseKey(key)
    except BaseException:
        for path, old in reversed(done_files):
            atomic_bytes(path, old)
        if done_reg:
            key = registry.OpenKey(registry.HKEY_CURRENT_USER, REG_PATH, 0, registry.KEY_SET_VALUE)
            try:
                for name, value, kind in reversed(done_reg):
                    registry.SetValueEx(key, name, 0, kind, value)
                registry.FlushKey(key)
            finally:
                registry.CloseKey(key)
        raise
    return len(changes) + len(reg_changes)
