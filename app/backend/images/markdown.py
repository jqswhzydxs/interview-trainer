"""CommonMark image tokens and HTML img; code samples do not create resources."""

import html
import json
import re
from html.parser import HTMLParser
from urllib.parse import unquote

from markdown_it import MarkdownIt


def reference_key(value):
    return unquote(html.unescape(value)).replace("\\", "/")


class Images(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sources = []

    def handle_starttag(self, tag, attrs):
        if tag.lower() == "img":
            self.sources.append(dict(attrs).get("src", ""))


def parse_images(content, definitions=""):
    parser = MarkdownIt("commonmark", {"html": True}).enable("table")
    # Keep unsupported schemes as references, but never fetch them.
    parser.validateLink = lambda _: True
    env = {}
    tokens = parser.parse(content + "\n\n" + definitions, env)
    refs = []

    def visit(items):
        for token in items:
            if token.type == "image":
                refs.append(token.attrGet("src") or "")
            elif token.type in ("html_inline", "html_block"):
                images = Images()
                images.feed(token.content)
                refs.extend(images.sources)
            if token.children:
                visit(token.children)

    visit(tokens)
    defs = []
    for label, value in env.get("references", {}).items():
        # JSON quoted titles are valid Markdown, newlines in labels are normalized.
        label = re.sub(r"\s+", " ", label).replace("]", "\\]")
        title = (
            " " + json.dumps(value["title"], ensure_ascii=False)
            if value.get("title")
            else ""
        )
        defs.append(f"[{label}]: <{value['href']}>{title}")
    return list(dict.fromkeys(refs)), "\n".join(defs)
