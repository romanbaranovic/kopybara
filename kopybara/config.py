"""The user's settings, and which extensions with scripts they allowed."""
import json
import os
from pathlib import Path

import yaml

FOLDER = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'kopybara'
STATE = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'kopybara' / 'allowed.json'
EXTENSIONS = FOLDER / 'extensions'
DEFAULTS = {
    'order': ['kopybara.copy', 'kopybara.search', 'kopybara.translate', 'kopybara.open-link'],
    'disabled': [],
    'hide-after': 5,
    # The bar never appears in windows whose class contains one of these
    'never-in': ['keepassxc', 'bitwarden', '1password', 'enpass', 'seahorse', 'secrets', 'proton-pass',
                 'polkit', 'pinentry'],
    'options': {},
}


def read():
    values = dict(DEFAULTS)
    try:
        loaded = yaml.safe_load((FOLDER / 'config.yaml').read_text(encoding='utf-8')) or {}
        values.update({k: v for k, v in loaded.items() if k in DEFAULTS and isinstance(v, type(DEFAULTS[k]))})
    except FileNotFoundError:
        pass
    except (OSError, yaml.YAMLError, AttributeError) as error:
        print(f'kopybara: config.yaml was not used: {error}', flush=True)
    return values


def _allowed():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def is_allowed(extension):
    return extension.bundled or _allowed().get(extension.identifier) == extension.fingerprint()


def allow(extension):
    values = {**_allowed(), extension.identifier: extension.fingerprint()}
    STATE.parent.mkdir(parents=True, exist_ok=True)
    temporary = STATE.with_suffix('.tmp')
    temporary.write_text(json.dumps(values, indent=1))
    temporary.replace(STATE)
