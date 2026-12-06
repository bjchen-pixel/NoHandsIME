"""Settings and API key lookup for WhisperTyper (Windows)."""
import os


def config_dir():
    home = os.environ.get('WHISPERTYPER_HOME')
    if home:
        return home
    return os.path.join(os.environ.get('APPDATA', ''), 'WhisperTyper')


def config_path():
    return os.path.join(config_dir(), 'config')


def read_config():
    values = {}
    try:
        with open(config_path(), encoding='utf-8') as handle:
            for line in handle:
                line = line.split('#', 1)[0]
                if '=' in line:
                    key, value = line.split('=', 1)
                    values[key.strip()] = value.strip()
    except OSError:
        pass
    return values


def deepseek_enabled():
    value = read_config().get('deepseek')
    return True if value is None else value.lower() in ('on', '1', 'true', 'yes')


MODES = ('raw', 'clean', 'ai')


def get_mode():
    value = read_config().get('mode', '').lower()
    return value if value in MODES else 'ai'


def _write_value(name, value):
    values = read_config()
    values[name] = value
    os.makedirs(config_dir(), exist_ok=True)
    with open(config_path(), 'w', encoding='utf-8') as handle:
        for key, val in values.items():
            handle.write('%s=%s\n' % (key, val))


def set_mode(mode):
    if mode not in MODES:
        raise ValueError('mode must be one of: %s' % ', '.join(MODES))
    _write_value('mode', mode)


def set_deepseek(enabled):
    _write_value('deepseek', 'on' if enabled else 'off')


KEYRING_SERVICE = 'WhisperTyper'
KEYRING_USER = 'DEEPSEEK_API_KEY'


def _default_keyring():
    import keyring  # lazy: tests inject a fake and never touch Credential Manager
    return keyring


def get_key(keyring_backend=None):
    if os.environ.get('WHISPERTYPER_NO_CLOUD') == '1':
        return None
    key = os.environ.get('DEEPSEEK_API_KEY', '').strip()
    if key:
        return key
    try:
        with open(os.path.join(config_dir(), 'deepseek.key'), encoding='utf-8') as handle:
            key = handle.read().strip()
    except OSError:
        key = ''
    if key:
        return key
    try:
        backend = keyring_backend or _default_keyring()
        key = (backend.get_password(KEYRING_SERVICE, KEYRING_USER) or '').strip()
    except Exception:
        key = ''
    return key or None


def save_key(key, keyring_backend=None):
    key = (key or '').strip()
    if not key:
        raise ValueError('API key is empty')
    try:
        backend = keyring_backend or _default_keyring()
        backend.set_password(KEYRING_SERVICE, KEYRING_USER, key)
    except Exception as error:
        # Never chain or echo the original error: it may contain the key.
        raise RuntimeError('Could not save the key to the credential store (%s)'
                           % type(error).__name__) from None
