"""Plugin command tests using minimal in-memory sublime / sublime_plugin stubs.

API under test (km_markdown_copy.py, top-level plugin module):
    class KmMarkdownCopyCommand(sublime_plugin.TextCommand)
        run(edit, format="html" | "rich")
    Module attributes used/patched by tests: km_md_core, km_md_clipboard.
    Main thread: collect nonempty selections sorted by position, joined with "\\n\\n";
    whole buffer if none. Render/clipboard work via sublime.set_timeout_async;
    sublime.set_clipboard / status / errors via sublime.set_timeout (main thread).
"""
import importlib
import os
import sys
import types
import unittest
from unittest import mock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)  # test-only path setup


class Region(object):
    def __init__(self, a, b=None):
        self.a, self.b = a, (a if b is None else b)

    def begin(self):
        return min(self.a, self.b)

    def end(self):
        return max(self.a, self.b)

    def empty(self):
        return self.a == self.b

    def size(self):
        return self.end() - self.begin()


class FakeView(object):
    def __init__(self, text, regions):
        self._text, self._sel, self.mutations = text, regions, []

    def sel(self):
        return list(self._sel)

    def size(self):
        return len(self._text)

    def substr(self, region):
        return self._text[region.begin():region.end()]

    def _mutate(self, name):
        def f(*a, **k):
            self.mutations.append(name)
        return f

    def __getattr__(self, name):
        if name in ("insert", "replace", "erase", "run_command"):
            return self._mutate(name)
        raise AttributeError(name)


def _make_stubs(log):
    state = {"thread": "main"}
    sublime = types.ModuleType("sublime")
    sublime.Region = Region

    def set_timeout(fn, delay=0):
        prev, state["thread"] = state["thread"], "main"
        try:
            fn()
        finally:
            state["thread"] = prev

    def set_timeout_async(fn, delay=0):
        prev, state["thread"] = state["thread"], "async"
        try:
            fn()
        finally:
            state["thread"] = prev

    def record(name):
        def f(*args, **kwargs):
            log.append((name, state["thread"], args))
        return f

    sublime.set_timeout = set_timeout
    sublime.set_timeout_async = set_timeout_async
    sublime.set_clipboard = record("set_clipboard")
    sublime.status_message = record("status_message")
    sublime.error_message = record("error_message")
    sublime.message_dialog = record("message_dialog")

    plugin = types.ModuleType("sublime_plugin")

    class TextCommand(object):
        def __init__(self, view):
            self.view = view

    class WindowCommand(object):
        def __init__(self, window):
            self.window = window

    plugin.TextCommand = TextCommand
    plugin.WindowCommand = WindowCommand
    plugin.EventListener = object
    return sublime, plugin, state


class _PluginBase(unittest.TestCase):
    def setUp(self):
        self.log = []
        sublime, sublime_plugin, self.state = _make_stubs(self.log)
        patcher = mock.patch.dict(sys.modules, {"sublime": sublime,
                                                "sublime_plugin": sublime_plugin})
        patcher.start()
        self.addCleanup(patcher.stop)
        sys.modules.pop("km_markdown_copy", None)
        self.addCleanup(sys.modules.pop, "km_markdown_copy", None)
        try:
            self.mod = importlib.import_module("km_markdown_copy")
        except ModuleNotFoundError as exc:
            if exc.name != "km_markdown_copy":
                raise
            self.fail("missing implementation: km_markdown_copy.py not found")
        for name in ("KmMarkdownCopyCommand", "km_md_core", "km_md_clipboard"):
            self.assertTrue(hasattr(self.mod, name),
                            "missing implementation: km_markdown_copy.%s" % name)
        self.copy_rich = mock.Mock()
        self._rich_patcher = mock.patch.object(
            self.mod.km_md_clipboard, "copy_rich", self.copy_rich)
        self._rich_patcher.start()
        self.addCleanup(self._rich_patcher.stop)

    def run_cmd(self, view, fmt):
        self.mod.KmMarkdownCopyCommand(view).run(object(), format=fmt)

    def calls(self, name):
        return [c for c in self.log if c[0] == name]

    def spy(self, attr):
        real = getattr(self.mod.km_md_core, attr)
        seen = []

        def wrapper(md):
            seen.append((md, self.state["thread"]))
            return real(md)

        p = mock.patch.object(self.mod.km_md_core, attr, wrapper)
        p.start()
        self.addCleanup(p.stop)
        return seen


class PluginTest(_PluginBase):
    def test_command_class_is_text_command(self):
        self.assertTrue(issubclass(self.mod.KmMarkdownCopyCommand,
                                   sys.modules["sublime_plugin"].TextCommand))

    def test_html_selections_sorted_and_joined(self):
        text = "# One\n\nskip\n\n**Two**\n"
        two = text.index("**Two**")
        view = FakeView(text, [Region(two, two + 7), Region(5, 5), Region(0, 5)])
        seen = self.spy("render_html")
        self.run_cmd(view, "html")
        self.assertEqual(seen[0][0], "# One\n\n**Two**")
        self.assertEqual(seen[0][1], "async", "render off the main thread")
        clip = self.calls("set_clipboard")
        self.assertEqual(len(clip), 1)
        self.assertEqual(clip[0][1], "main", "set_clipboard on main thread")
        self.assertIn("<h1>One</h1>", clip[0][2][0])
        self.assertIn("<strong>Two</strong>", clip[0][2][0])
        self.assertNotIn("skip", clip[0][2][0])
        self.assertEqual(view.mutations, [])
        self.copy_rich.assert_not_called()

    def test_reversed_region_handled(self):
        view = FakeView("abc **x** def", [Region(9, 4)])
        seen = self.spy("render_html")
        self.run_cmd(view, "html")
        self.assertEqual(seen[0][0], "**x**")

    def test_whole_buffer_fallback(self):
        text = "# All\n\nbody"
        view = FakeView(text, [Region(3, 3)])
        seen = self.spy("render_html")
        self.run_cmd(view, "html")
        self.assertEqual(seen[0][0], text)
        self.assertEqual(view.mutations, [])

    def test_rich_uses_payload_and_copy_rich_async(self):
        text = "# Rich\n\n*em*"
        view = FakeView(text, [Region(0, 0)])
        seen = self.spy("build_rich_payload")
        threads = []
        self.copy_rich.side_effect = lambda payload: threads.append(self.state["thread"])
        self.run_cmd(view, "rich")
        self.assertEqual(seen[0][0], text)
        self.copy_rich.assert_called_once()
        payload = self.copy_rich.call_args.args[0]
        self.assertIn("<h1", payload["html"])
        self.assertIn("Rich", payload["text"])
        self.assertEqual(threads, ["async"], "native clipboard work off main thread")
        self.assertEqual(self.calls("set_clipboard"), [], "rich must not fall back to plain")
        self.assertTrue(all(c[1] == "main" for c in self.calls("status_message")))
        self.assertEqual(view.mutations, [])

    def test_empty_input_reports_and_copies_nothing(self):
        for fmt in ("html", "rich"):
            with self.subTest(fmt=fmt):
                del self.log[:]
                self.run_cmd(FakeView("  \n\t\n", [Region(0, 0)]), fmt)
                self.assertEqual(self.calls("set_clipboard"), [])
                self.copy_rich.assert_not_called()
                msgs = " ".join(str(c[2]) for c in self.log
                                if c[0] in ("status_message", "error_message"))
                self.assertIn("empty", msgs.lower())

    def test_unsupported_rich_platform_surfaced(self):
        err = self.mod.km_md_clipboard.ClipboardError(
            "Rich Text copy is only supported on macOS")
        self.copy_rich.side_effect = err
        self.run_cmd(FakeView("hello", [Region(0, 0)]), "rich")
        errors = self.calls("error_message")
        self.assertEqual(len(errors), 1, "error must be shown to the user")
        self.assertEqual(errors[0][1], "main")
        self.assertIn("macOS", errors[0][2][0])
        self.assertEqual(self.calls("set_clipboard"), [], "no silent plain-text fallback")

    def test_real_copy_rich_on_linux_surfaces_error(self):
        self._rich_patcher.stop()  # use the real copy_rich
        with mock.patch.object(self.mod.km_md_clipboard.sys, "platform", "linux"), \
                mock.patch.object(self.mod.km_md_clipboard.subprocess, "run",
                                  side_effect=AssertionError("subprocess must not run")):
            self.run_cmd(FakeView("hello", [Region(0, 0)]), "rich")
        self.assertIn("macOS", self.calls("error_message")[0][2][0])


class QueuedOrderingTest(_PluginBase):
    """Regression: a stale (older) copy request must never overwrite a newer one.

    set_timeout / set_timeout_async only enqueue here, so the test can control
    exactly when worker and main-thread callbacks run.
    """

    def setUp(self):
        super(QueuedOrderingTest, self).setUp()
        self.main_q, self.async_q = [], []
        sublime = sys.modules["sublime"]
        sublime.set_timeout = lambda fn, delay=0: self.main_q.append(fn)
        sublime.set_timeout_async = lambda fn, delay=0: self.async_q.append(fn)

    def _step(self, queue, thread):
        fn = queue.pop(0)
        prev, self.state["thread"] = self.state["thread"], thread
        try:
            fn()
        finally:
            self.state["thread"] = prev

    def step_async(self):
        self._step(self.async_q, "async")

    def step_main(self):
        self._step(self.main_q, "main")

    def drain(self):
        while self.async_q or self.main_q:
            while self.async_q:
                self.step_async()
            while self.main_q:
                self.step_main()

    def clipboard_values(self):
        return [c[2][0] for c in self.calls("set_clipboard")]

    def test_html_older_main_callback_pending_newer_wins(self):
        self.run_cmd(FakeView("# Old", [Region(0, 0)]), "html")
        self.run_cmd(FakeView("# New", [Region(0, 0)]), "html")
        self.assertEqual(self.clipboard_values(), [], "nothing written synchronously")
        self.drain()  # both workers finish, then both main callbacks run in order
        values = self.clipboard_values()
        self.assertEqual(len(values), 1, values)
        self.assertIn("New", values[0])

    def test_html_older_worker_finishes_last(self):
        self.run_cmd(FakeView("# Old", [Region(0, 0)]), "html")
        self.run_cmd(FakeView("# New", [Region(0, 0)]), "html")
        old_work = self.async_q.pop(0)
        self.step_async()           # newer worker
        while self.main_q:
            self.step_main()        # newer result written
        self.async_q.append(old_work)
        self.drain()                # stale worker + its main callback
        values = self.clipboard_values()
        self.assertEqual(len(values), 1, values)
        self.assertIn("New", values[0])
        self.assertFalse(any("Old" in v for v in values))

    def test_html_old_worker_done_before_new_request(self):
        self.run_cmd(FakeView("# Old", [Region(0, 0)]), "html")
        self.step_async()           # old worker done, main write still queued
        self.run_cmd(FakeView("# New", [Region(0, 0)]), "html")
        self.drain()
        values = self.clipboard_values()
        self.assertEqual(len(values), 1, values)
        self.assertIn("New", values[0])

    def test_rich_older_pending_worker_does_not_write(self):
        written = []
        self.copy_rich.side_effect = lambda payload: written.append(payload["text"])
        self.run_cmd(FakeView("Old text", [Region(0, 0)]), "rich")
        self.run_cmd(FakeView("New text", [Region(0, 0)]), "rich")
        self.drain()
        self.assertEqual(len(written), 1, written)
        self.assertIn("New text", written[0])
        self.assertEqual(self.calls("set_clipboard"), [])

    def test_mixed_formats_latest_request_wins(self):
        written = []
        self.copy_rich.side_effect = lambda payload: written.append(payload["text"])
        self.run_cmd(FakeView("Old text", [Region(0, 0)]), "rich")
        self.run_cmd(FakeView("# New", [Region(0, 0)]), "html")
        self.drain()
        self.assertEqual(written, [], "stale rich request must not touch the clipboard")
        values = self.clipboard_values()
        self.assertEqual(len(values), 1, values)
        self.assertIn("New", values[0])

    def test_single_request_still_copies(self):
        self.run_cmd(FakeView("# Only", [Region(0, 0)]), "html")
        self.drain()
        self.assertEqual(len(self.clipboard_values()), 1)
        self.assertEqual(self.calls("error_message"), [])


if __name__ == "__main__":
    unittest.main()
