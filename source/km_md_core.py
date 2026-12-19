"""Markdown -> HTML / rich payload core for KM-markdown-copy (no Sublime dependency)."""
import re

if __package__:
    # Loaded as part of the Sublime package (relative import, no sys.path changes).
    from .km_md_vendor import mistune
else:
    # Imported standalone (e.g. tests with the project root importable).
    from km_md_vendor import mistune

from html import escape as _esc

_PLUGINS = ["strikethrough", "table", "task_lists"]

_FONT = "-apple-system, 'Helvetica Neue', Helvetica, Arial, sans-serif"
_MONO = "Menlo, Monaco, Consolas, 'Courier New', monospace"
_STYLES = {
    "h1": "font-size:2em;font-weight:bold;margin:0.67em 0 0.4em",
    "h2": "font-size:1.5em;font-weight:bold;margin:0.8em 0 0.4em",
    "h3": "font-size:1.25em;font-weight:bold;margin:0.8em 0 0.4em",
    "h4": "font-size:1.1em;font-weight:bold;margin:0.8em 0 0.4em",
    "h5": "font-size:1em;font-weight:bold;margin:0.8em 0 0.4em",
    "h6": "font-size:0.9em;font-weight:bold;color:#555;margin:0.8em 0 0.4em",
    "p": "margin:0 0 0.8em",
    "ul": "margin:0 0 0.8em;padding-left:1.6em",
    "ol": "margin:0 0 0.8em;padding-left:1.6em",
    "li": "margin:0.2em 0",
    "blockquote": "margin:0 0 0.8em;padding:0 1em;color:#555;border-left:4px solid #ccc",
    "table": "border-collapse:collapse;margin:0 0 0.8em",
    "th": "border:1px solid #bbb;padding:4px 8px;background:#f2f2f2;font-weight:bold;text-align:left",
    "td": "border:1px solid #bbb;padding:4px 8px",
    "a": "color:#0b57d0;text-decoration:underline",
    "hr": "border:0;border-top:1px solid #ccc;margin:1em 0",
}
_TAG_RE = re.compile(r"<(%s)\b([^>]*)>" % "|".join(sorted(_STYLES, key=len, reverse=True)))


def _plain_md():
    return mistune.create_markdown(escape=True, plugins=_PLUGINS)


def render_html(markdown_text):
    """Render Markdown to a clean semantic HTML fragment (no <html>/<body>, no styles)."""
    return _plain_md()(markdown_text)


class _RichRenderer(mistune.HTMLRenderer):
    """HTML renderer for the rich clipboard: no images, no form controls."""

    def image(self, text, url, title=None):
        return text  # alt text only; never reference (and load) the image

    def codespan(self, text):
        return ('<code style="font-family:%s;background:#f2f2f2;padding:0 3px">%s</code>'
                % (_MONO, _esc(text, quote=False)))

    def block_code(self, code, info=None):
        return ('<pre style="font-family:%s;background:#f6f6f6;border:1px solid #ddd;'
                'padding:8px;margin:0 0 0.8em;white-space:pre-wrap">%s</pre>\n'
                % (_MONO, _esc(code, quote=False)))

    def task_list_item(self, text, checked=False):
        box = "☑ " if checked else "☐ "
        if text.startswith("<p>"):
            text = "<p>" + box + text[3:]
        else:
            text = box + text
        return '<li style="list-style:none">' + text + "</li>\n"


def _add_style(match):
    tag, attrs = match.group(1), match.group(2)
    style = _STYLES[tag]
    if 'style="' in attrs:
        attrs = attrs.replace('style="', 'style="%s;' % style, 1)
        return "<%s%s>" % (tag, attrs)
    return '<%s style="%s"%s>' % (tag, style, attrs)


def _render_rich_fragment(markdown_text):
    md = mistune.create_markdown(renderer=_RichRenderer(escape=True), plugins=_PLUGINS)
    return _TAG_RE.sub(_add_style, md(markdown_text))


# ---- plain text ---------------------------------------------------------

def _inline(tokens):
    out = []
    for tok in tokens or ():
        t = tok["type"]
        if t in ("text", "codespan", "inline_html", "block_html"):
            out.append(tok.get("raw", ""))
        elif t == "linebreak":
            out.append("\n")
        elif t == "softbreak":
            out.append(" ")
        elif t == "link":
            label = _inline(tok.get("children"))
            url = tok.get("attrs", {}).get("url", "")
            safe = url and not url.lower().startswith(("javascript:", "vbscript:", "data:", "file:"))
            out.append("%s (%s)" % (label, url) if safe and url != label else label)
        else:
            out.append(_inline(tok.get("children")))
    return "".join(out)


def _indent(text, prefix, first=None):
    lines = text.split("\n")
    first = prefix if first is None else first
    return "\n".join([first + lines[0]] + [(prefix + l) if l else l for l in lines[1:]])


def _blocks(tokens):
    parts = []
    for tok in tokens or ():
        t = tok["type"]
        attrs = tok.get("attrs", {})
        if t == "blank_line":
            continue
        if t in ("paragraph", "heading", "block_text"):
            parts.append(_inline(tok.get("children")))
        elif t == "block_code":
            parts.append(tok.get("raw", "").rstrip("\n"))
        elif t == "block_html":
            parts.append(tok.get("raw", "").strip())
        elif t == "thematic_break":
            parts.append("-" * 20)
        elif t == "block_quote":
            parts.append(_indent(_blocks(tok.get("children")), "> "))
        elif t == "list":
            parts.append(_list(tok))
        elif t == "table":
            parts.append(_table(tok))
        else:
            parts.append(_inline(tok.get("children")) or tok.get("raw", ""))
    return "\n\n".join(p for p in parts if p)


def _list(tok):
    attrs = tok.get("attrs", {})
    ordered, n = attrs.get("ordered"), attrs.get("start") or 1
    tight = tok.get("tight", True)
    items = []
    for item in tok.get("children", ()):
        if item["type"] not in ("list_item", "task_list_item"):
            continue
        marker = ("%d. " % n) if ordered else "- "
        n += 1
        if item["type"] == "task_list_item":
            marker += "[x] " if item.get("attrs", {}).get("checked") else "[ ] "
        body = _blocks(item.get("children"))
        if tight:
            body = re.sub(r"\n\n+", "\n", body)
        items.append(_indent(body, " " * len(marker), marker))
    return ("\n" if tight else "\n\n").join(items)


def _table(tok):
    rows = []
    for part in tok.get("children", ()):
        if part["type"] == "table_head":
            rows.append([_inline(c.get("children")) for c in part.get("children", ())])
        else:
            for row in part.get("children", ()):
                rows.append([_inline(c.get("children")) for c in row.get("children", ())])
    return "\n".join("\t".join(r) for r in rows)


def render_text(markdown_text):
    """Readable plain text with Markdown markers removed."""
    md = mistune.create_markdown(renderer=None, plugins=_PLUGINS)
    return _blocks(md(markdown_text)).strip("\n") + "\n"


def build_rich_payload(markdown_text):
    """Return {"html": styled standalone HTML document, "text": plain text}."""
    body = _render_rich_fragment(markdown_text)
    html = ('<!DOCTYPE html>\n<html><head><meta charset="utf-8"></head>\n'
            '<body style="font-family:%s;font-size:14px;line-height:1.5;color:#222">\n'
            '%s</body></html>\n' % (_FONT, body))
    return {"html": html, "text": render_text(markdown_text)}
