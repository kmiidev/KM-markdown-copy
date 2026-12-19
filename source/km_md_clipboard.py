"""macOS native rich clipboard writer (HTML + RTF + plain text in one operation).

Document content never appears in argv or script source: it is sent as
base64 JSON on standard input to fixed commands, with shell=False.
"""
import base64
import json
import subprocess
import sys

TIMEOUT = 20  # seconds, per subprocess

TEXTUTIL_ARGV = [
    "/usr/bin/textutil", "-stdin", "-stdout", "-noload",
    "-format", "html", "-inputencoding", "UTF-8",
    "-convert", "rtf", "-encoding", "UTF-8",
]

# Fixed JXA program. Reads {"html","rtf","text"} (each base64) as JSON from stdin.
JXA_SCRIPT = r"""
ObjC.import('Foundation');
ObjC.import('AppKit');
var input = $.NSFileHandle.fileHandleWithStandardInput.readDataToEndOfFile;
var json = $.NSString.alloc.initWithDataEncoding(input, $.NSUTF8StringEncoding);
if (json.isNil()) { throw new Error('stdin is not UTF-8'); }
var p = JSON.parse(ObjC.unwrap(json));
function dataOf(b64) {
  var d = $.NSData.alloc.initWithBase64EncodedStringOptions($(b64), 0);
  if (d.isNil()) { throw new Error('invalid base64 payload'); }
  return d;
}
var items = [[dataOf(p.html), 'public.html'],
             [dataOf(p.rtf), 'public.rtf'],
             [dataOf(p.text), 'public.utf8-plain-text']];
var pb = $.NSPasteboard.generalPasteboard;
pb.clearContents;
items.forEach(function (it) {
  if (!pb.setDataForType(it[0], $(it[1]))) { throw new Error('failed to set ' + it[1]); }
});
'ok';
"""

OSASCRIPT_ARGV = ["/usr/bin/osascript", "-l", "JavaScript", "-e", JXA_SCRIPT]


class ClipboardError(Exception):
    pass


def _run(argv, data, what):
    try:
        proc = subprocess.run(argv, input=data, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=TIMEOUT, shell=False)
    except subprocess.TimeoutExpired:
        raise ClipboardError("%s timed out after %d seconds" % (what, TIMEOUT))
    except OSError as exc:
        raise ClipboardError("could not run %s: %s" % (what, exc))
    if proc.returncode != 0:
        err = (proc.stderr or b"").decode("utf-8", "replace").strip()
        raise ClipboardError("%s failed (exit %d)%s"
                             % (what, proc.returncode, ": " + err if err else ""))
    return proc.stdout or b""


def html_to_rtf(html):
    rtf = _run(TEXTUTIL_ARGV, html.encode("utf-8"), "textutil HTML->RTF conversion")
    if not rtf.startswith(b"{\\rtf"):
        raise ClipboardError("textutil did not produce RTF output")
    return rtf


def write_rich(html, rtf, text):
    """Write already-converted HTML/RTF/plain text to the pasteboard in one go."""
    def b64(raw):
        return base64.b64encode(raw).decode("ascii")

    data = json.dumps({"html": b64(html.encode("utf-8")), "rtf": b64(rtf),
                       "text": b64(text.encode("utf-8"))}).encode("ascii")
    _run(OSASCRIPT_ARGV, data, "osascript clipboard write")


def copy_rich(payload, is_current=None):
    """Put HTML, RTF and plain text on the macOS general pasteboard at once.

    ``is_current`` (optional callable, also accepted as ``payload["is_current"]``)
    is checked after the slow RTF conversion and immediately before the
    clipboard write; if it returns False the write is skipped and False is
    returned. Returns True when the clipboard was written.
    """
    if sys.platform != "darwin":
        raise ClipboardError("Rich Text copy is only supported on macOS "
                             "(use Copy as HTML on this platform).")
    if is_current is None:
        is_current = payload.get("is_current")
    html, text = payload["html"], payload["text"]
    if is_current is not None and not is_current():
        return False
    rtf = html_to_rtf(html)  # validate conversion before touching the clipboard
    if is_current is not None and not is_current():
        return False  # superseded while converting; don't clobber a newer copy
    write_rich(html, rtf, text)
    return True
