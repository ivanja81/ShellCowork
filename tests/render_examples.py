"""Local synthetic report fixtures, not a bundled Cowork runtime dependency."""

import importlib.util
import json
import re
import sys
from functools import cache
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_plugin as build


class ReportParser(HTMLParser):
    """Collect anything that could load a resource or run code; escaped text is not a tag.

    The reports may contain exactly one inline logo, links that point inside the document,
    the rich-html-report template's three scripts, its three toolbar buttons and its one
    print handler. Each is collected separately so the tests can assert the exact set.
    """

    LOADERS = frozenset({
        "script", "iframe", "img", "link", "object", "embed", "form", "base",
        "image", "use", "foreignobject", "animate", "set", "audio", "video", "source", "input",
    })

    def __init__(self):
        super().__init__()
        self.resources = []
        self.sliders = 0
        self.links = []
        self.text = []
        self.logos = 0
        self.articles = 0
        self.scripts = []
        self.buttons = 0
        self.handlers = []
        self.policies = []
        self._in_script = False

    def handle_starttag(self, tag, attrs):
        if tag == "svg":
            self.logos += 1
        if tag == "article":
            self.articles += 1
        if tag == "script":
            if attrs:
                self.resources.append(("script", attrs))
            self._in_script = True
            self.scripts.append("")
        elif tag == "input" and dict(attrs).get("type") == "range":
            self.sliders += 1  # A cost slider loads nothing; a src on it is still reported below.
        elif tag in self.LOADERS:
            self.resources.append(tag)
        if tag == "button":
            self.buttons += 1
        if tag == "meta" and dict(attrs).get("http-equiv") == "Content-Security-Policy":
            self.policies.append(dict(attrs).get("content"))
        for key, value in attrs:
            if key == "onclick" and tag == "button" and value == "window.print()":
                self.handlers.append(value)
            elif key.lower().startswith("on") or key in {"src", "srcdoc", "style", "xlink:href", "action", "formaction"}:
                self.resources.append((key, value))
            if key == "href":
                if re.fullmatch(r"#[sc][1-9][0-9]?", value or ""):  # A section or a scenario card.
                    self.links.append(value)
                else:
                    self.resources.append((key, value))

    def handle_endtag(self, tag):
        if tag == "script":
            self._in_script = False

    def handle_data(self, data):
        if self._in_script:
            self.scripts[-1] += data
        else:
            self.text.append(data)


@cache
def shared(name):
    """Load a shared script from its authoritative source path."""
    script = build.SOURCE / "shared" / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, script)
    module = importlib.util.module_from_spec(spec)
    sys.dont_write_bytecode = True
    spec.loader.exec_module(module)
    return module


def calculator():
    return shared("credit_forecast")


def report_kit():
    return shared("report_kit")


def fixtures():
    return json.loads((ROOT / "tests" / "fixtures" / "documents.json").read_text(encoding="utf-8"))


def document(fixture):
    """The object the report script accepts; the filename is a test-only field."""
    return {key: fixture[key] for key in ("kind", "fields", "scenarios")}


def documented_input():
    """The synthetic calculator input documented in the sizing reference."""
    text = (build.SOURCE / "shared" / "sizing.md").read_text(encoding="utf-8")
    return json.loads(re.search(r"```json\n(.*?)\n```", text, re.DOTALL)[1])


def expected_examples():
    kit = report_kit()
    examples = {fixture["filename"]: kit.render_document(document(fixture)) for fixture in fixtures()}
    forecast = calculator()
    examples["Shell-credit-brief-synthetic.html"] = forecast.render_brief(
        forecast.estimate(documented_input())
    )
    return examples


if __name__ == "__main__":
    examples = ROOT / "examples"
    examples.mkdir(exist_ok=True)
    for name, text in expected_examples().items():
        path = examples / name
        path.write_text(text, encoding="utf-8", newline="\n")
        if path.read_text(encoding="utf-8") != text:
            raise OSError(f"Synthetic fixture readback failed: {path}")
        print(f"Generated and read back {path}")
