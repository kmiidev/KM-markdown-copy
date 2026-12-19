# Third-Party Notices

## mistune 3.1.3

- Location: `km_md_vendor/mistune/`
- Upstream: https://github.com/lepture/mistune
- License: BSD-3-Clause (Copyright (c) 2014, Hsiaoming Yang)

### Local modifications

- `km_md_vendor/mistune/plugins/__init__.py` (`import_plugin`): built-in
  plugin names (e.g. `"strikethrough"`, `"table"`) are mapped in upstream's
  `_plugins` registry to hardcoded `mistune.plugins.*` paths, which require a
  top-level `mistune` package. The vendored copy rewrites the
  `mistune.plugins` prefix to the module's own fully qualified `__name__`, so
  plugins resolve inside whatever package prefix the vendor tree is loaded
  under (including Sublime Text package names containing spaces). Explicit
  user-supplied dotted plugin paths are still imported as given.
- `km_md_vendor/mistune/core.py`: on Python < 3.11, upstream imports `Self`
  from `typing_extensions`, which is not available in Sublime Text's Python
  3.8 plugin host. The vendored copy instead defines `Self = TypeVar("Self")`
  (it is used only in a type annotation), removing the external dependency.
  Behaviour is unchanged.

No other upstream code was changed.
