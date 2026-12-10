import base64
import copy
import hashlib
import html
import io
import json
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import warnings
import zlib
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_plugin as build
from render_examples import (
    ReportParser,
    calculator,
    document,
    documented_input,
    expected_examples,
    fixtures,
    report_kit,
)

# A minimal page for the slider script: the panels, their inputs and the total, nothing else.
SLIDER_HARNESS = r"""
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const el = () => ({textContent: '', style: {}, dataset: {}});
const panels = input.panels.map(p => {
  const parts = {'.sim-month': el(), '.sim-year': el(), '.fill': el()};
  const panel = {dataset: p.data, listeners: [], parts};
  panel.inputs = p.inputs.map(([name, value, exact]) => {
    const out = el();
    const item = {name, value, defaultValue: value, dataset: {}, parentNode: {querySelector: () => out}};
    if (exact !== null) item.dataset.x = exact;
    return item;
  });
  panel.querySelectorAll = () => panel.inputs;
  panel.querySelector = selector => parts[selector];
  panel.addEventListener = (_name, fn) => panel.listeners.push(fn);
  return panel;
});
const total = input.total === null ? null : {dataset: {cur: input.total}, textContent: ''};
const page = {
  querySelectorAll: () => panels,
  querySelector: () => total,
  documentElement: {classList: {add() {}}},
};
new Function('document', input.script)(page);
for (const [index, name, value] of input.moves) {
  const target = panels[index].inputs.find(item => item.name === name);
  target.value = String(value);
  panels[index].listeners.forEach(fn => fn({target}));
}
console.log(JSON.stringify({
  panels: panels.map(p => [p.parts['.sim-month'].textContent, p.parts['.sim-year'].textContent]),
  total: total && total.textContent,
}));
"""
_SIM_PANEL = re.compile(
    r'<div class="sim" data-b="([^"]*)"( data-sum="1")? data-rate="([^"]*)" data-cur="([^"]*)" data-max="([^"]*)">(.*?)</div>\n<div class="sim-out">',
    re.DOTALL,
)
_SIM_INPUT = re.compile(r'name="(\w+)" min="\d+" max="\d+" step="1" value="(\d+)"(?: data-x="([^"]*)")?')
_SIM_TOTAL = re.compile(r'<span class="sim-total" data-cur="([^"]*)">')


def slide(report, moves):
    """Run the report's own slider script in Node on the report's own panels; return what the page would show."""
    total = _SIM_TOTAL.search(report)
    panels = [
        {
            "data": {"b": bands, "rate": rate, "cur": currency, "max": top, **({"sum": "1"} if summed else {})},
            "inputs": [list(found) if found[2] else [found[0], found[1], None] for found in _SIM_INPUT.findall(body)],
        }
        for bands, summed, rate, currency, top, body in _SIM_PANEL.findall(report)
    ]
    done = subprocess.run(
        [shutil.which("node"), "-e", SLIDER_HARNESS], check=True, capture_output=True, text=True, encoding="utf-8",
        input=json.dumps({
            "script": report_kit().SIM_SCRIPT, "panels": panels, "moves": moves,
            "total": total[1] if total else None,
        }),
    )
    return json.loads(done.stdout)


class PackageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.products = build.outputs()
        cls.manifest, _, cls.skills = build.collect()

    def test_self_contained_plugin_and_standalone_shapes(self):
        for name, (data, files) in self.products.items():
            with ZipFile(io.BytesIO(data)) as archive:
                root = "SKILL.md" if name.startswith("skill-") else "manifest.json"
                self.assertIn(root, archive.namelist())
                self.assertTrue(all("\\" not in path for path in archive.namelist()))
                self.assertFalse(any(path.startswith("shared/") for path in archive.namelist()))
            build.verify_archive(data, files)

    def test_shared_copy_hashes_match_authoritative_source(self):
        for shared, targets in build.SHARED.items():
            expected = (build.SOURCE / "shared" / shared).read_bytes()
            for name in targets:
                self.assertEqual(self.skills[name][f"references/{shared}"], expected)

    def test_all_handoffs_name_packaged_skills(self):
        for files in self.skills.values():
            for data in files.values():
                for name in re.findall(r"`(shell-[a-z-]+)`", data.decode()):
                    self.assertIn(name, build.SKILLS)

    def test_new_identity_and_versions(self):
        self.assertNotIn(self.manifest["id"], build.SOURCE_IDS)
        for files in self.skills.values():
            self.assertIn(f'version: "{self.manifest["version"]}"', files["SKILL.md"].decode())
            self.assertIn(f"v{self.manifest['version']}", files["SKILL.md"].decode())

    def test_windows_and_unix_frontmatter_both_validate(self):
        for newline in ("\n", "\r\n"):
            files = dict(self.skills[build.SKILLS[0]])
            text = files["SKILL.md"].decode().replace("\r\n", "\n")
            files["SKILL.md"] = text.replace("\n", newline).encode()
            build.validate_skill(build.SKILLS[0], files, self.manifest["version"])

    def test_source_identities_are_rejected_negative_control(self):
        self.assertEqual(len(build.SOURCE_IDS), 2)
        for source_id in build.SOURCE_IDS:
            manifest = copy.deepcopy(self.manifest)
            manifest["id"] = source_id
            with self.assertRaisesRegex(ValueError, "must not be reused"):
                build.validate_manifest(manifest)

    def test_upload_limits_are_rejected_negative_control(self):
        files = dict(self.skills[build.SKILLS[0]])
        files["SKILL.md"] += b"x" * 20000
        with self.assertRaisesRegex(ValueError, "body exceeds"):
            build.validate_skill(build.SKILLS[0], files, self.manifest["version"])

    def test_stale_seller_and_pricing_content_rejected_negative_controls(self):
        for stale in ("Microsoft specialist", "Extreme-High", "Opus 5.5", "share externally"):
            with self.subTest(stale=stale):
                files = dict(self.skills[build.SKILLS[0]])
                files["SKILL.md"] += f"\n{stale}\n".encode()
                with self.assertRaisesRegex(ValueError, "stale source"):
                    build.validate_skill(build.SKILLS[0], files, self.manifest["version"])

    def test_description_limit_measures_only_the_description_block(self):
        # 1023 characters plus the trailing newline is exactly the 1024 limit.
        files = dict(self.skills[build.SKILLS[0]])
        for length, valid in ((1023, True), (1024, False)):
            with self.subTest(length=length):
                files["SKILL.md"] = (
                    f"---\nname: {build.SKILLS[0]}\ndescription: |\n  {'x' * length}\n"
                    f"metadata:\n  version: \"{self.manifest['version']}\"\n---\nBody.\n"
                ).encode()
                if valid:
                    build.validate_skill(build.SKILLS[0], files, self.manifest["version"])
                else:
                    with self.assertRaisesRegex(ValueError, "description exceeds"):
                        build.validate_skill(build.SKILLS[0], files, self.manifest["version"])

    def test_unresolved_references_are_rejected_negative_control(self):
        for reference in (b"references/missing.md", b"scripts/missing.py"):
            with self.subTest(reference=reference):
                files = dict(self.skills[build.SKILLS[0]])
                files["SKILL.md"] += b"\n`" + reference + b"`\n"
                with self.assertRaisesRegex(ValueError, "unresolved local reference"):
                    build.validate_skill(build.SKILLS[0], files, self.manifest["version"])

    def test_duplicate_and_changed_archive_entries_are_rejected(self):
        data, files = next(iter(self.products.values()))
        changed = dict(files)
        changed["manifest.json"] = b"{}"
        with self.assertRaisesRegex(ValueError, "Source mismatch"):
            build.verify_archive(data, changed)
        duplicate = io.BytesIO()
        # Duplicates are deliberately crafted, not produced by the builder.
        with ZipFile(duplicate, "w") as archive, warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            archive.writestr("SKILL.md", "one")
            archive.writestr("SKILL.md", "two")
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            build.verify_archive(duplicate.getvalue(), {"SKILL.md": b"two"})

    def test_zip_path_traversal_is_rejected(self):
        for path in ("../escape", "/absolute", "references\\broken.md"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "Unsafe ZIP path"):
                build.archive_bytes({path: b"bad"})

    def test_deterministic_rebuild_and_artifact_verification(self):
        again = build.outputs()
        self.assertEqual(
            {name: data for name, (data, _) in self.products.items()},
            {name: data for name, (data, _) in again.items()},
        )
        with tempfile.TemporaryDirectory(prefix="shell-plugin-tests-") as directory:
            output = Path(directory)
            build.write_outputs(output, self.products)
            before = {path.name: path.read_bytes() for path in output.iterdir()}
            build.write_outputs(output, self.products)
            build.verify_outputs(output, self.products)
            self.assertEqual(before, {path.name: path.read_bytes() for path in output.iterdir()})

    def test_version_cannot_overwrite_changed_artifact(self):
        with tempfile.TemporaryDirectory(prefix="shell-plugin-immutable-") as directory:
            output = Path(directory)
            name = next(iter(self.products))
            (output / name).write_bytes(b"existing")
            with self.assertRaisesRegex(ValueError, "Immutable version differs"):
                build.write_outputs(output, self.products)
            self.assertEqual([path.name for path in output.iterdir()], [name])
            self.assertEqual((output / name).read_bytes(), b"existing")

    COLOR_ICON_SHA256 = "f899a956a964b7b4d1ec469c8acd70f4decedcb13f70e471b86c501422dc9c90"
    OUTLINE_ICON_SHA256 = "eba498f63360d507428550c4356015b93216a2d6b858085a7dd14f07071b44d0"

    @staticmethod
    def pixels(data):
        """Decode one of the build's own PNGs: 8-bit RGBA, filter 0 on every row."""
        size = struct.unpack(">I", data[16:20])[0]
        idat, index = b"", 8
        while index < len(data):
            length = struct.unpack(">I", data[index:index + 4])[0]
            if data[index + 4:index + 8] == b"IDAT":
                idat += data[index + 8:index + 8 + length]
            index += 12 + length
        raw = zlib.decompress(idat)
        stride = size * 4 + 1
        rows = [raw[y * stride:(y + 1) * stride] for y in range(size)]
        assert all(row[0] == 0 for row in rows)
        return size, b"".join(row[1:] for row in rows)

    def test_icons_are_the_shell_pecten_at_manifest_sizes(self):
        color, outline = build.icons()
        plugin = self.products[f"Shell-Impact-MatchMaker-v{self.manifest['version']}.zip"][1]
        self.assertEqual((plugin["color.png"], plugin["outline.png"]), (color, outline))
        for data, size in ((color, 192), (outline, 32)):
            self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack(">II", data[16:24]), (size, size))
            self.assertEqual(data[25], 6)  # RGBA.
        # Pinned: a change to the artwork or the renderer shows up here.
        self.assertEqual(hashlib.sha256(color).hexdigest(), self.COLOR_ICON_SHA256)
        self.assertEqual(hashlib.sha256(outline).hexdigest(), self.OUTLINE_ICON_SHA256)
        _, rgba = self.pixels(color)
        colours = {rgba[i:i + 3] for i in range(0, len(rgba), 4)}
        self.assertTrue({bytes(build.YELLOW), bytes(build.RED), bytes(build.WHITE)} <= colours)
        self.assertEqual(set(rgba[3::4]), {255})  # A full-bleed opaque square.
        for corner in (0, 191 * 4, 191 * 192 * 4, len(rgba) - 4):
            self.assertEqual(rgba[corner:corner + 3], bytes(build.WHITE))
        _, rgba = self.pixels(outline)
        self.assertEqual({rgba[i:i + 3] for i in range(0, len(rgba), 4)}, {bytes(build.WHITE)})
        alpha = rgba[3::4]
        self.assertEqual((alpha[0], alpha[31], alpha[-32], alpha[-1]), (0, 0, 0, 0))
        self.assertGreater(sum(value == 255 for value in alpha), 100)  # Solid pecten, not a smear.

    def test_icons_are_drawn_from_the_pinned_report_artwork(self):
        body = report_kit().SHELL_LOGO_BODY
        for fill, (d, rule) in build.logo_paths().items():
            if fill in ("#fbce07", "#dd1d21"):
                self.assertIn(f'd="{d}"', body)
        self.assertEqual(build.logo_paths()["#dd1d21"][1], "evenodd")

    def test_bad_icons_and_path_data_are_rejected_negative_control(self):
        color, outline = bytearray([255] * 192 * 192 * 4), bytearray([255, 255, 255, 0] * 32 * 32)
        color[400:403] = bytes(build.YELLOW)
        color[800:803] = bytes(build.RED)
        for index in range(403, 1303, 4):  # A solid block away from the corners.
            outline[index] = 255
        build.validate_icons(bytes(color), bytes(outline))  # The control itself passes.
        tinted = bytearray(outline)
        tinted[500] = 200  # One pixel that is not white.
        cases = (
            (bytes(color), bytes(tinted), "white only"),
            (bytes(color), bytes(outline[:-4]) + b"\xff\xff\xff\xff", "transparent background"),
            (bytes(color[:-4]) + b"\x00\x00\x00\xff", bytes(outline), "full-bleed white"),
            (bytes([255] * len(color)), bytes(outline), "yellow or red"),
        )
        for bad_color, bad_outline, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                build.validate_icons(bad_color, bad_outline)
        with self.assertRaisesRegex(ValueError, "Unexpected path syntax"):
            build.flatten("M0 0A5 5 0 0 1 10 10z")  # Arcs are not part of the artwork.
        with self.assertRaisesRegex(ValueError, "Truncated path data"):
            build.flatten("M0 0C1 1 2 2z")

    def test_unknowns_and_mandatory_screening_contract(self):
        scoring = self.skills[build.SKILLS[1]]["references/scoring.md"].decode()
        weights = [int(value) for value in re.findall(r"^\|[^|\n]+\| (\d+) \|", scoring, re.MULTILINE)]
        self.assertEqual(len(weights), 11)
        self.assertEqual(sum(weights), 110)
        self.assertIn("UNKNOWN signal use **[0,1]**", scoring)
        self.assertIn("never zero or a guessed", scoring)
        handbook = self.skills[build.SKILLS[2]]["SKILL.md"].decode()
        self.assertIn("**never Screen**", handbook)
        self.assertIn("Risk 5 never", handbook)
        self.assertIn("If fewer qualify", handbook)
        safety = self.skills[build.SKILLS[0]]["references/safety.md"].decode()
        self.assertIn("quoted", safety)
        self.assertIn("not current-session authorisation", safety)
        self.assertIn("not a DLP or authorisation enforcement boundary", safety)


class DocumentTests(unittest.TestCase):
    LOGO_SHA256 = "2901fc9a4a19967d0d2f3065c6edb3782ddcb49a94337f5e2089a6f01496beb9"

    def test_reports_render_all_scenarios_without_network_and_with_one_logo(self):
        examples = expected_examples()
        kit = report_kit()
        self.assertEqual(len(examples), 3)
        for name, text in examples.items():
            with self.subTest(document=name):
                parser = ReportParser()
                parser.feed(text)
                self.assertFalse(parser.resources)
                self.assertEqual(parser.logos, 1)
                self.assertEqual(text.count(kit.SHELL_LOGO_SVG), 1)
                self.assertEqual(text.count("<svg"), 1)
                self.assertEqual(text.count("<path"), 4)
                sections = re.findall(r'<section id="(s[0-9]+)"', text)
                cards = re.findall(r'<article id="(c[0-9]+)"', text)
                self.assertTrue(parser.links or "credit" in name)
                self.assertTrue(set(parser.links) <= {f"#{card}" for card in cards})  # Rows link to scenario cards.
                self.assertIn('<nav class="toc" aria-label="Sections"><ul id="tocList"></ul></nav>', text)
                # The template engine, plus the cost sliders where a scenario has a monthly forecast.
                sliders = [kit.SIM_SCRIPT] if '<div class="sim"' in text else []
                self.assertEqual(parser.scripts, [*kit.TEMPLATE_SCRIPTS, *sliders])
                self.assertEqual(bool(sliders), "handbook" in name)
                self.assertEqual(parser.sliders, 4 if sliders else 0)  # Four per forecast scenario.
                self.assertEqual((parser.buttons, parser.handlers), (2, ["window.print()"]))  # Expand all and Print / PDF.
                self.assertEqual(parser.policies, [kit.CONTENT_SECURITY_POLICY])
                self.assertIn('data-audience="internal" data-redact="off"', text)
                self.assertGreaterEqual(len(sections), 3)
                self.assertNotRegex(text, r"\{\{[A-Z_]+\}\}|REPLACE_")
                self.assertNotRegex(text, r"(?i)@import|@font-face|url\(|https?://")
                self.assertIn("@media print", text)
                self.assertIn('<html lang="en" data-brand="none" data-audience="internal" data-redact="off">', text)
                self.assertNotIn("ms-mark", text)
                self.assertNotRegex(text, r"<[a-z][^>]*\sdata-sensitive=")  # No element is concealed.
                self.assertIn("Internal planning draft - not Shell policy approval", text)
                self.assertIn(
                    '<div class="classification">Classification: Not specified - confirm before distribution</div>', text
                )
                self.assertIn("<strong>How this was produced.</strong>", text)
                self.assertIn(f"version {kit.PLUGIN_VERSION}", text)
                expected_articles = 2 if "handbook" in name else 0 if "credit" in name else 1
                self.assertEqual(parser.articles, expected_articles)

    def test_the_template_engine_is_pinned_and_cannot_run_anything_else(self):
        kit = report_kit()
        self.assertEqual(len(kit.TEMPLATE_SCRIPTS), 3)
        for number, script in enumerate(kit.TEMPLATE_SCRIPTS, 1):
            with self.subTest(block=number):
                self.assertIn(f"Block {number} of 3", script)
                self.assertLess(len(script), 1700)  # Preview panes skip larger inline scripts.
                self.assertNotRegex(script, r"https?://|fetch\(|XMLHttpRequest|eval\(|innerHTML|document\.write")
        policy = kit.CONTENT_SECURITY_POLICY
        self.assertTrue(policy.startswith("default-src 'none'; style-src 'unsafe-inline'; img-src 'none';"))
        expected = [
            "'sha256-" + base64.b64encode(hashlib.sha256(text.encode()).digest()).decode() + "'"
            for text in (*kit.TEMPLATE_SCRIPTS, kit.SIM_SCRIPT, "window.print()")
        ]
        self.assertEqual(policy.split("script-src 'unsafe-hashes' ")[1].split(" "), expected)
        self.assertNotIn("unsafe-inline' 'unsafe-hashes", policy)
        self.assertEqual(policy.count("'unsafe-inline'"), 1)  # Styles only; never for scripts.
        self.assertIn('<button class="btn" onclick="window.print()">Print / PDF</button>', kit.TEMPLATE_TOOLBAR)
        # No report marks anything internal-only, so a redact button would never do anything.
        self.assertNotIn('id="redact"', kit.TEMPLATE_TOOLBAR)

    def test_reports_stay_crisp_detail_sits_behind_closed_folds(self):
        """The page shows the answer; working and evidence open on request. Budgets in visible words."""
        budgets = {
            # The cost forecast shows its cards, chart and the template's decision, risk and action tables.
            "Shell-credit-brief-synthetic.html": 660,
            # Assessment and handbook add fact cards, the readiness table, risks and next actions.
            "Shell-assessment-synthetic.html": 340,
            # A scenario card shows the decision in one line and the cost; the rest is folded.
            "Shell-handbook-synthetic.html": 650,
        }
        for name, text in expected_examples().items():
            with self.subTest(example=name):
                body = text[text.index("<main"):text.index("</main>")]
                # Fold titles are seen; only fold bodies are not.
                body = re.sub(r"(?s)<details\b[^>]*>\s*<summary>(.*?)</summary>.*?</details>", r" \1 ", body)
                words = len(html.unescape(re.sub(r"<[^>]+>", " ", body)).split())
                self.assertLessEqual(words, budgets[name], f"{name} shows {words} words")
                self.assertNotIn("<details open", text)  # Folds start closed.
        documents = expected_examples()
        for name, text in documents.items():
            with self.subTest(printed=name):  # Paper has no Expand all: every fold prints open.
                print_css = text[text.index("@media print{"):text.index("@page{")]
                self.assertIn("details.more::details-content{content-visibility:visible;display:block;height:auto}", print_css)
                self.assertIn("nav.toc,.toolbar,.print-hint{display:none}", print_css)
                self.assertIn('<p class="hint print-hint">Folded detail prints with the page.', text)
        for name in ("Shell-assessment-synthetic.html", "Shell-handbook-synthetic.html"):
            folds = documents[name].count('<details class="more"><summary>Why, scope, cost range, readiness, evidence and prompt')
            self.assertGreaterEqual(folds, 1, name)
            self.assertNotRegex(documents[name].split('<details class="more">')[0], r"<pre>")  # Prompt is folded.

    def test_reports_follow_the_rich_html_report_spine(self):
        def headings(text):
            return re.findall(r'<h2><span class="n">\d+</span> ([^<]+)</h2>', text)

        examples = expected_examples()
        self.assertEqual(headings(examples["Shell-credit-brief-synthetic.html"]), [
            "In short", "Where things stand", "Findings", "Decisions and commitments", "Risks and blockers",
            "Next actions",
        ])
        for name in ("Shell-handbook-synthetic.html", "Shell-assessment-synthetic.html"):
            # Cost first: no section is about readiness or governance.
            self.assertEqual(headings(examples[name]), [
                "In short", "Cost per scenario", "What could change the cost", "Scenarios", "Next actions",
            ])
        for text in examples.values():
            footer = text.split("<footer>")[1]
            self.assertTrue(footer.startswith("<p><strong>How this was produced.</strong>"))  # Method footer is last.
        self.assertIn("<strong>Sources and assumptions.</strong>", examples["Shell-assessment-synthetic.html"].split("<footer>")[1])

    def test_committed_examples_match_the_packaged_scripts(self):
        for name, text in expected_examples().items():
            with self.subTest(document=name):
                self.assertEqual((ROOT / "examples" / name).read_text(encoding="utf-8"), text)

    def test_logo_is_the_pinned_official_artwork_and_is_never_restyled(self):
        kit = report_kit()
        body = kit.SHELL_LOGO_BODY
        self.assertEqual(hashlib.sha256(body.encode()).hexdigest(), self.LOGO_SHA256)
        # Shell's own fills, in the published order: bounding box, keyline, yellow field, red pecten.
        self.assertEqual(re.findall(r'fill="([^"]+)"', body), ["none", "none", "#fbce07", "#dd1d21"])
        self.assertEqual(re.findall(r"<(/?[a-z]+)", body), ["path"] * 4)  # Four paths: nothing else inside.
        self.assertNotRegex(body, r"(?i)\son[a-z]+=|href|url\(|style=|<script")
        self.assertEqual(kit.SHELL_LOGO_SVG, (
            '<svg class="shell-logo" width="64" height="64" viewBox="0 0 128 128" '
            'role="img" aria-label="Shell" focusable="false">' + body + "</svg>"
        ))
        # Size is set by width only, so the artwork keeps its proportions; nothing recolours or distorts it.
        rules = re.findall(r"\.shell-logo\{([^}]*)\}", kit.REPORT_CSS)
        self.assertEqual(len(rules), 3)  # Masthead, narrow screen, print.
        self.assertIn("width:64px;height:auto", rules[0])
        for rule in rules:
            self.assertNotRegex(rule, r"height:[0-9]")  # Width only, so the proportions stay intact.
        self.assertNotRegex(kit.REPORT_CSS, r"(?i)\.shell-logo[^{]*\{[^}]*[;{](fill|transform|filter|opacity|color):")
        # A negative control: a changed path no longer matches the pin.
        altered = body.replace("M56.766", "M56.767", 1)
        self.assertNotEqual(hashlib.sha256(altered.encode()).hexdigest(), self.LOGO_SHA256)
        self.assertNotEqual(altered, body)

    def test_malicious_text_stays_text_in_every_block_kind(self):
        kit = report_kit()
        fixture = document(fixtures()[0])
        payload = '<script>alert(1)</script><img src=x onerror=alert(1)>{{TITLE}} & "quote"'
        scenario = fixture["scenarios"][0]
        scenario["PROMPT"] = payload
        scenario["SCOPE"] = f"Outcome: {payload}\nInputs: {payload}"
        scenario["EVIDENCE"] = f"Signal | Match\n{payload} | <svg onload=alert(1)>\n- {payload}"
        scenario["GAPS"] = f"- {payload}\n- <a href=javascript:alert(1)>x</a>"
        scenario["STATUS"] = "<script>alert(1)</script>"
        fixture["fields"]["TITLE"] = payload
        fixture["fields"]["CLASSIFICATION"] = payload
        text = kit.render_document(fixture)
        parser = ReportParser()
        parser.feed(text)
        self.assertFalse(parser.resources)
        self.assertEqual(parser.logos, 1)
        self.assertEqual(text.count("<svg"), 1)
        self.assertIn(payload, "".join(parser.text))
        self.assertIn("&lt;script&gt;", text)
        self.assertEqual(parser.scripts, list(kit.TEMPLATE_SCRIPTS))  # Payload text never becomes a script.
        self.assertEqual(text.count("<script>"), 3)
        self.assertNotIn("<img", text)
        self.assertNotIn("<a href=javascript", text)
        self.assertIn("{{TITLE}}", text)  # Input tokens are literal text; there is no template pass.

    def test_invalid_documents_are_rejected_not_rendered(self):
        kit = report_kit()
        cases = (
            (TypeError, "must be text", lambda doc: doc["scenarios"][0].__setitem__("PROMPT", 42)),
            (ValueError, "one to seven", lambda doc: doc.__setitem__("scenarios", [])),
            (ValueError, "one to seven", lambda doc: doc.__setitem__("scenarios", doc["scenarios"] * 8)),
            (ValueError, "kind must be", lambda doc: doc.__setitem__("kind", "memo")),
            (ValueError, "kind must be", lambda doc: doc.__setitem__("kind", ["assessment"])),
            (ValueError, "exactly the keys", lambda doc: doc.__setitem__("logo", "<svg></svg>")),
            (ValueError, "unknown fields \\['LOGO'\\]", lambda doc: doc["fields"].__setitem__("LOGO", "x")),
            (ValueError, "missing fields \\['GAPS'\\]", lambda doc: doc["scenarios"][0].pop("GAPS")),
            (ValueError, "non-empty text", lambda doc: doc["fields"].__setitem__("TITLE", "  ")),
            (ValueError, "at most 8000", lambda doc: doc["fields"].__setitem__("SUMMARY", "x" * 8001)),
            (ValueError, "Keep it crisp.*SUMMARY is 601 characters; the report allows 600",
             lambda doc: doc["fields"].__setitem__("SUMMARY", "x" * 601)),
            (ValueError, "DECISION is 601 characters; the report allows 600",
             lambda doc: doc["scenarios"][0].__setitem__("DECISION", "x" * 601)),
            (ValueError, "control or bidirectional",
             lambda doc: doc["fields"].__setitem__("TITLE", "Brief" + chr(0x202E) + "ing")),
            (TypeError, "must be an object", lambda doc: doc.__setitem__("fields", [])),
        )
        for error, message, change in cases:
            with self.subTest(message=message):
                broken = document(fixtures()[0])
                change(broken)
                with self.assertRaisesRegex(error, message):
                    kit.render_document(broken)
        with self.assertRaisesRegex(TypeError, "JSON object"):
            kit.render_document([])

    def test_crisp_rules_report_every_problem_at_once(self):
        kit = report_kit()
        broken = document(fixtures()[0])
        broken["fields"]["SUMMARY"] = "x" * 700
        broken["scenarios"][0]["DECISION"] = "y" * 200
        broken["scenarios"][0]["COST"] = "Complexity:\nMedium"
        with self.assertRaises(ValueError) as caught:
            kit.render_document(broken)
        message = str(caught.exception)
        for part in (
            "fields.SUMMARY is 700 characters; the report allows 600",
            "scenarios[0].DECISION first line is 200 characters; the overview allows 120",
            "scenarios[0].COST first line is only a label",
        ):
            self.assertIn(part, message)
        exact = document(fixtures()[0])
        exact["fields"]["CLASSIFICATION"] = "Internal - " + "confirmed wording " * 10  # Never shortened.
        self.assertIn(kit.esc(exact["fields"]["CLASSIFICATION"].strip()), kit.render_document(exact))

    def test_overview_links_each_row_to_its_scenario_and_escapes_it(self):
        kit = report_kit()
        handbook = expected_examples()["Shell-handbook-synthetic.html"]
        for number, item in enumerate(fixtures()[1]["scenarios"], 1):
            target = re.search(rf'<td><a href="#(c\d+)">{re.escape(kit.esc(item["SCENARIO"]))}</a></td>', handbook)[1]
            self.assertEqual(target, f"c{number}")
            card = handbook.split(f'<article id="{target}">')[1][:400]
            self.assertIn(f"<h3>{number}. {kit.esc(item['SCENARIO'])}</h3>", card)
        assessment = expected_examples()["Shell-assessment-synthetic.html"]
        self.assertIn("<td>Medium - cost not estimated: credits, rate and volume missing.</td>", assessment)
        attack = document(fixtures()[0])
        payload = '<img src=x onerror=alert(1)>'
        attack["scenarios"][0]["SCENARIO"] = payload
        attack["scenarios"][0]["DECISION"] = payload + "\nReason"
        attack["scenarios"][0]["COST"] = payload
        text = kit.render_document(attack)
        overview = text.split('<th>Where it fits</th>')[1].split("</table>")[0]
        self.assertEqual(overview.count(kit.esc(payload)), 3)
        self.assertNotIn("<img", text)

    def test_readiness_is_read_from_the_text_and_never_assumed(self):
        kit = report_kit()
        states = kit._readiness(
            "Owner: CONFIRMED - HR lead\nData: UNKNOWN - class open; access/host/capability UNKNOWN\n"
            "Actions read and draft only\nControls: BLOCKED - check open"
        )
        self.assertEqual(states, {
            "Owner": "CONFIRMED", "Data": "UNKNOWN", "Access": "UNKNOWN", "Host": "UNKNOWN",
            "Capability": "UNKNOWN", "Controls": "BLOCKED",
        })
        self.assertEqual(kit._tone(states), "blocked")
        self.assertEqual(kit._tone({}), "none")  # Nothing stated is never shown as confirmed.
        self.assertEqual(kit._tone({"Owner": "CONFIRMED"}), "partial")  # Seven items are still missing.
        self.assertEqual(kit._tone(dict.fromkeys(kit.READINESS_ITEMS, "CONFIRMED")), "")
        ready = document(fixtures()[0])
        ready["scenarios"][0]["READINESS"] = "\n".join(f"{name}: CONFIRMED - synthetic" for name in kit.READINESS_ITEMS)
        fold = "<summary>Before anything runs: {} of 8 readiness checks confirmed</summary>"
        self.assertIn(fold.format(8), kit.render_document(ready))
        assessment = expected_examples()["Shell-assessment-synthetic.html"]
        # Readiness is recorded in one closed fold under Next actions, in plain words; it is not a section.
        self.assertIn('<details class="more">' + fold.format(0), assessment.split('<section id="s5"')[1])
        self.assertNotRegex(assessment, r"(?i)<h[23][^>]*>[^\n]*readiness")  # No heading is about readiness.
        for section in ("s2", "s3"):
            self.assertNotIn("readiness", assessment.split(f'<section id="{section}"')[1].split("</section>")[0].lower())
        self.assertIn("<th>Tenant</th><th>Licence and tools</th><th>Actions</th><th>Save location</th><th>Data rules</th>", assessment)
        self.assertIn('<span class="tag none">Not stated</span>', assessment)  # Actions carries no state word.
        self.assertNotIn('<span class="tag">Confirmed</span>', assessment)
        self.assertNotIn("Readiness confirmed", assessment)

    def test_surface_is_a_fixed_choice_and_drives_cards_chart_and_actions(self):
        kit = report_kit()
        broken = document(fixtures()[0])
        broken["scenarios"][0]["SURFACE"] = "Copilot Studio"
        with self.assertRaisesRegex(ValueError, "SURFACE must be one of Cowork, Chat/in-app, Studio, Escalate, Undecided"):
            kit.render_document(broken)
        handbook = expected_examples()["Shell-handbook-synthetic.html"]
        self.assertIn('<span class="label">Cowork candidates</span><strong class="big">2 of 2</strong>', handbook)
        for item in fixtures()[1]["scenarios"]:
            self.assertIn(f"<li><div><strong>{kit.esc(item['NEXT'])}</strong>", handbook)
        self.assertNotIn('<ol class="bars"', expected_examples()["Shell-assessment-synthetic.html"])  # One scenario: no chart.
        self.assertIn("nav.toc ul{list-style:none;display:flex;flex-wrap:wrap;", kit.REPORT_CSS)

    def test_tables_never_share_a_row_with_another_panel(self):
        kit = report_kit()
        doc = document(fixtures()[0])
        doc["scenarios"][0]["DECISION"] = "Cowork is the leading candidate.\nSurface | Fit\nCowork | high"
        text = kit.render_document(doc)
        first_pair = text.split("<h4>Decision</h4>")[0].rsplit('<div class="panel">', 1)[0]
        self.assertFalse(first_pair.rstrip().endswith('<div class="grid g2">'))
        self.assertEqual(text.count('<div class="grid g2">'), 1)  # Only the cost/success pair stays side by side.

    def test_plain_text_becomes_label_rows_tables_lists_and_paragraphs(self):
        kit = report_kit()
        blocks = kit.rich_text(
            "Outcome: Draft\nInputs: Notes\n\nSignal | Weight\nSteps | 15\nReuse | [0,1]\n"
            "- one\n- two\nPartial matches: yes\nA | B\nplain"
        )
        self.assertIn("<dl><dt>Outcome</dt><dd>Draft</dd><dt>Inputs</dt><dd>Notes</dd></dl>", blocks)
        self.assertIn('<thead><tr><th>Signal</th><th class="num">Weight</th></tr></thead>', blocks)
        self.assertIn('<tr><td>Steps</td><td class="num">15</td></tr>', blocks)
        self.assertIn("<ul><li>one</li><li>two</li></ul>", blocks)
        self.assertIn("<p><strong>Partial matches:</strong> yes</p>", blocks)
        self.assertIn("<p>A | B</p>", blocks)  # One line with a separator is a sentence, not a table.
        self.assertIn("<p>plain</p>", blocks)
        assessment = expected_examples()["Shell-assessment-synthetic.html"]
        # Cost per scenario and readiness (header and one row each) plus the twelve-row score table.
        self.assertEqual(assessment.count("<tr>"), 16)
        self.assertIn("<dt>Definition of done</dt><dd>Briefing, open questions and source trace.</dd>", assessment)
        # The prompt stays exactly as written so it can be selected and copied.
        prompt = fixtures()[0]["scenarios"][0]["PROMPT"]
        self.assertIn(f"<pre>{kit.esc(prompt)}</pre>", assessment)
        handbook = expected_examples()["Shell-handbook-synthetic.html"]
        for text in (handbook, assessment):  # Every document opens with the decision overview.
            self.assertIn(
                "<th>Scenario</th><th>Where it fits</th><th>Decision</th><th>Task and volume</th><th>Cost a month</th>", text
            )
        self.assertIn('<td><a href="#c1">Weekly synthetic project briefing</a></td>', assessment)
        self.assertIn("<td>Provisional - deciding evidence missing. Cowork is a functional candidate, not an approved surface.</td>", assessment)

    def test_packaged_scripts_render_the_reports_side_by_side(self):
        _, _, skills = build.collect()
        expected = expected_examples()
        source = (build.SOURCE / "shared" / "report_kit.py").read_bytes()
        accented = document(fixtures()[0])
        accented["fields"]["TITLE"] = "Briefing voor het café-team"

        def run(script, payload, *flags):
            return subprocess.run(
                [sys.executable, "-I", str(script), *flags], input=payload.encode("utf-8"),
                capture_output=True, check=False,
            )

        for name in build.SKILLS[1:]:
            with self.subTest(skill=name), tempfile.TemporaryDirectory(prefix="shell-report-") as directory:
                files = skills[name]
                self.assertEqual(files["scripts/report_kit.py"], source)
                for script in ("report_kit.py", "credit_forecast.py"):
                    (Path(directory) / script).write_bytes(files[f"scripts/{script}"])
                kit_script = Path(directory) / "report_kit.py"
                completed = run(kit_script, json.dumps(document(fixtures()[0])))
                self.assertEqual(completed.returncode, 0, completed.stderr)
                self.assertEqual(completed.stdout.decode("utf-8"), expected["Shell-assessment-synthetic.html"])
                self.assertEqual(completed.stderr, b"")
                brief = run(Path(directory) / "credit_forecast.py", json.dumps(documented_input()), "--html")
                self.assertEqual(brief.returncode, 0, brief.stderr)
                self.assertEqual(brief.stdout.decode("utf-8"), expected["Shell-credit-brief-synthetic.html"])
                # Text outside ASCII survives as UTF-8 in both directions, with or without a byte order mark.
                for payload in (json.dumps(accented, ensure_ascii=False), chr(0xFEFF) + json.dumps(accented)):
                    self.assertIn("<h1>Briefing voor het café-team</h1>", run(kit_script, payload).stdout.decode("utf-8"))
                for payload, flags, message in (
                    ("{}", (), "REPORT ERROR: The document needs exactly the keys"),
                    ("[1,", (), "REPORT ERROR:"),
                    ('{"kind": "assessment", "kind": "handbook"}', (), "duplicate object keys"),
                    ("{}", ("--pdf",), "usage"),
                ):
                    failed = run(kit_script, payload, *flags)
                    self.assertEqual(failed.returncode, 2)
                    self.assertEqual(failed.stdout, b"")
                    self.assertIn(message, failed.stderr.decode("utf-8"))
                    self.assertNotIn("Traceback", failed.stderr.decode("utf-8"))

    def test_forecast_puts_the_calculated_cost_in_the_report(self):
        """A scenario with FORECAST shows the calculator's money and chart; nobody types the figures."""
        handbook = expected_examples()["Shell-handbook-synthetic.html"]
        first = handbook.split('<article id="c1">')[1].split("</article>")[0]
        visible = first.split('<details class="more">')[0]
        # The card shows the decision in one line and the three cost cards; nothing else.
        self.assertIn("<p><strong>Previously chosen Cowork candidate, subject to all screens.", visible)
        for shown in (
            "Plan for, each month (list price)", "USD 36.00 to 84.00", "USD 432.00 to 1,008.00",
            "Planning estimate", "(planning assumption)",
        ):
            self.assertIn(shown, visible)
        self.assertNotIn('class="panel', visible)
        self.assertLessEqual(len(html.unescape(re.sub(r"<[^>]+>", " ", visible)).split()), 95)
        # What a month could reach is one click away, and on paper.
        folded = first.split('<details class="more">')[1]
        self.assertIn('<div class="panel cost"><h4>Cost before deployment</h4>', folded)
        for shown in (
            "What a month could cost", "If every run uses its retry", "USD 72.00 to 168.00",
            "If the task turns out heavy", "USD 84.00+", "What you want to achieve",
        ):
            self.assertIn(shown, folded)
        self.assertNotIn("Complexity and cost</h4>", first)  # The typed cost panel gives way to the calculation.
        # The page opens with the money: each month and the first year.
        in_short = handbook.split('<section id="s1"')[1].split("</section>")[0]
        self.assertIn(
            '<span class="label">Plan for, each month (list price)</span><strong class="big">USD 36.00 to 84.00</strong>'
            '<span class="small">3,600 to 8,400 credits; 1 Cowork scenario</span>', in_short,
        )
        self.assertIn('<span class="label">First year</span><strong class="big">USD 432.00 to 1,008.00</strong>', in_short)
        self.assertIn("are not included. 1 scenario has no forecast yet.</p>", in_short)
        self.assertNotIn('<ol class="bars"', in_short)  # One forecast: the cards say it, no chart.
        # Cost per scenario: size, volume and the same figure.
        table = handbook.split('<section id="s2"')[1].split("</section>")[0]
        self.assertIn("<td>Medium task, 12 runs a month (assumed)</td>", table)
        self.assertIn('<td><strong>USD 36.00 to 84.00</strong><br><span class="small">3,600 to 8,400 credits</span></td>', table)
        self.assertIn("<td>Not sized</td>", table)
        # What could change the cost: expected, every retry used, one size bigger.
        moves = handbook.split('<section id="s3"')[1].split("</section>")[0]
        self.assertIn(
            '<td class="nowrap">USD 36.00 to 84.00</td><td class="nowrap">USD 72.00 to 168.00</td>'
            '<td class="nowrap">USD 84.00+</td><td class="nowrap"><span class="tag partial">Assumed</span></td>', moves,
        )
        # The second scenario has no forecast: its typed text stays and no figure is invented for it.
        second = handbook.split('<article id="c2">')[1].split("</article>")[0]
        self.assertIn("Complexity and cost</h4>", second)
        self.assertNotIn('class="panel cost"', second)
        # The figures equal the calculator's own for the same input with the list price.
        forecast = fixtures()[1]["scenarios"][0]["FORECAST"]
        priced = {**forecast, "price": {"use": "published_list", "checked_on": "2026-11-08"}}
        cost = calculator().estimate(priced)["monthly"]["cost"]
        self.assertEqual(cost["following_month"], ["36", "84"])
        self.assertEqual(cost["first_year"], ["432", "1008"])

    def test_cost_sliders_start_from_the_calculated_figures(self):
        """The sliders carry the calculator's own inputs; the page recalculates from those, not from typed text."""
        kit = report_kit()
        self.assertLessEqual(len(kit.SIM_SCRIPT), 1700)  # Preview panes drop larger script blocks.
        for banned in ("fetch", "XMLHttpRequest", "innerHTML", "eval(", "window."):
            self.assertNotIn(banned, kit.SIM_SCRIPT)
        handbook = expected_examples()["Shell-handbook-synthetic.html"]
        section = handbook.split('<section id="s3"')[1].split("</section>")[0]
        self.assertIn(
            '<div class="sim" data-b="100,300;300,700;700," data-sum="1" data-rate="0.01" data-cur="USD" data-max="336">',
            section,
        )
        for slider in (
            '<label>People <output>3</output><input type="range" name="people" min="1" max="50" step="1" value="3" data-x="3"></label>',
            '<label>Runs each, a month <output>4</output><input type="range" name="runs" min="1" max="40" step="1" value="4" data-x="4"></label>',
            '<label>Task size <output>Medium</output><input type="range" name="size" min="0" max="2" step="1" value="1"></label>',
            '<label>Retries per run <output>0</output><input type="range" name="retries" min="0" max="3" step="1" value="0"></label>',
        ):
            self.assertIn(slider, section)
        self.assertIn(
            '<strong class="sim-month">USD 36.00 to 84.00</strong> a month &#183; '
            '<span class="sim-year">USD 432.00 to 1,008.00</span> for 12 months of runs', section,
        )
        self.assertNotIn("sim-total", section)  # One forecast: no total to add up.
        # Without the script, and on paper, the what-if table stands in for the sliders.
        self.assertIn('<div class="table-wrap overview sim-static">', section)
        self.assertIn(".sim-wrap{display:none}\nhtml.sim-on .sim-wrap{display:block}", kit.REPORT_CSS)
        self.assertIn(".sim-wrap{display:none !important}", kit.REPORT_CSS.split("@media print{")[1])
        # A scenario without a monthly forecast gets no sliders and no slider script.
        assessment = expected_examples()["Shell-assessment-synthetic.html"]
        self.assertNotIn('class="sim"', assessment)
        self.assertNotIn("Block 4", assessment)

    @staticmethod
    def _three(first=None, second=None, third=None, surfaces=("Cowork", "Cowork", "Chat/in-app")):
        """The handbook fixture with three forecast scenarios; each argument changes that scenario's FORECAST."""
        doc = document(fixtures()[1])
        base = doc["scenarios"][0]
        template = {key: value for key, value in doc["scenarios"][1].items() if key != "COST"}
        doc["scenarios"] = [
            {**(base if index == 0 else template), "SURFACE": surface, "FORECAST": {**copy.deepcopy(base["FORECAST"]), **(change or {})}}
            for index, (change, surface) in enumerate(zip((first, second, third), surfaces))
        ]
        return doc

    def test_headline_total_covers_cowork_candidates_only(self):
        """A scenario that fits elsewhere keeps its figure but is never in the budget."""
        kit = report_kit()
        report = kit.render_document(self._three())
        in_short = report.split('<section id="s1"')[1].split("</section>")[0]
        self.assertIn(
            '<strong class="big">USD 72.00 to 168.00</strong>'
            '<span class="small">7,200 to 16,800 credits; 2 Cowork scenarios added up, assuming they share no runs</span>', in_short,
        )
        self.assertIn('<strong class="big">2 of 3</strong>', in_short)
        self.assertIn("1 scenario that fits elsewhere is not in the total.", in_short)
        table = report.split('<section id="s2"')[1].split("</section>")[0]
        self.assertEqual(table.count('<br><span class="small">as a Cowork task; not in the total</span>'), 1)
        section = report.split('<section id="s3"')[1].split("</section>")[0]
        self.assertEqual(section.count('<div class="sim" '), 3)
        self.assertEqual(section.count(' data-sum="1" '), 2)
        self.assertIn(
            '<span class="label">Cowork scenarios together</span><p><span class="sim-total" data-cur="USD">'
            "USD 72.00 to 168.00 a month, USD 864.00 to 2,016.00 for 12 months of runs</span>", section,
        )
        # No Cowork candidate with a forecast: no budget, and no figure dressed up as one.
        none = kit.render_document(self._three(surfaces=("Studio", "Chat/in-app", "Escalate")))
        self.assertIn('<span class="label">Cowork budget</span><strong class="big">None</strong>', none)
        self.assertNotIn("added up", none)
        self.assertNotIn('class="sim-total"', none)
        # One Cowork candidate without sliders (no task size possible here: no volume) drops the slider total.
        partial = kit.render_document(self._three(second={"usage": {"users": 2, "runs_per_user_per_month": 5, "confirmed": True}}))
        self.assertIn('class="sim-total"', partial)

    def test_headline_names_the_real_basis_and_what_is_left_out(self):
        kit = report_kit()
        measured = {"basis": {
            "type": "measured", "unit": "credits_per_run", "source": "Synthetic /cost session totals", "as_of": "2026-11-08",
            "scope": "whole_run", "comparable": True, "covers_all_credits": True, "includes_planning": False,
            "samples": [310, 420, 560],
        }}

        def note(doc):
            return html.unescape(kit.render_document(doc).split('<section id="s1"')[1].split("</section>")[0].split('<p class="small">')[-1])

        published = note(self._three())
        self.assertIn(
            "Worked out before anything runs, from Microsoft's published planning figures (guide checked 2026-11-08). "
            "Not a quotation or a guarantee. List price is Microsoft's pay-as-you-go price, not a Shell rate. "
            "Licences, connectors and third-party services are not included.", published,
        )
        only_measured = note(self._three(measured, measured, measured))
        self.assertIn("from measured pilot runs. Not a quotation", only_measured)
        self.assertNotIn("published planning figures", only_measured)
        self.assertNotIn("guide checked", only_measured)
        self.assertIn("from Microsoft's published planning figures and measured pilot runs (guide checked", note(self._three(measured)))
        # A confirmed rate is not called a list price.
        rate = {"price": {
            "rate": 0.009, "currency": "EUR", "source": "Synthetic contract rate", "as_of": "2026-11-08",
            "purchase_option": "Synthetic pre-purchase plan", "scope": "Copilot Credits only",
        }}
        self.assertNotIn("List price", note(self._three(rate, rate, rate)))
        # One-time set-up is in the first year, and the card says so; the sliders leave it out and say that.
        setup = {"planning": {
            "type": "measured", "source": "Synthetic set-up sessions", "as_of": "2026-11-08",
            "frequency": "once", "count": 1, "samples": [120, 260],
        }}
        report = kit.render_document(self._three(setup))
        self.assertIn(
            '<span class="label">First year</span><strong class="big">USD 865.20 to 2,018.60</strong>'
            '<span class="small">86,520 to 201,860 credits; 12 months of runs plus one-time set-up</span>', report,
        )
        self.assertIn("USD 72.00 to 168.00 a month, USD 864.00 to 2,016.00 for 12 months of runs</span>", report)
        self.assertIn("One-time set-up is not in the slider figures.", report)

    @unittest.skipUnless(shutil.which("node"), "Node.js is needed to run the report's slider script")
    def test_slider_script_agrees_with_the_calculator(self):
        """The page's arithmetic is checked against the calculator's own answer for the same inputs."""
        kit = report_kit()

        def forecast(change):
            return kit._forecast({**copy.deepcopy(fixtures()[1]["scenarios"][0]["FORECAST"]), **change}, "test")

        def usage(users, runs):
            return {"usage": {"users": users, "runs_per_user_per_month": runs, "confirmed": False}}

        per_run = {"planning": {
            "type": "measured", "source": "Synthetic planning sessions", "as_of": "2026-11-08",
            "frequency": "per_run", "samples": [1000, 2000],
        }}
        measured = {"basis": {
            "type": "measured", "unit": "credits_per_run", "source": "Synthetic /cost session totals", "as_of": "2026-11-08",
            "scope": "whole_run", "comparable": True, "covers_all_credits": True, "includes_planning": False,
            "samples": [311, 421, 563],
        }}
        heavy = {"task": {**fixtures()[1]["scenarios"][0]["FORECAST"]["task"], "history": "quarter_broad"}}
        credits_only = {"price": None}
        fractional = usage(7, 0.34)

        for name, changes in (
            ("published", ({}, {}, {})),
            ("fractional volume", (fractional, {**fractional, **measured}, fractional)),
            ("planning every run", (per_run, {**per_run, **measured}, {})),
            ("open heavy band", (heavy, {}, {})),
            ("credits only", (credits_only, {**credits_only, **fractional}, credits_only)),
        ):
            with self.subTest(case=name):
                report = kit.render_document(self._three(*changes))
                found = [forecast(change) for change in changes]
                people = _SIM_INPUT.findall(report)[0][1]
                shown = slide(report, [[0, "people", people]])
                # Unmoved, the page shows exactly what the calculator printed, to the cent.
                self.assertEqual(shown["panels"], [[item["month_text"], item["what_if"]["year"]] for item in found])
                both = calculator().combine(found[:2])
                self.assertEqual(shown["total"], f"{both['month_text']} a month, {both['runs_year_text']} for 12 months of runs")

        # Another task size keeps the planning that is added to every run: the calculator's heavier case.
        report = kit.render_document(self._three(per_run, {}, {}))
        found = forecast(per_run)
        self.assertEqual(found["what_if"]["heavier"], "USD 204.00+")
        self.assertEqual(slide(report, [[0, "size", 2]])["panels"][0][0], "USD 204.00+")
        self.assertEqual(slide(report, [[0, "size", 0]])["panels"][0][0], "USD 132.00 to 276.00")  # (100+1000) to (300+2000) x 12 runs.
        # Every retry used.
        self.assertEqual(slide(report, [[0, "retries", 1]])["panels"][0][0], found["what_if"]["retries"])
        # Other people and runs: the calculator's answer for that volume, and the total follows.
        moved = slide(kit.render_document(self._three()), [[0, "people", 11], [0, "runs", 7], [2, "people", 40]])
        other = forecast(usage(11, 7))
        self.assertEqual(moved["panels"][0], [other["month_text"], other["what_if"]["year"]])
        both = calculator().combine([other, forecast({})])
        # The third scenario fits elsewhere: moving it changes its own figure and never the total.
        self.assertEqual(moved["panels"][2][0], forecast(usage(40, 4))["month_text"])
        self.assertEqual(moved["total"], f"{both['month_text']} a month, {both['runs_year_text']} for 12 months of runs")

    def test_shipped_instructions_describe_the_report_as_it_is(self):
        """The agent verifies the saved file against the template reference, so the two must agree."""
        template = (build.SOURCE / "shared" / "document-template.md").read_text(encoding="utf-8")
        self.assertNotIn("no total", " ".join(template.split()))
        self.assertNotIn("across all forecast scenarios", " ".join(template.split()))
        self.assertNotIn("only scripts are the three rich-html-report template blocks the", template)
        for stated in ("cost-slider block", 'input type="range"', "assuming they share no runs", "never in the total"):
            self.assertIn(stated, " ".join(template.split()))
        safety = " ".join((build.SOURCE / "shared" / "safety.md").read_text(encoding="utf-8").split())
        self.assertIn("A background task receives its material as input and fetches nothing.", safety)
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        kit = report_kit()
        self.assertIn(f"**Version {kit.PLUGIN_VERSION} is a local validation draft", readme)
        self.assertIn(f"`Shell-Impact-MatchMaker-v{kit.PLUGIN_VERSION}.zip`", readme)

    def test_forecast_price_default_opt_out_and_rejections(self):
        kit = report_kit()

        def render(change):
            doc = document(fixtures()[1])
            change(doc["scenarios"][0])
            return kit.render_document(doc)

        credits_only = render(lambda item: item["FORECAST"].__setitem__("price", None))
        self.assertIn('<span class="label">Plan for, each month</span><strong class="big">3,600 to 8,400 credits</strong>', credits_only)
        self.assertNotIn("USD", credits_only.split("<main")[1].split("</main>")[0])
        self.assertIn("<strong>3,600 to 8,400 credits</strong>", credits_only)  # The chart falls back to credits.
        confirmed = render(lambda item: item["FORECAST"].__setitem__("price", {
            "rate": 0.009, "currency": "EUR", "source": "Synthetic contract rate", "as_of": "2026-11-08",
            "purchase_option": "Synthetic pre-purchase plan", "scope": "Copilot Credits only",
        }))
        self.assertIn('<span class="label">Plan for, each month</span><strong class="big">EUR 32.40 to 75.60</strong>', confirmed)
        self.assertNotIn("list price", confirmed.split('<section id="s1"')[1].split("</section>")[0])
        no_volume = render(lambda item: item["FORECAST"].pop("usage"))
        self.assertIn("Medium task - 300 to 700 credits per run; monthly volume missing", no_volume)
        self.assertIn('<span class="label">Cost forecast</span><strong class="big">Not yet</strong>', no_volume)
        self.assertIn("Nothing to compare yet.", no_volume)

        # Several forecasts are added up for the headline, and each gets a bar.
        def second(price):
            def change(item):
                doc_second = fixtures()[1]["scenarios"][1]
                item.clear()
                item.update({key: value for key, value in doc_second.items() if key != "COST"})
                item["FORECAST"] = {**fixtures()[1]["scenarios"][0]["FORECAST"], **price}
            return change

        def both(price):
            doc = document(fixtures()[1])
            second(price)(doc["scenarios"][1])
            return kit.render_document(doc)

        added = both({})
        self.assertIn(
            '<strong class="big">USD 72.00 to 168.00</strong>'
            '<span class="small">7,200 to 16,800 credits; 2 Cowork scenarios added up, assuming they share no runs</span>', added,
        )
        self.assertIn('<strong class="big">USD 864.00 to 2,016.00</strong>', added)
        self.assertEqual(added.count('<ol class="bars" aria-label="What each scenario could cost a month">'), 1)
        self.assertNotIn("no forecast yet", added)
        self.assertEqual(added.count('<div class="sim" '), 2)
        self.assertIn(
            '<span class="sim-total" data-cur="USD">USD 72.00 to 168.00 a month, USD 864.00 to 2,016.00 for 12 months of runs</span>', added,
        )
        mixed = both({"price": {
            "rate": 0.009, "currency": "EUR", "source": "Synthetic contract rate", "as_of": "2026-11-08",
            "purchase_option": "Synthetic pre-purchase plan", "scope": "Copilot Credits only",
        }})
        # Two currencies cannot be added: the headline falls back to credits.
        self.assertIn('<span class="label">Plan for, each month</span><strong class="big">7,200 to 16,800 credits</strong>', mixed)
        self.assertNotIn('class="sim-total"', mixed)  # Sliders per scenario stay; a mixed total would be wrong.
        blocked = render(lambda item: item["FORECAST"]["task"].pop("history"))
        self.assertIn("cost not predicted", blocked)
        with_note = render(lambda item: item.__setitem__("COST", "Pilot planned for the first quarter."))
        self.assertIn("Pilot planned for the first quarter.", with_note)
        self.assertIn("USD 36.00 to 84.00", with_note)
        cases = (
            (TypeError, r"scenarios\[0\]\.FORECAST must be an object", lambda item: item.__setitem__("FORECAST", "300 credits")),
            (ValueError, r"scenarios\[0\]\.FORECAST: ", lambda item: item["FORECAST"]["usage"].__setitem__("users", 0)),
            (ValueError, r"scenarios\[0\]\.FORECAST: ", lambda item: item["FORECAST"].__setitem__("price", {"rate": 0, "currency": "EUR"})),
            # COST may only be left out when the calculator states the cost.
            (ValueError, r"missing fields \['COST'\]", lambda item: item.pop("FORECAST")),
        )
        for error, message, change in cases:
            with self.subTest(message=message), self.assertRaisesRegex(error, message):
                render(change)
        # Text inside a forecast is escaped like any other value.
        hostile = render(lambda item: item.__setitem__("SCENARIO", "<script>alert(1)</script>"))
        self.assertNotIn("<script>alert(1)</script>", hostile)
        self.assertIn('<a href="#c1">&lt;script&gt;alert(1)&lt;/script&gt;</a>', hostile.split('<section id="s1"')[1])

    def test_packaged_report_script_runs_the_packaged_calculator(self):
        """In Cowork the two scripts sit side by side; the handbook must come out identical there."""
        _, _, skills = build.collect()
        expected = expected_examples()["Shell-handbook-synthetic.html"]
        for name in build.SKILLS[1:]:
            with self.subTest(skill=name), tempfile.TemporaryDirectory(prefix="shell-report-") as directory:
                for script in ("report_kit.py", "credit_forecast.py"):
                    (Path(directory) / script).write_bytes(skills[name][f"scripts/{script}"])
                payload = json.dumps(document(fixtures()[1])).encode("utf-8")
                done = subprocess.run(
                    [sys.executable, "-I", str(Path(directory) / "report_kit.py")], input=payload,
                    capture_output=True, check=False,
                )
                self.assertEqual(done.returncode, 0, done.stderr)
                self.assertEqual(done.stdout.decode("utf-8"), expected)
                (Path(directory) / "credit_forecast.py").unlink()  # Without the calculator: an error, no figures.
                failed = subprocess.run(
                    [sys.executable, "-I", str(Path(directory) / "report_kit.py")], input=payload,
                    capture_output=True, check=False,
                )
                self.assertEqual((failed.returncode, failed.stdout), (2, b""))
                self.assertIn("credit_forecast.py must sit next to report_kit.py", failed.stderr.decode("utf-8"))

    def test_actual_used_text_pairs_meet_aa(self):
        def luminance(hex_value):
            rgb = [int(hex_value[index:index + 2], 16) / 255 for index in (1, 3, 5)]
            linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in rgb]
            return sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

        def contrast(foreground, background):
            values = sorted((luminance(foreground), luminance(background)))
            return (values[1] + 0.05) / (values[0] + 0.05)

        css = report_kit().REPORT_CSS
        palette = ("#fbce07", "#dd1d21", "#333333", "#212121", "#696969", "#404040", "#335d7d", "#eef0f3", "#ffffff")
        for color in palette:
            self.assertIn(color, css)
        # The house palette plus the report template's own neutrals, status colours and one yellow tint.
        template = {"#f6f7f9", "#e2e5ea", "#c9ced7", "#fff8d9", "#0b6a3f", "#e6f4ec", "#8a5a00", "#fdf3e0",
                    "#a4262c", "#fbeaeb"}
        self.assertEqual(set(re.findall(r"#[0-9a-fA-F]{6}\b", css)), set(palette) | template)
        # The print block restates every colour token, so a themed browser cannot change the paper.
        colour_token = r"(--[a-z-]+):\s*#"
        tokens = set(re.findall(colour_token, css.split("@media print")[0]))
        self.assertEqual(len(tokens), 19)
        self.assertEqual(set(re.findall(colour_token, css.split("@media print")[1])), tokens)
        for foreground, background in (
            ("#333333", "#ffffff"), ("#333333", "#eef0f3"),
            ("#212121", "#ffffff"), ("#212121", "#eef0f3"), ("#212121", "#fbce07"),
            ("#696969", "#ffffff"), ("#696969", "#eef0f3"),
            ("#404040", "#ffffff"), ("#404040", "#eef0f3"), ("#404040", "#f6f7f9"),
            ("#335d7d", "#ffffff"), ("#335d7d", "#eef0f3"),
            ("#dd1d21", "#ffffff"), ("#dd1d21", "#f6f7f9"),  # The red headline, on the panel and on the page.
            ("#ffffff", "#212121"), ("#212121", "#fff8d9"), ("#696969", "#f6f7f9"), ("#696969", "#fff8d9"),
            ("#0b6a3f", "#e6f4ec"), ("#8a5a00", "#fdf3e0"), ("#a4262c", "#fbeaeb"), ("#212121", "#f6f7f9"),
        ):
            with self.subTest(pair=(foreground, background)):
                self.assertGreaterEqual(contrast(foreground, background), 4.5)
        self.assertLess(contrast("#ffffff", "#fbce07"), 4.5)  # Dark text on yellow, never white.

    def test_examples_keep_unknown_costs_and_two_qualified_cases_visible(self):
        examples = expected_examples()
        self.assertIn("Cost not estimated", examples["Shell-assessment-synthetic.html"])
        handbook = examples["Shell-handbook-synthetic.html"]
        self.assertIn("= 24, Tier A", handbook)
        self.assertIn("= 13.5, Tier B", handbook)
        self.assertIn("Risk 5", handbook)
        self.assertIn("No third case was invented", handbook)
        self.assertNotIn("$0", handbook)
        brief = examples["Shell-credit-brief-synthetic.html"]
        self.assertIn("Predicted", brief)
        self.assertIn("Medium task", brief)
        self.assertIn("300 to 700 credits", brief)
        self.assertIn("3,600 to 8,400 credits", brief)
        self.assertIn("USD 36.00 to 84.00", brief)
        self.assertIn("list price", brief)
        self.assertNotIn("$0", brief)

    def test_assessment_fixture_has_all_eleven_weighted_rows(self):
        evidence = fixtures()[0]["scenarios"][0]["EVIDENCE"]
        rows = re.findall(r"^([^|\n]+) \| (\d+) \| (.+)$", evidence, re.MULTILINE)
        self.assertEqual(len(rows), 11)
        self.assertEqual(sum(int(row[1]) for row in rows), 110)
        low = [0.0, 0.0, 0.0]
        high = [0.0, 0.0, 0.0]
        for _, weight, matches in rows:
            for index, value in enumerate(matches.split(" | ")):
                lower, upper = (0, 1) if value == "[0,1]" else (float(value), float(value))
                low[index] += int(weight) * lower
                high[index] += int(weight) * upper
        self.assertEqual([round(value * 100 / 110, 1) for value in low], [25.0, 27.7, 2.3])
        self.assertEqual([round(value * 100 / 110, 1) for value in high], [90.5, 93.2, 75.0])


if __name__ == "__main__":
    unittest.main()
