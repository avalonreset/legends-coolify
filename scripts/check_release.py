"""Offline release checks for links, private residue, EDR hygiene, and required artifacts."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import struct
import sys
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".git", ".venv", "dist", "build", "__pycache__", ".integration", ".github-audit", ".obsidian"}
REQUIRED = [
    "README.md",
    "LICENSE",
    "NOTICE",
    "THIRD_PARTY_NOTICES.md",
    "AGENTS.md",
    "SECURITY.md",
    "PRIVACY.md",
    "SUPPORT.md",
    "CONTRIBUTING.md",
    "CODE_OF_CONDUCT.md",
    "CHANGELOG.md",
    "CITATION.cff",
    ".legends-module",
    ".legends-router-pin",
    "routes.json",
    "wiki/index.md",
    "references/sources.md",
    "docs/AGENT-RECIPE.md",
    "docs/KNOWLEDGE-PACK.md",
    "docs/RELEASE.md",
    "docs/router-provenance.json",
    "templates/private-operation-receipt.md",
    "skills/cto-legends/SKILL.md",
    "knowledge/coolify/pack.json",
    "assets/manifest.json",
    "assets/banner.png",
    "assets/banner.webp",
    "assets/preview.png",
    "assets/social-preview.png",
]
TEXT_SUFFIXES = {".md", ".py", ".json", ".toml", ".yml", ".in", ".txt", ".cfg", ".ini", ".cff", ".svg"}
FORBIDDEN = [
    r"(?i)[a-z]:\\users\\",
    r"(?i)\be:[/\\]",
    r"(?i)\.tail[a-z0-9]+\.ts\.net",
    r"(?i)sk_live_[a-z0-9]{12,}",
    r"(?i)nsec1[qpzry9x8gf2tvdw0s3jn54khce6mua7l]{30,}",
    r"gh[pousr]_[A-Za-z0-9]{20,}",
    r"-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----",
    r"CREATE_NO_WINDOW",
    r"0x08000000",
    r"(?i)-WindowStyle\s+Hidden",
    r"(?i)-ExecutionPolicy\s+Bypass",
    r"(?i)ctypes\.windll",
    r"(?i)CryptUnprotectData",
    r"(?i)GetAsyncKeyState",
    r"(?i)IndexedDB",
]
FORBIDDEN_FILES = {".pem", ".key", ".p12", ".pfx", ".ps1", ".bat", ".cmd", ".vbs", ".ahk", ".ttf", ".otf"}
PNG_METADATA_CHUNKS = {"tEXt", "iTXt", "zTXt", "eXIf"}
WEBP_METADATA_CHUNKS = {b"EXIF", b"XMP "}


def image_metadata_issues(path: Path) -> list[str]:
    """Flag raster metadata chunks that can carry authoring residue."""
    try:
        raw = path.read_bytes()
    except OSError:
        return [f"Cannot read image: {path}"]
    issues: list[str] = []
    suffix = path.suffix.lower()
    if suffix == ".png":
        if raw[:8] != b"\x89PNG\r\n\x1a\n":
            return [f"Not a PNG file: {path}"]
        offset = 8
        while offset + 8 <= len(raw):
            length = struct.unpack(">I", raw[offset : offset + 4])[0]
            chunk = raw[offset + 4 : offset + 8]
            try:
                name = chunk.decode("latin1")
            except UnicodeError:
                break
            if name in PNG_METADATA_CHUNKS:
                issues.append(f"Image metadata chunk {name} in {path.name}; strip authoring residue.")
            if name == "IEND":
                break
            offset += 12 + length
    elif suffix == ".webp":
        if raw[:4] != b"RIFF" or raw[8:12] != b"WEBP":
            return [f"Not a WebP file: {path}"]
        offset = 12
        while offset + 8 <= len(raw):
            tag = raw[offset : offset + 4]
            length = struct.unpack("<I", raw[offset + 4 : offset + 8])[0]
            if tag in WEBP_METADATA_CHUNKS:
                issues.append(f"Image metadata chunk {tag!r} in {path.name}; strip authoring residue.")
                break
            offset += 8 + length + (length % 2)
    return issues


def check(root: Path = ROOT) -> list[str]:
    errors: list[str] = []
    for name in REQUIRED:
        if not (root / name).is_file():
            errors.append(f"Missing required file: {name}")
    pyproject = root / "pyproject.toml"
    init_py = root / "legends_coolify" / "__init__.py"
    if pyproject.is_file() and init_py.is_file():
        m_py = re.search(r'^version\s*=\s*"([^"]+)"', pyproject.read_text(encoding="utf-8-sig"), re.M)
        m_init = re.search(r'^__version__\s*=\s*"([^"]+)"', init_py.read_text(encoding="utf-8-sig"), re.M)
        m_cff = re.search(r'^version:\s*"([^"]+)"', (root / "CITATION.cff").read_text(encoding="utf-8-sig"), re.M) if (root / "CITATION.cff").is_file() else None
        m_chg = re.search(r"^##\s+(\d+\.\d+\.\d+)\b", (root / "CHANGELOG.md").read_text(encoding="utf-8-sig"), re.M) if (root / "CHANGELOG.md").is_file() else None
        pack_ver = None
        if (root / "knowledge" / "coolify" / "pack.json").is_file():
            try:
                pack_ver = json.loads((root / "knowledge" / "coolify" / "pack.json").read_text(encoding="utf-8-sig")).get("version")
            except ValueError:
                pass
        routes_ver = None
        if (root / "routes.json").is_file():
            try:
                routes_data = json.loads((root / "routes.json").read_text(encoding="utf-8-sig"))
                routes_ver = routes_data.get("version")
                if not routes_data.get("read_only") or routes_data.get("cost_tag") != "$0":
                    errors.append("routes.json must declare read_only=true and cost_tag='$0'.")
            except ValueError:
                errors.append("routes.json is not valid JSON.")
        vers = {
            m_py.group(1) if m_py else None,
            m_init.group(1) if m_init else None,
            m_cff.group(1) if m_cff else None,
            m_chg.group(1) if m_chg else None,
            pack_ver,
            routes_ver,
        }
        if None in vers or len(vers) != 1:
            errors.append(f"Version mismatch across metadata files: {vers}")
    manifest = root / "assets" / "manifest.json"
    if manifest.is_file():
        try:
            entries = json.loads(manifest.read_text(encoding="utf-8-sig"))["files"]
        except (ValueError, KeyError):
            errors.append("assets/manifest.json is not a manifest with files.")
            entries = []
        for entry in entries:
            target = root / "assets" / entry.get("name", "")
            try:
                raw = target.read_bytes()
            except OSError:
                errors.append(f"Manifest asset missing: {entry.get('name')}")
                continue
            if len(raw) != entry.get("bytes"):
                errors.append(f"Manifest byte mismatch: {entry.get('name')}")
            if hashlib.sha256(raw).hexdigest() != entry.get("sha256"):
                errors.append(f"Manifest hash mismatch: {entry.get('name')}")
    router = root / "skills" / "cto-legends" / "SKILL.md"
    prov = root / "docs" / "router-provenance.json"
    if router.is_file() and prov.is_file():
        try:
            expected = json.loads(prov.read_text(encoding="utf-8-sig"))["sha256"]
            if hashlib.sha256(router.read_bytes()).hexdigest() != expected:
                errors.append("Router differs from its recorded canonical source.")
        except (ValueError, KeyError):
            errors.append("docs/router-provenance.json is invalid.")
    pack_manifest = root / "knowledge" / "coolify" / "pack.json"
    vault_dir = root / "knowledge" / "coolify" / "vault"
    if pack_manifest.is_file() and vault_dir.is_dir():
        try:
            pack_data = json.loads(pack_manifest.read_text(encoding="utf-8-sig"))
            pack_files = pack_data["files"]
        except (ValueError, KeyError):
            errors.append("knowledge/coolify/pack.json is invalid.")
            pack_files = []
        for item in pack_files:
            rel_path = item.get("path", "")
            target = vault_dir / rel_path
            if not target.is_file():
                errors.append(f"Knowledge pack file missing: {rel_path}")
                continue
            if hashlib.sha256(target.read_bytes()).hexdigest() != item.get("sha256"):
                errors.append(f"Knowledge pack hash mismatch: {rel_path}")
    for path in root.rglob("*"):
        rel = path.relative_to(root)
        if not path.is_file() or any(p in SKIP or p.endswith(".egg-info") for p in rel.parts):
            continue
        if path.suffix.lower() in FORBIDDEN_FILES or path.name == ".env":
            errors.append(f"Private key or forbidden script material must not ship: {rel}")
            continue
        if path.suffix.lower() in {".png", ".webp"}:
            errors.extend(f"{rel}: {issue}" for issue in image_metadata_issues(path))
            continue
        if path.suffix not in TEXT_SUFFIXES and path.name not in {"LICENSE", "NOTICE"}:
            continue
        text = path.read_text(encoding="utf-8-sig")
        if path.name != "check_release.py":
            for pattern in FORBIDDEN:
                if re.search(pattern, text):
                    errors.append(f"Possible private or EDR-sensitive residue ({pattern}): {rel}")
        if path.suffix != ".md":
            continue
        if "\u2014" in text or "\u2013" in text:
            errors.append(f"Disallowed dash in copy: {rel}")
        if "\\`" in text:
            errors.append(f"Backslash-escaped backtick in Markdown copy: {rel}")
        for target in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
            if target.startswith(("https://", "http://", "mailto:", "#")):
                continue
            target = unquote(target.split("#", 1)[0].split("?", 1)[0])
            resolved = (path.parent / target).resolve()
            if not resolved.is_relative_to(root.resolve()) or not resolved.exists():
                errors.append(f"Broken or external local link: {rel}: {target}")
    return errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Offline release checks.")
    parser.add_argument("--root", type=Path, default=ROOT)
    options = parser.parse_args()
    failures = check(options.root)
    for failure in failures:
        print(failure)
    print(f"Release checks: {'FAIL' if failures else 'PASS'} ({len(failures)} issues)")
    sys.exit(bool(failures))
