"""Build deterministic local-draft Cowork archives; never access a tenant."""

import argparse
import ast
import functools
import hashlib
import io
import json
import math
import re
import struct
import sys
import uuid
import zlib
from pathlib import Path, PurePosixPath
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "shell-cowork-advisor"
SKILLS = (
    "shell-platform-fit-survey",
    "shell-platform-recommendation",
    "shell-cowork-usecase-handbook",
)
SHARED = {
    "safety.md": SKILLS,
    "flow.md": SKILLS,
    "energy-examples.md": (SKILLS[0], SKILLS[2]),
    "scoring.md": (SKILLS[1],),
    "sizing.md": (SKILLS[1], SKILLS[2]),
    "brand.md": (SKILLS[1], SKILLS[2]),
    "document-template.md": (SKILLS[1], SKILLS[2]),
}
SHARED_SCRIPTS = {
    "credit_forecast.py": (SKILLS[1], SKILLS[2]),
    "report_kit.py": (SKILLS[1], SKILLS[2]),
}
# Identities of the packages this one was adapted from; a new package never reuses them.
SOURCE_IDS = ("f68b6634-ef2d-45e0-a515-ea7c0a10e17b", "0a9eb042-23f8-44fb-bb5b-d012a43c96b7")
FORBIDDEN = (
    r"Microsoft specialist",
    r"\bCSAM\b",
    r"Extreme[- ]High",
    r"simulated reviewer",
    r"\b(?:Opus|Sonnet|Harvey|Miro)\b",
    r"\bGPT[ -]\d",
    r"share externally",
    r"skip Harvest and Screen",
    r"Microsoft Internal Only",
    r"MS_LOCKUP",
    r"(?-i:\bING\b)",
    r"\bbank",
    r"INGMe",
)
FIXED_TIME = (2026, 1, 1, 0, 0, 0)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_manifest(manifest):
    allowed = {
        "$schema", "manifestVersion", "version", "id", "developer", "name",
        "description", "icons", "accentColor", "agentSkills",
    }
    require(set(manifest) == allowed, "Unexpected or missing manifest fields")
    require(manifest["manifestVersion"] == "1.28", "Unexpected manifest version")
    require(re.fullmatch(r"[1-9]\d*\.\d+\.\d+", manifest["version"]), "Invalid release version")
    require(str(uuid.UUID(manifest["id"])) == manifest["id"], "Invalid manifest UUID")
    require(manifest["id"] not in SOURCE_IDS, "A source plugin identity must not be reused")
    for group, field, limit in (
        ("name", "short", 30), ("name", "full", 100),
        ("description", "short", 80), ("description", "full", 4000),
        ("developer", "name", 32),
    ):
        value = manifest[group][field]
        require(isinstance(value, str) and 0 < len(value) <= limit, f"Invalid {group}.{field}")
    for field in ("websiteUrl", "privacyUrl", "termsOfUseUrl"):
        require(manifest["developer"][field].startswith("https://"), f"Invalid developer.{field}")
    require(manifest["accentColor"] == "#DD1D21", "Shell accent differs")
    require(manifest["icons"] == {"color": "color.png", "outline": "outline.png"}, "Unexpected icons")
    require(
        manifest["agentSkills"] == [{"folder": f"./skills/{name}"} for name in SKILLS],
        "Manifest skills differ from the declared build contract",
    )
    require("draft" in manifest["description"]["full"].lower(), "Missing draft disclosure")


# The pecten paths ship in report_kit.py, pinned by the test suite. The icons are drawn from
# those same paths, so the package carries one copy of Shell's artwork, never a redrawn one.
_PATH_TOKEN = re.compile(r"[MmLlHhVvCcSsZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")
YELLOW, RED, WHITE = (251, 206, 7), (221, 29, 33), (255, 255, 255)


def logo_paths(source=SOURCE):
    """Read the pinned pecten paths from report_kit.py without executing it: fill -> (d, rule)."""
    tree = ast.parse((source / "shared" / "report_kit.py").read_text(encoding="utf-8"))
    body = next(
        ast.literal_eval(node.value) for node in tree.body
        if isinstance(node, ast.Assign) and [t.id for t in node.targets if isinstance(t, ast.Name)] == ["SHELL_LOGO_BODY"]
    )
    paths = {}
    for attributes in re.findall(r"<path ([^>]*)/>", body):
        values = dict(re.findall(r'([a-z-]+)="([^"]*)"', attributes))
        paths[values.get("fill")] = (values["d"], values.get("fill-rule", "nonzero"))
    require({"#fbce07", "#dd1d21"} <= set(paths), "Pecten paths missing from report_kit.py")
    return paths


def _cubic(p0, p1, p2, p3, steps=24):
    for k in range(1, steps + 1):
        t = k / steps
        u = 1 - t
        yield (
            u**3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t**3 * p3[0],
            u**3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t**3 * p3[1],
        )


def flatten(d):
    """Turn SVG path data (M L H V C S Z, absolute and relative) into closed polygons."""
    require(re.fullmatch(r"[\s,]*", _PATH_TOKEN.sub("", d)) is not None, "Unexpected path syntax")
    tokens = _PATH_TOKEN.findall(d)
    polygons, current = [], []
    pos, command = 0, None
    x = y = start_x = start_y = 0.0
    control = None

    def take(count):
        nonlocal pos
        chunk = tokens[pos:pos + count]
        require(len(chunk) == count and not any(t.isalpha() for t in chunk), "Truncated path data")
        pos += count
        return [float(t) for t in chunk]

    while pos < len(tokens):
        if tokens[pos].isalpha():
            command = tokens[pos]
            pos += 1
        require(command is not None, "Path data must start with a command")
        relative, kind = command.islower(), command.upper()
        if kind == "Z":
            require(pos == len(tokens) or tokens[pos].isalpha(), "Numbers after a closepath")
            if len(current) > 2:
                polygons.append(current)
            current, x, y, control = [], start_x, start_y, None
            continue
        if kind == "M":
            dx, dy = take(2)
            x, y = (x + dx, y + dy) if relative else (dx, dy)
            if len(current) > 2:
                polygons.append(current)
            current, start_x, start_y, control = [(x, y)], x, y, None
            command = "l" if relative else "L"  # Further pairs after a moveto are linetos.
            continue
        if not current:
            current = [(x, y)]
        if kind in "LHV":
            if kind == "L":
                dx, dy = take(2)
                x, y = (x + dx, y + dy) if relative else (dx, dy)
            elif kind == "H":
                (value,) = take(1)
                x = x + value if relative else value
            else:
                (value,) = take(1)
                y = y + value if relative else value
            current.append((x, y))
            control = None
            continue
        if kind == "C":
            x1, y1, x2, y2, ex, ey = take(6)
            if relative:
                x1, y1, x2, y2, ex, ey = x + x1, y + y1, x + x2, y + y2, x + ex, y + ey
        else:
            require(kind == "S", f"Unsupported path command: {command}")
            x2, y2, ex, ey = take(4)
            if relative:
                x2, y2, ex, ey = x + x2, y + y2, x + ex, y + ey
            x1, y1 = (2 * x - control[0], 2 * y - control[1]) if control else (x, y)
        current.extend(_cubic((x, y), (x1, y1), (x2, y2), (ex, ey)))
        x, y, control = ex, ey, (x2, y2)
    if len(current) > 2:
        polygons.append(current)
    require(polygons, "Path data draws nothing")
    return polygons


def coverage(polygons, size, scale, offset, rule, samples):
    """Share of each pixel inside the shape, by supersampled scanlines: deterministic, no library."""
    edges = []
    for polygon in polygons:
        points = [(px * scale + offset[0], py * scale + offset[1]) for px, py in polygon]
        for (x0, y0), (x1, y1) in zip(points, points[1:] + points[:1]):
            if y0 != y1:
                edges.append((x0, y0, x1, y1, 1 if y1 > y0 else -1))
    counts = [0] * (size * size)
    grid = size * samples
    for row in range(grid):
        sample_y = (row + 0.5) / samples
        crossings = sorted(
            (x0 + (sample_y - y0) * (x1 - x0) / (y1 - y0), winding)
            for x0, y0, x1, y1, winding in edges
            if y0 <= sample_y < y1 or y1 <= sample_y < y0
        )
        base, winding = (row // samples) * size, 0
        for index, (left, direction) in enumerate(crossings[:-1]):
            winding += direction
            if (winding == 0) if rule == "nonzero" else (index % 2):
                continue
            first = max(0, math.ceil(left * samples - 0.5))
            last = min(grid, math.ceil(crossings[index + 1][0] * samples - 0.5))
            for column in range(first, last):
                counts[base + column // samples] += 1
    return [count / (samples * samples) for count in counts]


def encode_png(size, rgba):
    def chunk(kind, value):
        return struct.pack(">I", len(value)) + kind + value + struct.pack(
            ">I", zlib.crc32(kind + value) & 0xFFFFFFFF
        )

    rows = b"".join(b"\x00" + bytes(rgba[y * size * 4:(y + 1) * size * 4]) for y in range(size))
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows, 9))
        + chunk(b"IEND", b"")
    )


@functools.lru_cache(maxsize=None)
def icons(source=SOURCE):
    """The two manifest icons, drawn from Shell's published pecten paths.

    color.png: 192 x 192, full-bleed white square (the background colour of Shell's own web
    app manifest), the pecten 112 px wide in the middle, inside the 120 px safe area.
    outline.png: 32 x 32, the pecten's red path filled white on transparent: the one-colour
    pecten, as an outline icon must be white on transparent.
    """
    paths = logo_paths(source)
    yellow_d, yellow_rule = paths["#fbce07"]
    red_d, red_rule = paths["#dd1d21"]
    yellow = coverage(flatten(yellow_d), 192, 0.875, (40, 40), yellow_rule, 4)
    red = coverage(flatten(red_d), 192, 0.875, (40, 40), red_rule, 4)
    color = bytearray()
    for over_yellow, over_red in zip(yellow, red):
        pixel = [w + (c - w) * over_yellow for w, c in zip(WHITE, YELLOW)]
        pixel = [p + (c - p) * over_red for p, c in zip(pixel, RED)]
        color.extend([int(v + 0.5) for v in pixel] + [255])
    outline = bytearray()
    for share in coverage(flatten(red_d), 32, 0.25, (0, 0), red_rule, 16):
        outline.extend((*WHITE, int(255 * share + 0.5)))
    validate_icons(bytes(color), bytes(outline))
    return encode_png(192, color), encode_png(32, outline)


def validate_icons(color, outline):
    """Manifest rules: a square 192 px colour icon and a 32 px white-on-transparent outline."""
    require(len(color) == 192 * 192 * 4 and len(outline) == 32 * 32 * 4, "Icon size differs")
    pixels = [tuple(color[i:i + 3]) for i in range(0, len(color), 4)]
    require(all(color[i] == 255 for i in range(3, len(color), 4)), "Colour icon must be opaque")
    require(pixels[0] == pixels[-1] == WHITE, "Colour icon must be a full-bleed white square")
    require(YELLOW in pixels and RED in pixels, "Colour icon lacks Shell yellow or red")
    require(
        all(outline[i:i + 3] == bytes(WHITE) for i in range(0, len(outline), 4)),
        "Outline icon must be white only",
    )
    require(outline[3] == outline[-1] == 0, "Outline icon needs a transparent background")
    require(sum(outline[i] > 0 for i in range(3, len(outline), 4)) > 200, "Outline icon is empty")


def validate_skill(name, files, version):
    require("SKILL.md" in files, f"{name}: SKILL.md missing")
    text = files["SKILL.md"].decode("utf-8").replace("\r\n", "\n")
    match = re.fullmatch(r"---\n(.*?)\n---\n(.*)", text, re.DOTALL)
    require(match is not None, f"{name}: invalid frontmatter")
    frontmatter, body = match.groups()
    require(re.search(rf"(?m)^name: {re.escape(name)}$", frontmatter), f"{name}: name mismatch")
    require(f'version: "{version}"' in frontmatter, f"{name}: version mismatch")
    # Only indented lines belong to the block; a DOTALL match would also
    # count the following `metadata:` lines against the description limit.
    description = re.search(
        r"(?m)^description: \|\n((?:  [^\n]*(?:\n|$))+)", frontmatter
    )
    require(description is not None, f"{name}: description missing")
    value = "\n".join(line[2:] for line in description[1].splitlines()) + "\n"
    require(len(value) <= 1024, f"{name}: description exceeds limit")
    require(len(body) <= 20000, f"{name}: body exceeds limit")
    require(len(files) - 1 <= 20, f"{name}: too many companions")
    require(sum(map(len, files.values())) <= 10 * 1024**2, f"{name}: skill too large")
    for path, data in files.items():
        require(len(data) <= 5 * 1024**2, f"{name}: companion too large: {path}")
        require(
            all(re.fullmatch(r"[A-Za-z0-9._! -]+", part) for part in PurePosixPath(path).parts),
            f"{name}: invalid companion path: {path}",
        )
        for part in PurePosixPath(path).parts:
            require(not part.startswith("."), f"{name}: hidden file")
            require(
                not re.fullmatch(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])", part.split(".")[0]),
                f"{name}: reserved filename",
            )
        if not path.endswith(".md"):
            continue
        content = data.decode("utf-8")
        for pattern in FORBIDDEN:
            require(
                not re.search(pattern, content, re.IGNORECASE),
                f"{name}: stale source content: {pattern}",
            )
        require(not re.search(r"(?<!\.)\.\.[\\/]", content), f"{name}: parent traversal")
        for reference in re.findall(
            r"`((?:references/[a-z0-9-]+\.md|scripts/[a-z0-9_]+\.py))`", content
        ):
            require(reference in files, f"{name}: unresolved local reference: {reference}")
    require("references/safety.md" in files, f"{name}: safeguards missing")
    require("references/flow.md" in files, f"{name}: flow missing")


def collect(source=SOURCE):
    manifest_bytes = (source / "manifest.json").read_bytes()
    manifest = json.loads(manifest_bytes)
    validate_manifest(manifest)
    require(
        {p.name for p in (source / "skills").iterdir()} == set(SKILLS),
        "Skill folders differ from manifest",
    )
    require(
        {p.name for p in (source / "shared").iterdir() if p.name != "__pycache__"}
        == set(SHARED) | set(SHARED_SCRIPTS),
        "Undeclared or missing shared source",
    )
    skills = {}
    for name in SKILLS:
        folder = source / "skills" / name
        require(not folder.is_symlink(), f"Symlink skill root: {name}")
        files = {}
        for path in sorted(folder.rglob("*")):
            require(not path.is_symlink(), f"Symlink in source: {path.name}")
            if path.is_file():
                relative = path.relative_to(folder).as_posix()
                require(path.suffix == ".md", f"Undeclared source format: {relative}")
                files[relative] = path.read_bytes()
        for shared, targets in SHARED.items():
            if name in targets:
                relative = f"references/{shared}"
                require(relative not in files, f"Forked shared reference: {name}/{relative}")
                files[relative] = (source / "shared" / shared).read_bytes()
        for shared, targets in SHARED_SCRIPTS.items():
            if name in targets:
                relative = f"scripts/{shared}"
                require(relative not in files, f"Forked shared script: {name}/{relative}")
                files[relative] = (source / "shared" / shared).read_bytes()
        validate_skill(name, files, manifest["version"])
        skills[name] = files
    return manifest, manifest_bytes, skills


def archive_bytes(files):
    output = io.BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            require(
                "\\" not in name
                and not PurePosixPath(name).is_absolute()
                and ".." not in PurePosixPath(name).parts,
                f"Unsafe ZIP path: {name}",
            )
            info = ZipInfo(name, FIXED_TIME)
            info.compress_type = ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, data, compresslevel=9)
    return output.getvalue()


def verify_archive(data, expected):
    require(len(data) <= 10 * 1024**2, "Compressed archive exceeds limit")
    with ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        require(len(names) <= 100, "Archive file count exceeds limit")
        require(len(names) == len(set(names)), "Duplicate ZIP entries")
        require(set(names) == set(expected), "Archive contents differ from source")
        require(sum(entry.file_size for entry in entries) <= 50 * 1024**2, "Expanded archive exceeds limit")
        require(archive.testzip() is None, "Archive checksum failure")
        for entry in entries:
            require(
                "\\" not in entry.filename
                and not PurePosixPath(entry.filename).is_absolute()
                and ".." not in PurePosixPath(entry.filename).parts,
                f"Unsafe entry: {entry.filename}",
            )
            require(archive.read(entry.filename) == expected[entry.filename], f"Source mismatch: {entry.filename}")


def outputs(source=SOURCE):
    manifest, raw_manifest, skills = collect(source)
    plugin = {
        "manifest.json": raw_manifest,
        "color.png": icons(source)[0],
        "outline.png": icons(source)[1],
    }
    for name, files in skills.items():
        plugin.update({f"skills/{name}/{path}": data for path, data in files.items()})
    version = manifest["version"]
    inventories = {f"Shell-Impact-MatchMaker-v{version}.zip": plugin}
    inventories.update({f"skill-{name}-v{version}.zip": files for name, files in skills.items()})
    result = {}
    for name, files in inventories.items():
        data = archive_bytes(files)
        verify_archive(data, files)
        result[name] = (data, files)
    return result


def write_outputs(outdir, products):
    # Preflight the entire version before changing any existing output.
    for name, (data, _) in products.items():
        path = outdir / name
        require(not path.exists() or path.read_bytes() == data, f"Immutable version differs: {name}; bump the version")
    outdir.mkdir(parents=True, exist_ok=True)
    for name, (data, _) in products.items():
        path = outdir / name
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(data)


def verify_outputs(outdir, products):
    for name, (expected_bytes, inventory) in products.items():
        path = outdir / name
        data = path.read_bytes()
        verify_archive(data, inventory)
        require(data == expected_bytes, f"Non-deterministic or stale artifact: {name}")
        print(f"OK {name} | {len(inventory)} files | SHA256 {hashlib.sha256(data).hexdigest()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Verify existing archives without writing")
    args = parser.parse_args()
    products = outputs()
    outdir = ROOT / "dist"
    if not args.verify:
        write_outputs(outdir, products)
    verify_outputs(outdir, products)
    print("Local validation draft only. Publisher/legal approval and tenant testing remain required.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, KeyError) as error:
        print(f"BUILD FAILED: {error}", file=sys.stderr)
        sys.exit(1)
