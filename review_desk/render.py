"""Render a standalone file that also works from a file:// URL."""

import base64
import hashlib
import json
from pathlib import Path


ASSETS = Path(__file__).parent


def render(queue: dict) -> tuple[str, str]:
    template = (ASSETS / "template.html").read_text(encoding="utf-8")
    css = (ASSETS / "desk.css").read_text(encoding="utf-8")
    js = (ASSETS / "desk.js").read_text(encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode("ascii")
    policy = (
        f"default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; "
        "img-src data:; font-src data:; base-uri 'none'; form-action 'none'"
    )
    meta = f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
    data = json.dumps(queue, ensure_ascii=False, indent=2) + "\n"
    # A script element is raw text to the HTML parser, even with a JSON MIME
    # type. Escape every '<' so inbox text can never close the element.
    html = (
        template.replace("<!--CSP-->", meta)
        .replace("/*DESK_CSS*/", css)
        .replace("/*DESK_JS*/", js)
        .replace("__REVIEW_DATA__", data.replace("<", r"\u003c"))
    )
    return html, data
