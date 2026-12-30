import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('validate', Path(__file__).resolve().parents[1] / 'scripts/validate.py')
validate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(validate)


class StandaloneValidation(unittest.TestCase):
    def test_reads_all_interfaces_from_toc(self):
        toc = "## Interface: 120105, 120107, 120200, 16001, 16002\r\n"
        self.assertEqual(validate.interfaces(toc), [120105, 120107, 120200, 16001, 16002])
        for bad in ["", "## Interface: 120107", "## Interface: 16001", "## Interface: 120107, ,16002", toc + toc]:
            with self.assertRaises(ValueError):
                validate.interfaces(bad)

    def test_unused_paths_and_local_bindings(self):
        code = """
local check = addon.functions.NewCheck
function meter:Deferred()
    if not self.ready and addon.functions.MouseIsOver(frame) then return end
    return addon.PixelUtil.Snap(1)
end"""
        self.assertEqual(list(validate.helper_references(code)), [
            ('functions.NewCheck', 2), ('functions.MouseIsOver', 4), ('PixelUtil.Snap', 5)])

    def test_table_alias_and_guarded_bindings(self):
        code = """local f = addon.functions
function f.LocalHelper() end
local optional = f.GetOptions
if optional then return optional() end
if not f.Init then return end
local init = f.Init
return f.Required()
"""
        self.assertEqual(list(validate.helper_references(code)), [('functions.Required', 7)])

    def test_ignores_comments_and_strings(self):
        code = """
-- addon.functions.Comment()
--[=[ addon.functions.LongComment()
]=]
local text = 'addon.functions.String()'
local data = [[ addon.functions.LongString() ]]
return addon.functions.Real()
"""
        self.assertEqual(list(validate.helper_references(code)), [('functions.Real', 7)])

    def test_requires_context_menu_methods_even_with_a_guard(self):
        code = ("local menu = addon.ContextMenu\n"
                "if not menu then return end\n"
                "menu.OpenMenu(owner, description, anchor)\n"
                "if addon.ContextMenu then addon.ContextMenu.CreateContextMenu(owner, build) end")
        self.assertEqual(list(validate.helper_references(code)), [
            ('ContextMenu.OpenMenu', 3), ('ContextMenu.CreateContextMenu', 4)])

    def test_guard_does_not_exempt_later_call(self):
        code = """if addon.functions.SortVisibilityRuleOptions then return addon.functions.SortVisibilityRuleOptions(opts) end
addon.functions.SortVisibilityRuleOptions(opts)
"""
        self.assertEqual(list(validate.helper_references(code)), [('functions.SortVisibilityRuleOptions', 2)])
