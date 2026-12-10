"""Build deterministic local-draft Cowork archives; never access a tenant."""

import argparse
import hashlib
import io
import json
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


def png(size, outline=False):
    """Original geometric steps, not a Shell or Microsoft corporate mark."""
    pixels = bytearray()
    for y in range(size):
        pixels.append(0)
        for x in range(size):
            step = any(
                left <= x / size < right and top <= y / size < 0.79
                for left, right, top in (
                    (0.18, 0.34, 0.59), (0.42, 0.58, 0.41), (0.66, 0.82, 0.23)
                )
            )
            pixels.extend(
                (255, 255, 255, 255) if outline and step
                else (255, 255, 255, 0) if outline
                else (251, 206, 7, 255) if step else (221, 29, 33, 255)
            )

    def chunk(kind, value):
        return struct.pack(">I", len(value)) + kind + value + struct.pack(
            ">I", zlib.crc32(kind + value) & 0xFFFFFFFF
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(pixels), 9))
        + chunk(b"IEND", b"")
    )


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
        "color.png": png(192),
        "outline.png": png(32, outline=True),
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
