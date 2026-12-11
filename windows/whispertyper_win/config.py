"""Settings and API key lookup for WhisperTyper (Windows)."""
import os

from .text_en import tr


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


def get_mode():
    value = read_config().get('mode', '').lower()
    return value if value in MODES else 'ai'


def get_asr():
    value = read_config().get('asr', '').lower()
    return value if value in ASR_ENGINES else 'groq'


def get_translate():
    """Language code from translate=en|ja|ko|off, or None (missing, off or unknown)."""
    import translation  # repo root, on sys.path once whispertyper_win is imported
    return translation.parse(read_config().get('translate'))


def get_speak():
    """The spoken-language table entry from speak=<id>; zh-TW when missing, blank or unknown."""
    import languages  # repo root, on sys.path once whispertyper_win is imported
    return languages.parse(read_config().get('speak'))


def set_speak(value):
    import languages
    if not isinstance(value, str) or value not in [entry.id for entry in languages.SPOKEN]:
        raise ValueError('speak must be one of: %s' % ', '.join(entry.id for entry in languages.SPOKEN))
    _write_value('speak', value)


def speak_menu_label(setting):
    """Menu text of the spoken-language switch: 「說話語言：English」."""
    import languages
    return tr('說話語言：%s') % tr(languages.parse(setting).label)


def speak_badge(setting):
    """EN-style tray badge for a spoken language other than zh-TW; empty for zh-TW."""
    import languages
    entry = languages.parse(setting)
    return '' if entry.id == languages.DEFAULT else entry.id.split('-')[0].upper()


def set_translate(value):
    import translation
    if value != 'off' and value not in [code for code, _, _ in translation.LANGUAGES]:
        raise ValueError('translate must be one of: off, %s' % ', '.join(c for c, _, _ in translation.LANGUAGES))
    _write_value('translate', value)


def translate_menu_label(setting):
    """Menu text of the translate switch: 「翻譯輸出：翻成英文」 or 「翻譯輸出：關閉」."""
    import translation
    return translation.menu_label(setting)


def translate_badge(setting):
    """EN/JA/KO for the tray tooltip; empty when translation is off."""
    import translation
    return translation.badge(setting)


def polish_engines():
    """Ids of the vendors that can polish, from the PROVIDERS table."""
    import providers  # repo root, on sys.path once whispertyper_win is imported
    return tuple(providers.polish_vendors())


def get_polish():
    value = read_config().get('polish', '').lower()
    return value if value in polish_engines() else 'groq'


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
    if engine not in polish_engines():
        raise ValueError('polish must be one of: %s' % ', '.join(polish_engines()))
    _write_value('polish', engine)


def get_custom_settings():
    """(base_url, model) of the custom OpenAI-compatible polish service; each is None when missing
    or invalid, so a hand-edited bad value never reaches the network."""
    import providers
    values = read_config()
    return (providers.validate_custom_url(values.get('custom_url'))[0],
            providers.validate_custom_model(values.get('custom_model'))[0])


def set_custom(base_url, model):
    """Validate and save the custom service address. ValueError (message to show) when either is bad;
    nothing is written then."""
    import providers
    url, message = providers.validate_custom_url(base_url)
    if url is None:
        raise ValueError(message)
    name, message = providers.validate_custom_model(model)
    if name is None:
        raise ValueError(message)
    _write_value('custom_url', url)
    _write_value('custom_model', name)


def get_local_model(vendor):
    """The model chosen for a local polish vendor (Ollama, LM Studio); None when unset or invalid."""
    import providers
    return providers.saved_local_model(vendor, read_config())


def set_local_model(vendor, model):
    """Validate and save the chosen model of a local vendor. ValueError (message to show) when the
    model is bad or the vendor is not a local one; nothing is written then."""
    import providers
    if vendor not in providers.local_vendors():
        raise ValueError('not a local vendor: %s' % vendor)
    name, message = providers.validate_custom_model(model)
    if name is None:
        raise ValueError(message)
    _write_value(providers.provider(vendor)['model_key'], name)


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


def get_provider_key(vendor_id, keyring_backend=None):
    """Key for any table vendor, looked up like Groq/DeepSeek: env var, key file, Credential Manager
    (all names come from the PROVIDERS table). None for an unknown or keyless vendor."""
    import providers  # repo root, on sys.path once whispertyper_win is imported
    entry = providers.provider(vendor_id)
    if entry is None or not entry.get('key_file'):
        return None
    return _lookup_key(entry['env_var'] or '', entry['key_file'], entry['keychain_service'],
                       keyring_backend)


def save_provider_key(vendor_id, key, keyring_backend=None):
    """Store a table vendor's key in Credential Manager under the service name the table gives it.
    ValueError for an unknown vendor or one that needs no key."""
    import providers
    entry = providers.provider(vendor_id)
    if entry is None or not entry.get('keychain_service'):
        raise ValueError('no key storage for vendor')
    _store_key(key, entry['keychain_service'], keyring_backend)


def clear_provider_key(vendor_id, keyring_backend=None):
    """Forget a vendor's key everywhere it is read from: the Credential Manager item and the key file
    in the config folder. Nothing to delete is fine. RuntimeError (no key text in it) when a deletion
    fails, so the caller never reports success for a key that is still there."""
    import providers
    entry = providers.provider(vendor_id)
    if entry is None or not entry.get('keychain_service'):
        return
    failed = False
    try:
        backend = keyring_backend or _default_keyring()
        if (backend.get_password(KEYRING_SERVICE, entry['keychain_service']) or '').strip():
            backend.delete_password(KEYRING_SERVICE, entry['keychain_service'])
    except Exception:
        failed = True
    if entry.get('key_file'):
        try:
            os.remove(os.path.join(config_dir(), entry['key_file']))
        except FileNotFoundError:
            pass
        except OSError:
            failed = True
    if failed:
        raise RuntimeError('Could not remove the key (credential store or key file)')


def save_groq_key(key, keyring_backend=None):
    _store_key(key, GROQ_KEYRING_USER, keyring_backend)


def key_status(keyring_backend=None):
    """Which vendors have a key, by the same lookup the pipeline uses. Booleans only;
    from_env is True when the environment variable is what would be used (it wins over
    the key file and Credential Manager)."""
    import providers
    status = {}
    for entry in providers.PROVIDERS:
        if not entry.get('needs_key'):
            continue
        env_name = entry['env_var'] or ''
        present = bool(_lookup_key(env_name, entry['key_file'], entry['keychain_service'], keyring_backend))
        from_env = present and bool(env_name and os.environ.get(env_name, '').strip())
        status[entry['id']] = {'present': present, 'from_env': from_env}
    return status
