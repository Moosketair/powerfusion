"""Validate and build the deterministic, GitHub-source-layout alpha ZIP."""
import argparse
import ast
from io import BytesIO
import json
from pathlib import Path
import re
import stat
from urllib.parse import urlparse
from zipfile import ZIP_STORED, ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "powerfusion"
COMPONENT = f"custom_components/{DOMAIN}"
FILES = (
    "__init__.py", "acquisition.py", "availability.py", "config_flow.py", "diagnostics.py",
    "energy_store.py", "estimator.py", "guarded.py", "longitudinal.py", "observation.py", "runtime.py",
    "sampling.py", "sensor.py", "sources.py", "telemetry.py",
    "manifest.json", "strings.json", "translations/en.json", "translations/fr.json", "brand/icon.png",
)
PUBLIC = ("hacs.json", "README.md", "CHANGELOG.md", "docs/INSTALLATION.md", "docs/CONTROLE_ENERGETIQUE.md",
          "docs/FENETRES_06.md", "docs/RECETTE_07.md", "docs/LAB_07.md", "docs/LAB_G_07.md")
VERSION = re.compile(r"0\.1\.0-alpha\.[1-9]\d*")


def file_bytes(root, relative):
    file = root
    for part in Path(relative).parts:
        file /= part
        if file.is_symlink():
            raise ValueError(f"{relative}: symlinks are not packaged")
    if not file.is_file():
        raise ValueError(f"{relative}: regular file required")
    return file.read_bytes()


def keys(tree, prefix=()):
    if isinstance(tree, dict):
        return {leaf for k, v in tree.items() for leaf in keys(v, (*prefix, k))}
    if not isinstance(tree, str) or not tree.strip():
        raise ValueError(f"invalid translation: {'.'.join(prefix)}")
    return {prefix}


def contents(root):
    data = {rel: file_bytes(root, rel) for rel in (*PUBLIC, *(f"{COMPONENT}/{f}" for f in FILES))}
    for name in ("LICENSE", "LICENSE.md", "LICENSE.txt"):
        if (root / name).exists() or (root / name).is_symlink():
            data[name] = file_bytes(root, name)
    manifest = json.loads(data[f"{COMPONENT}/manifest.json"])
    hacs = json.loads(data["hacs.json"])
    if (manifest["domain"] != DOMAIN or manifest["name"] != "PowerFusion"
            or not VERSION.fullmatch(manifest["version"]) or manifest["config_flow"] is not True
            or manifest["requirements"] != [] or manifest["iot_class"] != "local_push"):
        raise ValueError("unexpected integration metadata")
    if hacs != {"name": manifest["name"], "homeassistant": "2026.12.1", "hide_default_branch": True}:
        raise ValueError("unexpected Marketplace metadata (source archives only)")
    for key in ("documentation", "issue_tracker"):
        parsed = urlparse(manifest[key])
        if parsed.scheme != "https" or not parsed.hostname:
            raise ValueError(f"{key} must be an HTTPS URL")
    if not isinstance(manifest["codeowners"], list):
        raise ValueError("invalid codeowners")
    for rel, content in data.items():
        if rel.endswith(".py"):
            ast.parse(content, filename=rel)
    strings = json.loads(data[f"{COMPONENT}/strings.json"])
    if (strings != json.loads(data[f"{COMPONENT}/translations/en.json"])
            or keys(strings) != keys(json.loads(data[f"{COMPONENT}/translations/fr.json"]))
            or strings["entity"]["sensor"].keys() != {"power", "energy", "deviation", "error"}):
        raise ValueError("inconsistent translations")
    icon = data[f"{COMPONENT}/brand/icon.png"]
    if not icon.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x01\x00\x00\x00\x01\x00"):
        raise ValueError("expected a 256×256 PNG icon")
    return manifest, data


def check_release(manifest, data, repository):
    """Deliberate gate; presence checks do not determine copyright ownership."""
    problems = []
    if not any(k.startswith("LICENSE") and data[k].strip() for k in data):
        problems.append("no approved license file")
    if not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", repository or ""):
        problems.append("no confirmed GitHub owner/repository")
    else:
        base = f"https://github.com/{repository}"
        if (not manifest["documentation"].startswith(base + "/")
                or manifest["issue_tracker"] != base + "/issues"):
            problems.append("documentation/issues do not match the confirmed repository")
    if not manifest["codeowners"] or any(not re.fullmatch(r"@[A-Za-z0-9-]+", u)
                                          for u in manifest["codeowners"]):
        problems.append("no confirmed GitHub maintainer(s)")
    return problems


def archive(manifest, data):
    prefix = f"{DOMAIN}-{manifest['version']}/"
    out = BytesIO()
    with ZipFile(out, "w", compression=ZIP_STORED) as z:
        for name in sorted(data):
            info = ZipInfo(prefix + name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            z.writestr(info, data[name])
    return out.getvalue()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, help="new ZIP path (never overwritten)")
    p.add_argument("--release-repository", metavar="OWNER/REPOSITORY", help="enable delivery gate")
    args = p.parse_args()
    try:
        manifest, data = contents(ROOT)
        if args.release_repository is not None:
            if problems := check_release(manifest, data, args.release_repository):
                p.error("; ".join(problems))
        if args.out:
            with args.out.open("xb") as out:
                out.write(archive(manifest, data))
    except (OSError, ValueError, KeyError) as err:
        p.error(str(err))
    print(f"{DOMAIN} {manifest['version']}: {len(data)} allowlisted files")


if __name__ == "__main__":
    main()
