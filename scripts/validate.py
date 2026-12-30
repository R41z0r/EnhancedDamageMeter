#!/usr/bin/env python3
"""Check the generated standalone package on every advertised interface."""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
# Preserve line numbers when ignoring Lua comments and string literals.
NON_CODE = re.compile(r"""(?:--)?\[(=*)\[.*?\]\1\]|--[^\n]*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'""", re.S)
HOST_TABLES = "functions|PixelUtil|ContextMenu"
HELPER = re.compile(rf"\baddon\s*\.\s*({HOST_TABLES})\s*[.:]\s*(\w+)")


def interfaces(toc):
    lines = re.findall(r"^## Interface:[ \t]*(.*)$", toc, re.M)
    if len(lines) != 1 or not re.fullmatch(r"[0-9]+(?:\s*,\s*[0-9]+)*", lines[0].strip()):
        raise ValueError("Expected one comma-separated Interface list")
    versions = [int(value) for value in lines[0].split(",")]
    if not any(v >= 100000 for v in versions) or not any(16000 <= v < 17000 for v in versions):
        raise ValueError("Missing Retail or Forever interface")
    return versions


def helper_references(source):
    """Check literal helper references, including local bindings in untested paths."""
    code = NON_CODE.sub(lambda m: " " + "\n" * m[0].count("\n"), source)
    # Resolve simple table aliases such as "local PixelUtil = addon.PixelUtil".
    for alias, scope in re.findall(rf"^\s*local (\w+) = addon\.({HOST_TABLES})[ \t]*$", code, re.M):
        code = re.sub(rf"(?<![\w.:]){alias}(?=\s*[.:])", f"addon.{scope}", code)

    # Ignore declarations and optional parent integrations with local guards.
    # A later unconditional reference to the same helper must still be checked.
    code = re.sub(rf"\bfunction addon\.({HOST_TABLES})\.\w+\(", "(", code)
    code = re.sub(r"\bif (addon\.functions\.\w+) then (?:return )?\1\(", "(", code)
    code = re.sub(r"\bnot (addon\.functions\.\w+) then return end\s+"
                  r"(?:self\.\w+ = true\s+)?local \w+ = \1\b",
                  lambda m: "\n" * m[0].count("\n"), code)
    code = re.sub(r"\blocal (\w+) = addon\.functions\.\w+(?=\s+if \1 then)", "", code)
    for match in HELPER.finditer(code):
        yield ".".join(match.groups()), code.count("\n", 0, match.start()) + 1


def validate(package, source):
    lua = shutil.which("lua5.1") or "lua"
    luac = shutil.which("luac5.1") or "luac"
    toc = (package / "EnhancedDamageMeter.toc").read_text()
    versions = interfaces(toc)
    files = sorted(package.rglob("*.lua"))
    if source:
        # The source audit compiles each file and checks the WoW upvalue limit.
        subprocess.run([sys.executable, source / "scripts/check_lua_upvalues.py", "--luac", luac, package], check=True)
    else:
        for path in files:
            subprocess.run([luac, "-p", path], check=True)

    owned = [p for p in files if p.relative_to(package).parts[0] != "libs"]
    references = {}
    for path in owned + [package / "libs/EnhanceQoLEditMode/EnhanceQoLEditMode.lua"]:
        if path.parent.name == "Locales":
            continue
        for helper, line in helper_references(path.read_text()):
            references.setdefault(helper, f"{helper}={path.relative_to(package)}:{line}")
    print(f"Checking {len(references)} host helpers on interfaces {versions}", flush=True)
    for version in versions:
        subprocess.run([lua, "scripts/test_standalone.lua", package, str(version), *references.values()],
                       check=True, cwd=ROOT)
    subprocess.run(["luacheck", "--no-color", "-q", *owned], cwd=ROOT, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("package", type=Path)
    parser.add_argument("--source", type=Path, help="Pinned source checkout for the WoW upvalue audit")
    args = parser.parse_args()
    try:
        validate(args.package.resolve(), args.source)
    except subprocess.CalledProcessError as error:
        sys.exit(error.returncode)
