#!/usr/bin/env python3
"""Single-source-of-truth version bumper and CI consistency verifier for mcu-docs-mcp.

Synchronizes and verifies all version declarations across:
  1. pyproject.toml
  2. src/mcu_docs_mcp/__init__.py
  3. dsh-plugin/package.json
  4. dsh-plugin/src/index.js
  5. dsh-plugin/client.js
  6. vscode-extension/package.json
  7. vscode-extension/src/viewerPanel.ts

Usage:
  python scripts/bump_version.py 0.9.5            # Bump all files to 0.9.5
  python scripts/bump_version.py 0.9.5 --verify   # Verify all files equal 0.9.5
  python scripts/bump_version.py --check-tag v0.9.5
  python scripts/bump_version.py --verify         # Verify all files agree with pyproject.toml
"""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

REPO_ROOT = Path(__file__).resolve().parents[1]

SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?$")

# (relative_path, compiled_regex_with_group_1_prefix_group_2_version_group_3_suffix)
VERSION_TARGETS: list[tuple[str, re.Pattern[str]]] = [
    (
        "pyproject.toml",
        re.compile(r'^(version\s*=\s*")(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)(")', re.MULTILINE),
    ),
    (
        "src/mcu_docs_mcp/__init__.py",
        re.compile(r'^(__version__\s*=\s*")(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)(")', re.MULTILINE),
    ),
    (
        "dsh-plugin/package.json",
        re.compile(r'^(\s*"version"\s*:\s*")(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)(")', re.MULTILINE),
    ),
    (
        "dsh-plugin/src/index.js",
        re.compile(r"^(export const PLUGIN_VERSION\s*=\s*')(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)(')", re.MULTILINE),
    ),
    (
        "dsh-plugin/client.js",
        re.compile(r"^(\s*const PLUGIN_VERSION\s*=\s*')(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)(')", re.MULTILINE),
    ),
    (
        "vscode-extension/package.json",
        re.compile(r'^(\s*"version"\s*:\s*")(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)(")', re.MULTILINE),
    ),
    (
        "vscode-extension/src/viewerPanel.ts",
        re.compile(
            r'(hostInfo:\s*\{\s*name:\s*"mcu-docs-vscode",\s*version:\s*")(\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?)(")',
        ),
    ),
]


def read_versions(root: Path = REPO_ROOT) -> dict[str, str]:
    found: dict[str, str] = {}
    for rel, pattern in VERSION_TARGETS:
        p = root / rel
        if not p.is_file():
            raise FileNotFoundError(f"Version target file missing: {p}")
        text = p.read_text(encoding="utf-8")
        m = pattern.search(text)
        if not m:
            raise ValueError(f"Version pattern not found in {rel}")
        found[rel] = m.group(2)
    return found


def bump_versions(new_version: str, root: Path = REPO_ROOT) -> list[str]:
    changed: list[str] = []
    for rel, pattern in VERSION_TARGETS:
        p = root / rel
        raw_bytes = p.read_bytes()
        text = raw_bytes.decode("utf-8")
        m = pattern.search(text)
        if not m:
            raise ValueError(f"Version pattern not found in {rel}")
        if m.group(2) == new_version:
            continue
        updated = pattern.sub(rf"\g<1>{new_version}\g<3>", text, count=1)
        p.write_bytes(updated.encode("utf-8"))
        changed.append(f"{rel}: {m.group(2)} -> {new_version}")
    return changed


def verify_versions(expected: str | None = None, root: Path = REPO_ROOT) -> tuple[bool, dict[str, str], str]:
    found = read_versions(root)
    target = expected or found["pyproject.toml"]
    ok = all(v == target for v in found.values())
    return ok, found, target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Synchronize or verify mcu-docs-mcp version across all packages.")
    parser.add_argument("version", nargs="?", help="Target semantic version (e.g. 0.9.5 or v0.9.5)")
    parser.add_argument("--verify", action="store_true", help="Verify version consistency without modifying files")
    parser.add_argument("--check-tag", dest="check_tag", help="Verify all files match the given git tag (e.g. v0.9.5)")
    args = parser.parse_args(argv)

    target_raw = args.check_tag or args.version
    target_ver: str | None = None
    if target_raw:
        target_ver = target_raw.strip().lstrip("vV")
        if not SEMVER_RE.match(target_ver):
            sys.stderr.write(f"ERROR: Invalid semantic version: {target_raw!r}\n")
            return 2

    if args.verify or args.check_tag:
        ok, found, expected = verify_versions(target_ver)
        for rel, ver in found.items():
            mark = "OK" if ver == expected else "MISMATCH"
            print(f"[{mark}] {rel}: {ver} (expected {expected})")
        if not ok:
            sys.stderr.write(f"ERROR: Version mismatch detected (expected {expected}).\n")
            return 1
        print(f"All {len(found)} version declarations match {expected}.")
        return 0

    if not target_ver:
        parser.error("Provide a version to bump to, or pass --verify / --check-tag.")

    changed = bump_versions(target_ver)
    if changed:
        print(f"Bumped {len(changed)} file(s) to {target_ver}:")
        for line in changed:
            print(f"  - {line}")
    else:
        print(f"All files are already at {target_ver}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
