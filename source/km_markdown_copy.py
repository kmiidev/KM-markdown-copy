"""Sublime Text 4 plugin: copy Markdown as HTML source or as Rich Text (macOS)."""
import sublime
import sublime_plugin

if __package__:
    from . import km_md_core, km_md_clipboard
else:  # imported as a top-level module (tests)
    import km_md_core
    import km_md_clipboard

PREFIX = "KM-markdown-copy: "

# Latest-request-wins: every copy request bumps the generation (on the main
# thread). Clipboard writes and UI completions only happen if their request is
# still the newest, so queued/stale work can never overwrite a later copy.
_generation = [0]


def _next_generation():
    _generation[0] += 1
    return _generation[0]


def _is_current(gen):
    return _generation[0] == gen


def _collect(view):
    regions = sorted((r for r in view.sel() if not r.empty()), key=lambda r: r.begin())
    if regions:
        return "\n\n".join(view.substr(r) for r in regions)
    return view.substr(sublime.Region(0, view.size()))


class KmMarkdownCopyCommand(sublime_plugin.TextCommand):
    def run(self, edit, format="html"):
        if format not in ("html", "rich"):
            sublime.error_message(PREFIX + "unknown format %r" % (format,))
            return
        source = _collect(self.view)  # read on the main thread; buffer never modified
        if not source.strip():
            sublime.status_message(PREFIX + "nothing to copy (selection/document is empty)")
            return
        gen = _next_generation()
        sublime.status_message(PREFIX + "converting…")
        sublime.set_timeout_async(lambda: _work(source, format, gen), 0)


def _main(gen, fn):
    def guarded():
        if _is_current(gen):
            fn()
    sublime.set_timeout(guarded, 0)


def _work(source, fmt, gen):
    if not _is_current(gen):
        return  # superseded before we started
    try:
        if fmt == "html":
            html = km_md_core.render_html(source)

            def done():
                sublime.set_clipboard(html)
                sublime.status_message(PREFIX + "copied HTML source")
            _main(gen, done)
        else:
            payload = km_md_core.build_rich_payload(source)
            if not _is_current(gen):
                return
            # Subprocess work stays on this async thread; copy_rich re-checks
            # is_current after RTF conversion, right before the pasteboard write.
            payload["is_current"] = lambda: _is_current(gen)
            if km_md_clipboard.copy_rich(payload) is False:
                return
            _main(gen, lambda: sublime.status_message(PREFIX + "copied Rich Text"))
    except km_md_clipboard.ClipboardError as exc:
        msg = PREFIX + str(exc)
        _main(gen, lambda: sublime.error_message(msg))
    except Exception as exc:  # report, never fail silently
        msg = PREFIX + "conversion failed: %s: %s" % (type(exc).__name__, exc)
        _main(gen, lambda: sublime.error_message(msg))
