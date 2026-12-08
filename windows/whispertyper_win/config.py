"""Settings and API key lookup for WhisperTyper (Windows)."""
import os


def config_dir():
    home = os.environ.get('WHISPERTYPER_HOME')
    if home:
        return home
    return os.path.join(os.environ.get('APPDATA', ''), 'WhisperTyper')


VOCABULARY_TEMPLATE = """# 常用詞
# 一行一個，越容易被聽錯的放越前面（辨識提示只取最前面約 16 個）

# 易混淆詞組
# 例：Groq（AI 推論服務） / Grok（X 的聊天機器人）

# 固定改正
# 例：CyberGPD => ChatGPT（只放錯字在別處不可能正確的）

# 保持原樣
# 例：游錫堃（已是正確繁體、但簡轉繁會誤改的詞，一行一個，至少 2 個字）
"""


def vocabulary_path():
    return os.path.join(config_dir(), 'vocabulary.txt')


def ensure_vocabulary_file():
    """Return the vocabulary file path, creating it from the template if it is missing."""
    path = vocabulary_path()
    if not os.path.exists(path):
        os.makedirs(config_dir(), exist_ok=True)
        try:
            with open(path, 'x', encoding='utf-8') as f:
                f.write(VOCABULARY_TEMPLATE)
        except FileExistsError:
            pass
    return path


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
ASR_ENGINES = ('groq', 'local')
POLISH_ENGINES = ('groq', 'deepseek')


def get_mode():
    value = read_config().get('mode', '').lower()
    return value if value in MODES else 'ai'


def get_asr():
    value = read_config().get('asr', '').lower()
    return value if value in ASR_ENGINES else 'groq'


def get_polish():
    value = read_config().get('polish', '').lower()
    return value if value in POLISH_ENGINES else 'groq'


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


def set_asr(engine):
    if engine not in ASR_ENGINES:
        raise ValueError('asr must be one of: %s' % ', '.join(ASR_ENGINES))
    _write_value('asr', engine)


def set_polish(engine):
    if engine not in POLISH_ENGINES:
        raise ValueError('polish must be one of: %s' % ', '.join(POLISH_ENGINES))
    _write_value('polish', engine)


def set_deepseek(enabled):
    _write_value('deepseek', 'on' if enabled else 'off')


KEYRING_SERVICE = 'WhisperTyper'
KEYRING_USER = 'DEEPSEEK_API_KEY'
GROQ_KEYRING_USER = 'GROQ_API_KEY'


def _default_keyring():
    import keyring  # lazy: tests inject a fake and never touch Credential Manager
    return keyring


def _lookup_key(env_name, file_name, keyring_user, keyring_backend=None):
    if os.environ.get('WHISPERTYPER_NO_CLOUD') == '1':
        return None
    key = os.environ.get(env_name, '').strip()
    if key:
        return key
    try:
        with open(os.path.join(config_dir(), file_name), encoding='utf-8') as handle:
            key = handle.read().strip()
    except OSError:
        key = ''
    if key:
        return key
    try:
        backend = keyring_backend or _default_keyring()
        key = (backend.get_password(KEYRING_SERVICE, keyring_user) or '').strip()
    except Exception:
        key = ''
    return key or None


def _store_key(key, keyring_user, keyring_backend=None):
    key = (key or '').strip()
    if not key:
        raise ValueError('API key is empty')
    try:
        backend = keyring_backend or _default_keyring()
        backend.set_password(KEYRING_SERVICE, keyring_user, key)
    except Exception as error:
        # Never chain or echo the original error: it may contain the key.
        raise RuntimeError('Could not save the key to the credential store (%s)'
                           % type(error).__name__) from None


def get_key(keyring_backend=None):
    return _lookup_key('DEEPSEEK_API_KEY', 'deepseek.key', KEYRING_USER, keyring_backend)


def save_key(key, keyring_backend=None):
    _store_key(key, KEYRING_USER, keyring_backend)


def get_groq_key(keyring_backend=None):
    return _lookup_key('GROQ_API_KEY', 'groq.key', GROQ_KEYRING_USER, keyring_backend)


def save_groq_key(key, keyring_backend=None):
    _store_key(key, GROQ_KEYRING_USER, keyring_backend)


def key_status(keyring_backend=None):
    """Which vendors have a key, by the same lookup the pipeline uses. Booleans only;
    from_env is True when the environment variable is what would be used (it wins over
    the key file and Credential Manager)."""
    status = {}
    for vendor, env_name, file_name, keyring_user in (
            ('groq', 'GROQ_API_KEY', 'groq.key', GROQ_KEYRING_USER),
            ('deepseek', 'DEEPSEEK_API_KEY', 'deepseek.key', KEYRING_USER)):
        present = bool(_lookup_key(env_name, file_name, keyring_user, keyring_backend))
        from_env = present and bool(os.environ.get(env_name, '').strip())
        status[vendor] = {'present': present, 'from_env': from_env}
    return status
