"""Loads extensions written in the PopClip format and decides which fit the selected text. No GUI code here."""
import hashlib
import json
import locale
import os
import plistlib
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote, urlsplit

import yaml

BUNDLED = Path(__file__).resolve().parent.parent / 'extensions'
MAC_ONLY = re.compile(r'\b(osascript|pbcopy|pbpaste|mdfind|defaults (read|write))\b|/Applications/|^\s*open\s', re.M)
UNSUPPORTED = {
    'applescript': 'AppleScript', 'applescript file': 'AppleScript', 'javascript': 'JavaScript',
    'javascript file': 'JavaScript', 'module': 'JavaScript', 'service name': 'macOS service',
    'shortcut name': 'macOS shortcut', 'key combo': 'key presses', 'key combos': 'key presses',
}
ALIASES = {
    'image file': 'icon', 'regular expression': 'regex', 'script interpreter': 'interpreter',
    'requirement': 'requirements',
}
STEPS = {'copy', 'cut', 'paste', 'paste plain', 'copy selection', 'copy result', 'paste result',
         'show result', 'preview result', 'show status'}
DOMAINS = 'sk|cz|com|org|net|eu|io|app|dev|gov|edu|info|me|ai|uk|de|at|pl|hu|fr|it|es|ch|nl|us|tv|co'
URL = re.compile(r'(?:https?://[^\s<>"]+|(?<![\w@.-])(?:[a-z0-9-]+\.)+(?:%s)\b(?:[/?#][^\s<>"]*)?)' % DOMAINS, re.I)
EMAIL = re.compile(r'[\w.+-]+@(?:[\w-]+\.)+[a-z]{2,}', re.I)


class ExtensionError(Exception):
    pass


def _key(name):
    """'Shell Script File', 'shellScriptFile' and 'shell-script-file' are the same key."""
    words = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', str(name)).replace('-', ' ').replace('_', ' ').lower().split()
    if len(words) > 1 and words[0] in ('extension', 'option'):
        words = words[1:]
    return ALIASES.get(' '.join(words), ' '.join(words))


def _normalize(value):
    if isinstance(value, dict):
        return {_key(k): _normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(v) for v in value]
    return value


def _local(value, default=''):
    """Text may be given once, or per language."""
    if isinstance(value, dict):
        language = (locale.getlocale(locale.LC_MESSAGES)[0] or 'en')[:2]
        value = value.get(language) or value.get('en') or next(iter(value.values()), default)
    return default if value is None else str(value)


def _list(value):
    if value is None:
        return []
    return [str(v) for v in (value if isinstance(value, list) else [value])]


@dataclass
class Match:
    """What an action receives when it fits the selection."""
    action: 'Action'
    text: str
    full_text: str


@dataclass
class Action:
    extension: 'Extension'
    title: str
    icon: str
    kind: str  # url, script or steps
    url: str = ''
    script: str = ''
    script_file: str = ''
    interpreter: str = ''
    stdin: str = ''
    regex: object = None
    requirements: list = field(default_factory=list)
    before: str = ''
    after: str = ''
    identifier: str = ''

    def match(self, text, options):
        passed = text
        for need in self.requirements:
            wanted = not need.startswith('!')
            need = need.lstrip('!')
            if need.startswith('option-'):
                name, _, value = need[7:].partition('=')
                if (str(options.get(name, '')) == value) != wanted:
                    return None
                continue
            found = _find(need, text)
            if (found is not None) != wanted:
                return None
            if found and wanted:
                passed = found
        if self.regex:
            found = self.regex.search(text)
            if not found or not found.group(0):
                return None
            passed = found.group(0)
        return Match(self, passed, text)

    def target(self, match, options):
        """The web address to open."""
        template = self.url.strip()
        if template in ('***', '{popclip text}'):
            address = match.text
        else:
            address = re.sub(r'\{popclip option ([^}]+)\}|\{popclip (?:full )?text\}|\*\*\*',
                             lambda m: str(options.get(m[1], '')) if m[1]
                             else quote(match.full_text if 'full' in m[0] else match.text, safe=''), template)
        if urlsplit(address).scheme.lower() not in ('http', 'https', 'mailto'):
            raise ExtensionError(f'{self.title}: only web and mail addresses can be opened')
        return address

    def environment(self, match, options):
        values = {
            'TEXT': match.text, 'FULL_TEXT': match.full_text, 'URLENCODED_TEXT': quote(match.text, safe=''),
            'URLS': '\n'.join(find_urls(match.full_text)), 'EXTENSION_IDENTIFIER': self.extension.identifier,
            'ACTION_IDENTIFIER': self.identifier,
        }
        for name, value in options.items():
            value = {True: '1', False: '0'}.get(value, value) if isinstance(value, bool) else value
            values['OPTION_' + re.sub(r'\W', '_', name).upper()] = str(value)
        return {'POPCLIP_' + name: value.replace('\0', '') for name, value in values.items()}


@dataclass
class Extension:
    identifier: str
    name: str
    folder: Path
    actions: list
    options: dict
    bundled: bool = False

    @property
    def has_script(self):
        return any(a.kind == 'script' for a in self.actions)

    def fingerprint(self):
        """Changes whenever any file of the extension changes."""
        digest = hashlib.sha256()
        for path in sorted(p for p in self.folder.rglob('*') if p.is_file()):
            for part in (str(path.relative_to(self.folder)).encode(), path.read_bytes()):
                digest.update(len(part).to_bytes(8, 'big') + part)
        return digest.hexdigest()


def find_urls(text):
    found = (m.group(0).rstrip('.,;:!?)\'"') for m in URL.finditer(text))
    return [u if u.lower().startswith('http') else 'https://' + u for u in found]


def _find(need, text):
    """The part of the text that satisfies a requirement, or None."""
    need = {'httpurl': 'url', 'httpurls': 'urls'}.get(need, need)
    if need in ('text', 'copy', 'cut', 'paste', 'formatting'):
        return text  # whether the text can be edited is not known on X11
    if need in ('url', 'urls'):
        urls = find_urls(text)
        return None if not urls or (need == 'url' and len(urls) != 1) else '\n'.join(urls)
    if need in ('email', 'emails'):
        mails = EMAIL.findall(text)
        return None if not mails or (need == 'email' and len(mails) != 1) else '\n'.join(mails)
    if need == 'path':
        path = os.path.expanduser(text.strip())
        return path if path.startswith('/') and '\n' not in path and os.path.exists(path) else None
    return None


def _options(config):
    values = {}
    for option in config.get('options') or []:
        kind = option.get('type')
        if 'default value' in option:
            value = option['default value']
        elif kind == 'boolean':
            value = True
        elif kind == 'multiple':
            value = (option.get('values') or [''])[0]
        else:
            value = ''
        if option.get('identifier'):
            values[str(option['identifier'])] = value
    return values


def _inside(folder, name):
    path = (folder / name).resolve()
    if not path.is_relative_to(folder.resolve()) or not path.is_file():
        raise ExtensionError(f'missing file {name}')
    return path


def _action(config, extension):
    for key, reason in UNSUPPORTED.items():
        if config.get(key):
            raise ExtensionError(f'uses {reason}')
    action = Action(extension, _local(config.get('title')) or extension.name, _local(config.get('icon')), 'steps')
    action.before, action.after = (re.sub(r'[-_]', ' ', str(config.get(k) or '')) for k in ('before', 'after'))
    action.identifier = str(config.get('identifier') or action.title)
    for step in (action.before, action.after):
        if step and step not in STEPS:
            raise ExtensionError(f'uses the unknown step "{step}"')
    if config.get('url'):
        action.kind, action.url = 'url', _local(config['url'])
    elif config.get('shell script') or config.get('shell script file'):
        action.kind = 'script'
        action.script = str(config.get('shell script') or '')
        action.script_file = str(config.get('shell script file') or '')
        action.stdin = str(config.get('stdin') or '')
        action.interpreter = _interpreter(config.get('interpreter'))
        body = action.script or _inside(extension.folder, action.script_file).read_text(errors='replace')
        if MAC_ONLY.search(body):
            raise ExtensionError('its script needs macOS')
    elif not action.before and not action.after:
        raise ExtensionError('has no action')
    if config.get('regex'):
        try:
            action.regex = re.compile(str(config['regex']))
        except re.error as error:
            raise ExtensionError(f'has a pattern Python cannot read: {error}') from None
    # An action without requirements needs just some text
    action.requirements = [r.strip().lower() if not r.lstrip('!').startswith('option-') else r
                           for r in _list(config.get('requirements'))]
    return action


def _interpreter(wanted):
    if not wanted:
        return ''
    name = Path(str(wanted)).name
    name = 'python3' if name.lower().startswith('python') and not name.lower().startswith('python2') else name
    found = shutil.which(name)
    if not found:
        raise ExtensionError(f'needs {name}, which is not installed')
    return found


def _read_config(folder):
    for name, parse in (('Config.yaml', yaml.safe_load), ('Config.json', json.loads),
                        ('Config.plist', lambda t: plistlib.loads(t.encode()))):
        path = folder / name
        if path.is_file():
            try:
                config = parse(path.read_text(encoding='utf-8'))
            except Exception as error:
                raise ExtensionError(f'{name} cannot be read: {error}') from None
            if not isinstance(config, dict):
                raise ExtensionError(f'{name} is not a list of settings')
            return _normalize(config)
    if any(folder.glob('Config.*')):
        raise ExtensionError('uses JavaScript')
    raise ExtensionError('has no Config file')


def load(folder, bundled=False):
    folder = Path(folder)
    config = _read_config(folder)
    name = _local(config.get('name')) or folder.stem
    extension = Extension(str(config.get('identifier') or folder.stem), name, folder, [], _options(config), bundled)
    shared = {k: v for k, v in config.items() if k not in ('actions', 'action', 'name', 'title', 'options', 'identifier')}
    parts = config.get('actions') or ([config['action']] if config.get('action') else [{'title': config.get('title')}])
    problem = None
    for part in parts:
        try:
            extension.actions.append(_action({**shared, **{k: v for k, v in part.items() if v is not None}}, extension))
        except ExtensionError as error:
            problem = error
    if not extension.actions:
        raise problem
    return extension


def load_all(folders):
    """Returns the usable extensions and [(folder name, reason)] for the others. A later one replaces an earlier one."""
    usable, skipped = {}, []
    for parent in folders:
        for folder in sorted(Path(parent).glob('*.popclipext')):
            try:
                extension = load(folder, bundled=Path(parent) == BUNDLED)
                usable.pop(extension.identifier, None)
                usable[extension.identifier] = extension
            except (ExtensionError, OSError, AttributeError, TypeError) as error:
                skipped.append((folder.name, str(error)))
    return list(usable.values()), skipped
