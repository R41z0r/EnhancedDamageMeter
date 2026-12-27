#!/usr/bin/env python3
import importlib.util
import io
from pathlib import Path
import unittest
from unittest.mock import patch
import zipfile

spec = importlib.util.spec_from_file_location('auto_release', Path(__file__).resolve().parents[1] / 'scripts/auto_release.py')
auto = importlib.util.module_from_spec(spec)
spec.loader.exec_module(auto)

class ReleaseSelection(unittest.TestCase):
    def release(self, tag, asset=None, **kwargs):
        return dict(tag_name=tag, assets=[dict(name=asset or f'EnhanceQoL-{tag}.zip')],
                    draft=kwargs.get('draft', False), prerelease=kwargs.get('prerelease', False),
                    published_at=kwargs.get('published_at', '2026-10-13T12:00:00Z'))

    def test_skip_unpublished_prerelease_and_other_flavors(self):
        cases = [self.release('13.12.2', draft=True), self.release('13.12.3', prerelease=True),
                 self.release('13.12.4', asset='EnhanceQoL-13.12.4-forever.zip'),
                 self.release('13.12.5', asset='EnhanceQoL-13.12.5-bcc.zip'),
                 self.release('13.12.6-beta1')]
        self.assertIsNone(auto.latest_retail([cases]))

    def test_paginated_unsorted_releases(self):
        old = self.release('13.12.0', published_at='2026-10-12T12:00:00Z')
        new = self.release('13.13.0')
        self.assertEqual(auto.latest_retail([[new], [old]])['tag_name'], '13.13.0')

class PayloadChanges(unittest.TestCase):
    def test_additions_removals_and_changes(self):
        self.assertEqual(auto.differences({'same': b'a', 'removed': b'a', 'changed': b'a'},
                                         {'same': b'a', 'added': b'a', 'changed': b'b'}),
                         ['added', 'changed', 'removed'])

    def test_identical_payload(self):
        self.assertEqual(auto.differences({'runtime.lua': b'a'}, {'runtime.lua': b'a'}), [])

    def test_published_baseline_and_hotfix(self):
        archive = io.BytesIO()
        with zipfile.ZipFile(archive, 'w') as package:
            package.writestr('EnhancedDamageMeter/EnhancedDamageMeter.toc', '## Version: 13.32.0.1\r\n')
            package.writestr('EnhancedDamageMeter/DamageMeter.lua', 'return true\r\n')
            package.writestr('EnhancedDamageMeter/Icons/Icon.tga', b'\r\n')
        before = auto.published_package(archive, '13.32.0.1')
        self.assertEqual(before[auto.TOC], b'## Version: @project-version@\n')
        self.assertEqual(before['DamageMeter.lua'], b'return true\n')
        self.assertEqual(before['Icons/Icon.tga'], b'\r\n')
        with self.assertRaises(ValueError):
            auto.published_package(archive, '13.32.0')

    def test_skip_only_unrelated_translations(self):
        usage = auto.locale_usage({'DamageMeter.lua': b'local name = L["damageMeter"]\nrule("visibility", L[label])'})
        self.assertFalse(auto.relevant_delta('@@ -1 +1 @@\n-L["otherFeature"] = "old"\n+L["otherFeature"] = "new"', usage))
        for key in ('damageMeter', 'visibility', 'xpBarTextExtra1', 'Center text'):
            self.assertTrue(auto.relevant_delta(f'+L["{key}"] = "new"', usage))
        for line in ('-L["otherFeature"] =', '+    "continuation"', '+if not L then return end'):
            self.assertTrue(auto.relevant_delta(line, usage))
        unknown = auto.locale_usage({'DamageMeter.lua': b'local name = L[dynamicKey]'})
        self.assertTrue(auto.relevant_delta('+L["unknown"] = "new"', unknown))

    def test_preflight_considers_unpublished_host_changes(self):
        files = {name: (auto.ROOT / name).read_bytes() for name in
                 ('Core.lua', 'Functions.lua', 'Settings.lua', 'Icons/Icon.tga', auto.TOC)}
        with patch.object(auto.subprocess, 'check_output', return_value='') as diff:
            self.assertFalse(auto.needs_build('.', 'old', 'new', files))
            diff.return_value = 'EnhanceQoLDamageMeter/DamageMeter.lua'
            self.assertTrue(auto.needs_build('.', 'old', 'new', files))
            diff.side_effect = ['EnhanceQoL/Locales/enUS.lua', '+L["otherFeature"] = "new"']
            self.assertFalse(auto.needs_build('.', 'old', 'new', files))
            files['Functions.lua'] = b'-- old host'
            self.assertTrue(auto.needs_build('.', 'old', 'new', files))


if __name__ == '__main__':
    unittest.main()
