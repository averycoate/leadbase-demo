"""Static file storage that adds a version to every URL."""

import os
import re

from django.contrib.staticfiles import finders
from django.contrib.staticfiles.storage import StaticFilesStorage


class VersionedStaticStorage(StaticFilesStorage):
    def url(self, name):
        url = super().url(name)
        path = finders.find(name) or (self.path(name) if self.exists(name) else None)
        if path and os.path.exists(path):
            url += f"?v={int(os.path.getmtime(path))}"
        return url

    def post_process(self, paths, dry_run=False, **options):
        """collectstatic: the copies the live site serves leave out code comments (the files here keep them)."""
        if dry_run:
            return
        for name in paths:
            if name.startswith("app/") and name.endswith((".css", ".js")):
                path = self.path(name)
                with open(path, encoding="utf-8") as handle:
                    text = handle.read()
                cleaned = strip_comments(text, name.endswith(".js"))
                if cleaned != text:
                    with open(path, "w", encoding="utf-8") as handle:
                        handle.write(cleaned)
                    yield name, name, True


def _outside_strings(line, position):
    """True when `position` in `line` isn't inside a '...' or "..." string."""
    quote = None
    i = 0
    while i < position:
        char = line[i]
        if char == "\\":
            i += 2
            continue
        if quote:
            if char == quote:
                quote = None
        elif char in "'\"`":
            quote = char
        i += 1
    return quote is None


def strip_comments(text, is_js):
    """Comments out of CSS, and whole-line / end-of-line comments out of JavaScript (careful with strings and URLs)."""

    if not is_js:
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        return re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", text)
    out, in_block = [], False
    for line in text.split("\n"):
        stripped = line.strip()
        if in_block:
            if "*/" in stripped:
                in_block = False
                rest = line.split("*/", 1)[1]
                if rest.strip():
                    out.append(rest)
            continue
        if stripped.startswith("/*"):
            if "*/" not in stripped:
                in_block = True
                continue
            if stripped.endswith("*/"):
                continue
        if stripped.startswith("//"):
            continue
        match = re.search(r"[ \t]{2,}//\s", line)
        if match and _outside_strings(line, match.start()):
            line = line[: match.start()].rstrip()
        out.append(line)
    return re.sub(r"\n[ \t]*\n(?:[ \t]*\n)+", "\n\n", "\n".join(out))
