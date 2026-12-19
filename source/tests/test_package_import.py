"""Regression: load the plugin as a Sublime package named "KM-markdown-copy".

Sublime loads packages under their directory name, which here contains spaces,
so only relative imports can work. The vendored mistune must resolve entirely
inside the package: no top-level ``mistune`` module, no ``typing_extensions``
(absent on Sublime's Python 3.8 host), and no sys.path mutation.
"""
import importlib
import importlib.util
import os
import sys
import types
import unittest
from unittest import mock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = "KM-markdown-copy"


def _is_ours(name):
    return name == PKG or name.startswith(PKG + ".")


def _is_top_level_vendor(name):
    return (name in ("mistune", "km_md_vendor", "km_md_core", "km_md_clipboard")
            or name.startswith(("mistune.", "km_md_vendor.")))


class PackageImportTest(unittest.TestCase):
    def setUp(self):
        saved = {k: v for k, v in sys.modules.items()
                 if _is_ours(k) or _is_top_level_vendor(k)}
        for k in saved:
            del sys.modules[k]

        def restore():
            for k in [k for k in sys.modules if _is_ours(k) or _is_top_level_vendor(k)]:
                del sys.modules[k]
            sys.modules.update(saved)
        self.addCleanup(restore)

        # Project root must NOT be importable: everything goes through the package.
        clean_path = [p for p in sys.path
                      if os.path.abspath(p or os.curdir) != PROJECT_ROOT]
        p = mock.patch.object(sys, "path", clean_path)
        p.start()
        self.addCleanup(p.stop)
        self.path_before = list(sys.path)

        # None in sys.modules makes any `import X` raise ImportError, simulating
        # a host without these modules regardless of the running interpreter.
        blocked = {"mistune": None, "typing_extensions": None,
                   "km_md_vendor": None, "km_md_core": None,
                   "km_md_clipboard": None}
        p = mock.patch.dict(sys.modules, blocked)
        p.start()
        self.addCleanup(p.stop)

    def _load_package(self):
        spec = importlib.util.spec_from_file_location(
            PKG, os.path.join(PROJECT_ROOT, "__init__.py"),
            submodule_search_locations=[PROJECT_ROOT])
        pkg = importlib.util.module_from_spec(spec)
        sys.modules[PKG] = pkg
        if os.path.exists(spec.origin):
            spec.loader.exec_module(pkg)
        return pkg

    def _assert_no_pollution(self):
        self.assertEqual(sys.path, self.path_before, "sys.path must not be modified")
        for name in ("mistune", "typing_extensions", "km_md_vendor",
                     "km_md_core", "km_md_clipboard"):
            self.assertIsNone(sys.modules.get(name),
                              "top-level %r must not be imported" % name)
        leaked = [k for k in sys.modules
                  if k.startswith(("mistune.", "km_md_vendor."))]
        self.assertEqual(leaked, [])

    def test_core_loads_and_renders_under_spaced_package_name(self):
        self._load_package()
        core = importlib.import_module(PKG + ".km_md_core")
        html = core.render_html("# T\n\n~~d~~\n\n| A |\n|---|\n| 1 |\n\n- [x] t\n")
        self.assertIn("<h1>T</h1>", html)
        self.assertIn("<del>d</del>", html)
        self.assertIn("<table", html)
        self.assertIn('type="checkbox"', html)
        payload = core.build_rich_payload("**b** [l](https://example.com)")
        self.assertIn("<strong", payload["html"])
        self.assertIn("b", payload["text"])
        self.assertIn(PKG + ".km_md_vendor.mistune", sys.modules)
        self._assert_no_pollution()

    def test_plugin_module_loads_under_spaced_package_name(self):
        sublime = types.ModuleType("sublime")
        sublime_plugin = types.ModuleType("sublime_plugin")
        sublime_plugin.TextCommand = type("TextCommand", (object,), {})
        with mock.patch.dict(sys.modules, {"sublime": sublime,
                                           "sublime_plugin": sublime_plugin}):
            self._load_package()
            mod = importlib.import_module(PKG + ".km_markdown_copy")
        self.assertEqual(mod.km_md_core.__name__, PKG + ".km_md_core")
        self.assertEqual(mod.km_md_clipboard.__name__, PKG + ".km_md_clipboard")
        self._assert_no_pollution()


if __name__ == "__main__":
    unittest.main()
