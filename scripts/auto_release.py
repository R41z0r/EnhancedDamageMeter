#!/usr/bin/env python3
"""Prepare standalone updates from published stable Retail source releases."""
import argparse
from datetime import date
import io
import json
from pathlib import Path
import re
import subprocess
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


# Keep the source snapshot restricted to inputs consumed by scripts/build.sh.
INPUTS = (
    "EnhanceQoLDamageMeter/DamageMeter.lua", "EnhanceQoL/EnhanceQoL.toc",
    "EnhanceQoL/Locales", "EnhanceQoL/General/DurationText.lua",
    "EnhanceQoL/Icons/ClosedLock.tga", "EnhanceQoL/Icons/OpenLock.tga",
    *(f"EnhanceQoL/Core/{name}.lua" for name in
      ("EditMode", "EditModeNavigation", "EditModeNavigationDefaults", "EditModeNavigationProfiles")),
    *(f"EnhanceQoL/libs/{name}" for name in
      ("LibStub", "CallbackHandler-1.0", "AceLocale-3.0", "LibDeflate", "AceSerializer-3.0",
       "LibSharedMedia-3.0", "EnhanceQoLEditMode")),
    "scripts/prepare_packager_gates.sh", "scripts/packager_gates.py",
)
TOC = "EnhancedDamageMeter.toc"


def normalized(name, data):
    if name == "LICENSE" or name.endswith((".lua", ".toc", ".xml", ".txt")):
        data = data.replace(b"\r\n", b"\n")
    if name == TOC:
        data = re.sub(rb"^## Version: .+$", b"## Version: @project-version@", data, flags=re.M)
    return data


def published_package(archive, version):
    prefix = "EnhancedDamageMeter/"
    with zipfile.ZipFile(archive) as package:
        files = {p.filename[len(prefix):]: package.read(p) for p in package.infolist()
                 if p.filename.startswith(prefix) and not p.is_dir()}
    if f"## Version: {version}".encode() not in files[TOC].splitlines() or "DamageMeter.lua" not in files:
        raise ValueError("Previous standalone ZIP does not match the pinned release")
    return {name: normalized(name, data) for name, data in files.items()}


def locale_usage(files):
    # Include literal values passed indirectly through rule/option tables.
    # Unknown computed lookups require a full comparison.
    code = "\n".join(data.decode() for name, data in files.items()
                     if name.endswith(".lua") and not name.startswith("Locales/")
                     and (not name.startswith("libs/") or name.startswith("libs/EnhanceQoLEditMode/")))
    dynamic = {"label", "inverseLabel", "hideLabel", "info.locale", "labelKey",
               '"xpBarText" .. side', 'side .. " text"'}
    for expr in re.findall(r"\b(?:L|locale)\s*\[([^\]]+)\]", code):
        if not re.fullmatch(r"\"[^\"]*\"|'[^']*'", expr) and expr not in dynamic:
            return None
    # Also cover the computed navigation labels. Checking substrings can
    # produce an extra comparison, but cannot miss a literal embedded in Lua.
    return code + "\n" + "\n".join(
        [f"xpBarTextExtra{i}" for i in range(1, 5)] + [f"{side} text" for side in ("Left", "Center", "Right")]
    )


def relevant_delta(delta, keys):
    # Skip only complete, unused, single-line translations. Multiline records,
    # metadata, binary changes, and uncertain syntax all require comparison.
    if not delta:
        return False
    if keys is None:
        return True
    for line in delta.splitlines():
        if line.startswith(("diff --git ", "index ", "--- ", "+++ ", "@@ ")):
            continue
        entry = re.fullmatch(r'''[+-]L\["([^"\\]+)"\] = (?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')''', line)
        if not entry or entry[1] in keys:
            return True
    return False


def needs_build(source, previous, commit, published):
    # Comparing both pins with today's templates would hide standalone-only fixes.
    icons = {str(p.relative_to(ROOT)) for p in (ROOT / "Icons").rglob("*") if p.is_file() and p.name != ".DS_Store"}
    if icons != {p for p in published if p.startswith("Icons/")} - {"Icons/OpenLock.tga", "Icons/ClosedLock.tga"}:
        return True
    for name in ["Core.lua", "Functions.lua", "Settings.lua", TOC, *icons]:
        current = normalized(name, (ROOT / name).read_bytes())
        old = published.get(name, b"")
        if name == TOC:
            current, old = (re.sub(rb"^## Interface: .+$", b"", data, flags=re.M) for data in (current, old))
        if current != old:
            return True
    diff = ["git", "-C", str(source), "diff", "--no-renames", previous, commit]
    paths = subprocess.check_output([*diff, "--name-only", "--", *INPUTS], text=True).splitlines()
    if not paths:
        return False
    if any(not path.startswith("EnhanceQoL/Locales/") for path in paths):
        return True
    delta = subprocess.check_output([*diff, "-U0", "--", *paths], text=True)
    return relevant_delta(delta, locale_usage(published))


def latest_retail(pages):
    eligible = [r for page in pages for r in page
                if not r['draft'] and not r['prerelease']
                and re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', r['tag_name'])
                and any(a['name'] == f"EnhanceQoL-{r['tag_name']}.zip" for a in r['assets'])]
    return max(eligible, key=lambda r: r['published_at']) if eligible else None


def snapshot(source, commit, target, version):
    target.mkdir()
    archive = subprocess.check_output(['git', '-C', str(source), 'archive', commit, '--', *INPUTS, 'scripts/check_lua_upvalues.py'])
    with tarfile.open(fileobj=io.BytesIO(archive)) as files:
        files.extractall(target, members=[p for p in files.getmembers() if p.isfile() or p.isdir()], filter='data')
    # The gate script uses the index to enumerate maintained files.
    subprocess.run(['git', 'init', '-q', str(target)], check=True)
    subprocess.run(['git', '-C', str(target), 'add', '-f', '.'], check=True, stdout=subprocess.DEVNULL)
    subprocess.run(['bash', str(target / 'scripts/prepare_packager_gates.sh'), version], check=True)


def payload(source, commit, version):
    output = ROOT / 'build/EnhancedDamageMeter'
    with tempfile.TemporaryDirectory(prefix='edm-source-') as temp:
        target = Path(temp) / 'source'
        snapshot(source, commit, target, version)
        subprocess.run(['bash', str(ROOT / 'scripts/build.sh'), str(output), str(target)], check=True)
    return {str(p.relative_to(output)): normalized(p.name, p.read_bytes()) for p in output.rglob('*') if p.is_file()}


def differences(before, after):
    return sorted(p for p in before.keys() | after.keys() if before.get(p) != after.get(p))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--previous-zip', type=Path, required=True)
    parser.add_argument('--releases', type=Path, required=True)
    parser.add_argument('--github-output', type=Path, required=True)
    args = parser.parse_args()
    config = json.loads((ROOT / 'source.json').read_text())
    release = latest_retail(json.loads(args.releases.read_text()))
    if not release:
        print('No published stable Retail release found.')
        return
    version = release['tag_name']
    # Standalone hotfixes may add a fourth component to a stable source version.
    if not re.fullmatch(r'[0-9]+(?:\.[0-9]+){2,3}', config['version']):
        raise ValueError('Automatic updates require a stable baseline')
    if tuple(map(int, version.split('.'))) <= tuple(map(int, config['version'].split('.'))):
        print('No newer published source.')
        return
    commit = subprocess.check_output(['git', '-C', str(args.source), 'rev-parse', '--verify',
                                      f'refs/tags/{version}^{{commit}}'], text=True).strip()
    ancestor = subprocess.run(['git', '-C', str(args.source), 'merge-base', '--is-ancestor', config['ref'], commit])
    if ancestor.returncode == 1:
        print('Published source does not contain the baseline; refusing downgrade.')
        return
    ancestor.check_returncode()
    if commit == config['ref']:
        print('No newer published source.')
        return
    before = published_package(args.previous_zip, config['version'])
    changes = []
    if needs_build(args.source, config['ref'], commit, before):
        changes = differences(before, payload(args.source, commit, version))
    report = '# Source comparison\n\n' + ('\n'.join('- ' + p for p in changes) if changes else 'No relevant standalone changes.') + '\n'
    (ROOT / 'source-report.md').write_text(report)
    print(report)
    if not changes:
        return
    config.update(ref=commit, version=version)
    (ROOT / 'source.json').write_text(json.dumps(config, indent=2) + '\n')
    changelog = ROOT / 'CHANGELOG.md'
    section = (f'## [{version}] - {date.today().isoformat()}\n\n### Changed\n\n'
               f'- Updated the Damage Meter and shared helpers with changes from Enhance QoL {version}.\n\n')
    text = changelog.read_text()
    assert '## Unreleased\n\n' in text
    changelog.write_text(text.replace('## Unreleased\n\n', '## Unreleased\n\n' + section, 1))
    with args.github_output.open('a') as output:
        output.write(f'changed=true\nversion={version}\n')
    print(f'Prepared {version} from {commit}; validation must pass before publication.')


if __name__ == '__main__':
    main()
