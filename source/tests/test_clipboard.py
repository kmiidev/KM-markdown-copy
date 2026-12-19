"""Native rich clipboard tests (all subprocess calls mocked; nothing touches a clipboard).

API under test (km_md_clipboard.py):
    class ClipboardError(Exception)
    copy_rich(payload: dict) -> None
        payload = {"html": str, "text": str} (from km_md_core.build_rich_payload)
        On sys.platform != "darwin": raise ClipboardError mentioning macOS, run nothing.
        On darwin:
          1. subprocess.run(["/usr/bin/textutil", ...fixed args...],
                            input=<html utf-8 bytes>, timeout=..., shell=False)
             -> RTF bytes on stdout; must start with b"{\\rtf" and returncode 0.
          2. subprocess.run(["/usr/bin/osascript", "-l", "JavaScript", ...fixed script...],
                            input=<bytes containing base64 of html/rtf/text>, timeout=...)
             writing public.html, public.rtf, public.utf8-plain-text in one operation.
        Any failure/timeout raises ClipboardError (no plain-text fallback).
The module must use `import sys` and `import subprocess` (tests patch
km_md_clipboard.sys.platform and km_md_clipboard.subprocess.run).
"""
import base64
import importlib
import os
import subprocess
import sys
import unittest
from unittest import mock

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)  # test-only path setup

RTF = b"{\\rtf1\\ansi converted}"
PAYLOAD = {
    "html": '<!DOCTYPE html><html><body><p>Hi "there" café `x` $(rm -rf ~)</p></body></html>',
    "text": 'Hi "there" café `x` $(rm -rf ~)',
}


def _load_clipboard():
    try:
        return importlib.import_module("km_md_clipboard")
    except ModuleNotFoundError as exc:
        if exc.name == "km_md_clipboard":
            return None
        raise


def _done(args, stdout=b"", returncode=0):
    return subprocess.CompletedProcess(args, returncode, stdout=stdout, stderr=b"")


class CopyRichTest(unittest.TestCase):
    def setUp(self):
        self.clip = _load_clipboard()
        self.assertIsNotNone(self.clip, "missing implementation: km_md_clipboard.py not found")
        for name in ("copy_rich", "ClipboardError"):
            self.assertTrue(hasattr(self.clip, name),
                            "missing implementation: km_md_clipboard.%s not defined" % name)
        # Safety net: no real process may ever be spawned by these tests.
        for target in ("run", "Popen", "call", "check_call", "check_output"):
            p = mock.patch.object(self.clip.subprocess, target,
                                  side_effect=AssertionError("unmocked subprocess." + target))
            p.start()
            self.addCleanup(p.stop)

    def _run_darwin(self, side_effect, payload=PAYLOAD):
        run = mock.Mock(side_effect=side_effect)
        with mock.patch.object(self.clip.sys, "platform", "darwin"), \
                mock.patch.object(self.clip.subprocess, "run", run):
            self.clip.copy_rich(payload)
        return run

    def _ok(self, args, **kwargs):
        if args[0] == "/usr/bin/textutil":
            return _done(args, stdout=RTF)
        return _done(args)

    def test_non_macos_raises_without_subprocess(self):
        run = mock.Mock()
        with mock.patch.object(self.clip.sys, "platform", "linux"), \
                mock.patch.object(self.clip.subprocess, "run", run):
            with self.assertRaises(self.clip.ClipboardError) as ctx:
                self.clip.copy_rich(PAYLOAD)
        self.assertIn("macos", str(ctx.exception).lower())
        run.assert_not_called()

    def test_textutil_then_osascript_fixed_executables(self):
        run = self._run_darwin(self._ok)
        self.assertEqual(run.call_count, 2)
        first, second = run.call_args_list
        self.assertEqual(first.args[0][0], "/usr/bin/textutil")
        self.assertEqual(second.args[0][0], "/usr/bin/osascript")
        self.assertIn("JavaScript", second.args[0])

    def test_safe_subprocess_kwargs(self):
        run = self._run_darwin(self._ok)
        for c in run.call_args_list:
            self.assertIsInstance(c.args[0], list, "argv must be a list")
            self.assertFalse(c.kwargs.get("shell", False), "shell=True forbidden")
            timeout = c.kwargs.get("timeout")
            self.assertIsNotNone(timeout, "timeout required")
            self.assertTrue(0 < timeout <= 30, "timeout must be bounded")
            self.assertIsInstance(c.kwargs.get("input"), bytes, "content via stdin bytes")

    def test_content_only_via_stdin_and_argv_fixed(self):
        run1 = self._run_darwin(self._ok)
        other = {"html": "<html><body><p>Different</p></body></html>", "text": "Different"}
        run2 = self._run_darwin(self._ok, payload=other)
        for a, b in zip(run1.call_args_list, run2.call_args_list):
            self.assertEqual(a.args[0], b.args[0], "argv must not depend on content")
        for c in run1.call_args_list:
            argv = "\n".join(c.args[0])
            self.assertNotIn("rm -rf", argv)
            self.assertNotIn("there", argv)
        self.assertEqual(run1.call_args_list[0].kwargs["input"],
                         PAYLOAD["html"].encode("utf-8"))

    def test_osascript_receives_all_representations_base64(self):
        run = self._run_darwin(self._ok)
        osa = run.call_args_list[1]
        stdin = osa.kwargs["input"].decode("ascii")
        for raw in (PAYLOAD["html"].encode("utf-8"), RTF, PAYLOAD["text"].encode("utf-8")):
            self.assertIn(base64.b64encode(raw).decode("ascii"), stdin)
        script = "\n".join(osa.args[0])
        for uti in ("public.html", "public.rtf", "public.utf8-plain-text"):
            self.assertIn(uti, script)
        self.assertIn("NSPasteboard", script)
        self.assertIn("clearContents", script)

    def test_conversion_failure_skips_osascript(self):
        cases = {
            "nonzero": lambda a, **k: _done(a, stdout=RTF, returncode=1),
            "empty": lambda a, **k: _done(a, stdout=b""),
            "not_rtf": lambda a, **k: _done(a, stdout=b"<html>"),
            "timeout": mock.Mock(side_effect=subprocess.TimeoutExpired("textutil", 10)),
            "oserror": mock.Mock(side_effect=OSError("missing")),
        }
        for name, effect in cases.items():
            with self.subTest(name):
                calls = []

                def side(args, _effect=effect, **kw):
                    calls.append(args[0])
                    if args[0] == "/usr/bin/textutil":
                        return _effect(args, **kw)
                    return _done(args)

                with self.assertRaises(self.clip.ClipboardError):
                    self._run_darwin(side)
                self.assertNotIn("/usr/bin/osascript", calls)

    def test_osascript_failure_raises(self):
        def side(args, **kw):
            if args[0] == "/usr/bin/textutil":
                return _done(args, stdout=RTF)
            return _done(args, returncode=1)

        with self.assertRaises(self.clip.ClipboardError):
            self._run_darwin(side)


if __name__ == "__main__":
    unittest.main()
