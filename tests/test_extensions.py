"""Run with: python3 -m unittest discover tests"""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from kopybara import extensions as ext  # noqa: E402


class Case(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(suffix='.popclipext')
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def make(self, text, name='Config.yaml'):
        (self.folder / name).write_text(text)
        return ext.load(self.folder)

    def address(self, extension, text, **options):
        action = extension.actions[0]
        values = {**extension.options, **options}
        match = action.match(text, values)
        return match and action.target(match, values)

    def test_bundled(self):
        found, skipped = ext.load_all([ext.BUNDLED])
        self.assertEqual((len(found), skipped), (4, []))
        by_name = {e.identifier: e for e in found}
        self.assertEqual(self.address(by_name['kopybara.search'], 'čaj & káva'),
                         'https://www.google.com/search?q=%C4%8Daj%20%26%20k%C3%A1va')
        self.assertIn('tl=sk&', self.address(by_name['kopybara.translate'], 'tea', language='sk'))
        link = by_name['kopybara.open-link']
        self.assertEqual(self.address(link, 'pozri www.example.sk/a?b=1.'), 'https://www.example.sk/a?b=1')
        self.assertEqual(self.address(link, 'HTTP://Example.com'), 'HTTP://Example.com')
        for text in ('obyčajný text', 'jan@example.sk', 'a.com a b.com', 'file:///etc/passwd', 'javascript:alert(1)'):
            self.assertIsNone(self.address(link, text), text)

    def test_old_plist(self):
        extension = self.make('''<?xml version="1.0"?><plist version="1.0"><dict>
<key>Extension Name</key><string>Wiki</string><key>Extension Identifier</key><string>w</string>
<key>Actions</key><array><dict><key>Title</key><string>Wikipedia</string>
<key>Regular Expression</key><string>(?s)^.{1,20}$</string>
<key>URL</key><string>https://{popclip option site}/?s={popclip text}</string></dict></array>
<key>Options</key><array><dict><key>Option Identifier</key><string>site</string><key>Option Type</key>
<string>multiple</string><key>Option Values</key><array><string>sk.wikipedia.org</string></array></dict></array>
</dict></plist>''', 'Config.plist')
        self.assertEqual(self.address(extension, 'x y'), 'https://sk.wikipedia.org/?s=x%20y')
        self.assertIsNone(self.address(extension, 'x' * 21))

    def test_requirements(self):
        extension = self.make('name: a\nurl: https://a/***\nrequirements: [email, option-on=1, "!url"]\n'
                              'options: [{identifier: "on", type: string, default value: "1"}]')
        self.assertEqual(self.address(extension, 'píš na jan@skola.sk'), 'https://a/jan%40skola.sk')
        self.assertIsNone(self.address(extension, 'jan@skola.sk', on='0'))
        self.assertIsNone(self.address(extension, 'jan@skola.sk a https://b.sk'))

    def test_refused(self):
        for text, reason in (('javascript: return 1', 'JavaScript'), ('applescript: beep', 'AppleScript'),
                             ('shell script: pbcopy', 'macOS'), ('shell script file: ../x.sh', 'missing file'),
                             ('shell script: a\ninterpreter: nonsense9', 'not installed'), ('regex: "("\nurl: https://a', 'pattern'),
                             ('icon: x', 'no action'), ('- a', 'not a list'), ('a: [', 'cannot be read')):
            with self.assertRaisesRegex(ext.ExtensionError, reason, msg=text):
                self.make(text if text[0] in '-a:' and ':' not in text[:3] or text == 'a: [' else 'name: x\n' + text)

    def test_only_web_addresses(self):
        for url in ('file:///etc/passwd', 'ssh://a/***', '{popclip option x}***'):
            with self.assertRaises(ext.ExtensionError):
                self.address(self.make(f'name: x\nurl: "{url}"'), 'text')

    def test_script_values(self):
        extension = self.make('name: x\nshellScript: cat\noptions: [{identifier: my-flag, type: boolean}]')
        action = extension.actions[0]
        values = action.environment(action.match('a\0b', {}), extension.options)
        self.assertEqual((values['POPCLIP_TEXT'], values['POPCLIP_OPTION_MY_FLAG']), ('ab', '1'))

    def test_fingerprint_follows_every_file(self):
        extension = self.make('name: x\nshell script file: a.sh') if (self.folder / 'a.sh').write_text('echo 1') else None
        before = extension.fingerprint()
        (self.folder / 'a.sh').write_text('echo 2')
        self.assertNotEqual(before, extension.fingerprint())


if __name__ == '__main__':
    unittest.main()
