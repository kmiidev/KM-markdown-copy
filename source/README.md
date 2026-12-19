# KM-markdown-copy (Sublime Text 4, macOS)

Copy Markdown from Sublime Text as **HTML source** or as **Rich Text**
(HTML + RTF + plain text on the macOS pasteboard), intended for pasting
formatted into apps such as Mail, Pages, Notes or TextEdit.

> **Status:** native macOS pasting is **unverified**. Development and tests
> ran on Linux with subprocesses mocked; no target app has been tested and
> paste results are not guaranteed.

- Uses the selection(s); with no non-empty selection, the whole document.
  Multiple selections are joined in document order with a blank line.
- Never modifies the buffer. No network access, no uploads, no runtime installs.
- Rendering: vendored [Mistune 3.1.3](THIRD_PARTY_NOTICES.md) — headings,
  emphasis, lists, task lists, fenced code, links, blockquotes, GFM tables,
  strikethrough. Raw HTML is escaped; `javascript:`/`vbscript:`/`data:`/`file:`
  links are neutralised.

## Install

Either:

1. **Preferences › Browse Packages…**, create a folder `KM-markdown-copy`,
   and copy this project's files into it; or
2. Zip the project contents (files at the zip root) as
   `KM-markdown-copy.sublime-package` and place it in the
   **Installed Packages** folder (Preferences › Browse Packages…, then go up one level).

The package runs on Sublime's Python 3.8 (`.python-version`).

## Use

Command Palette (⇧⌘P):

- **KM-markdown-copy: Copy as HTML** — puts the HTML *source code* (a clean
  semantic fragment, no styles; good for WordPress “Code”/HTML editors) on the
  clipboard as plain text. Works on every platform.
- **KM-markdown-copy: Copy as Rich Text** — macOS only. Puts styled HTML, RTF and
  plain text on the clipboard in one operation, so each app picks the best
  format it understands. On other platforms an error is shown; nothing is
  copied (no silent plain-text fallback).

Optional key bindings (not installed by default) — add to
*Preferences › Key Bindings*:

```json
{ "keys": ["ctrl+alt+super+h"], "command": "km_markdown_copy", "args": {"format": "html"} },
{ "keys": ["ctrl+alt+super+r"], "command": "km_markdown_copy", "args": {"format": "rich"} }
```

## How Rich Text works

1. Markdown → styled HTML document (inline styles only, no scripts/stylesheets).
2. `/usr/bin/textutil -noload` converts it to RTF (UTF-8 input declared explicitly).
3. `/usr/bin/osascript` (JavaScript for Automation, Foundation/AppKit) writes
   `public.html`, `public.rtf` and `public.utf8-plain-text` to the general
   pasteboard. Content is passed base64-encoded as JSON on stdin; the script
   and arguments are fixed, `shell=False`, with timeouts.

Notes:

- **Images are not embedded or loaded.** In Rich Text, an image becomes its alt
  text, so no remote requests happen. HTML source keeps the `<img>` tag.
- Paste fidelity depends on the target app (e.g. some apps prefer RTF and
  ignore table borders or code backgrounds).
- Errors (conversion failure, timeout, unsupported platform) are shown in a
  dialog; status messages appear in the status bar.

## Testing

`python3 -m unittest discover -s tests` (no Sublime needed; subprocesses are
mocked, the clipboard is never touched). For a real check on a Mac, open
`smoke-test.md`, run both commands and paste into TextEdit / Mail / a
WordPress HTML block. Real macOS pasting has not been verified; no target
apps have been tested.

If you trigger several copies quickly, the latest request wins: older pending
conversions are dropped and never overwrite a newer clipboard write. (A small
window remains where an in-flight `osascript` write that already passed its
final check can land after a later HTML copy.)

## License

MIT (see `LICENSE`). Mistune is BSD-3-Clause, see `THIRD_PARTY_NOTICES.md`.
