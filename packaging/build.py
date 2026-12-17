"""Build deterministic Miliastra Toolkit archives from a reviewed manifest."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path
import re
import stat
import tarfile
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
VERSION = "1.0.0"
MANIFEST = "packaging/files.json"
TOP = frozenset({
    ".gitattributes", ".gitignore", "README.md", "CHANGELOG.md",
    "CONTRIBUTING.md", "LICENSE", "SECURITY.md", "qx.py",
})
DSH = {
    "dsh/package.json", "dsh/README.md", "dsh/cordis.patch.yml", "dsh/check.mjs",
    "dsh/index.js", "dsh/locale/en.json", "dsh/locale/zh.json", "dsh/icon.svg", "dsh/new-project.mjs",
}
FIXED = TOP | DSH | {
    "packaging/build.py", "packaging/README.md", "packaging/knowledge-start.md",
    "knowledge/INDEX.md", "knowledge/MACHINE-INDEX.json", "knowledge/CONFLICTS.md",
    "knowledge/index.py", "catalog/README.md", "catalog/actions.json", "catalog/nodes.json",
    "catalog/chapters.json", "catalog/enums.json", "catalog/entries.json", "catalog/intents.json",
    "workflow/README.md", "workflow/making.md", "workflow/collaboration.md", "workflow/verification.md",
    "workflow/recovery.md", "workflow/templates/brief.md", "workflow/templates/change.md",
    "workflow/templates/review.md", "tools/qx.py", "tools/check_sdk.py", "tools/reference.py",
    "tools/README.md", "tools/UI.md", "tools/PROTOTYPES.md", "tools/REFERENCE.md", "tools/EXTRA.md",
    "tools/engine/offline.py", "tools/engine/reference_public.py",
}
TYPES = {
    "knowledge": {".json", ".md", ".py"},
    "catalog": {".json", ".md"},
    "tools": {".json", ".md", ".py"},
    "workflow": {".json", ".md"},
}
REJECT = re.compile(r"^(?:AUX|CLOCK\$|CON|PRN|NUL|COM\d|LPT\d)(?:\.|$)", re.I)
LEGEND = "SHA256SUMS.txt"


def expect(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    obj = {}
    for name, value in pairs:
        expect(name not in obj, "Duplicate key in manifest")
        obj[name] = value
    return obj


def allowed(name):
    if name in FIXED or name == MANIFEST:
        return True
    parts = name.split("/")
    if len(parts) < 2 or Path(name).suffix not in TYPES.get(parts[0], ()):
        return False
    for part in parts:
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", part):
            return False
        if part.endswith(".") or REJECT.match(part):
            return False
    return True


def read_source(name):
    expect(allowed(name), "File outside public layout")
    path = ROOT
    for part in name.split("/"):
        path = path / part
        info = path.lstat()
        expect(not stat.S_ISLNK(info.st_mode)
               and not (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT),
               "Links are not allowed in source paths")
    expect(path.is_file() and path.resolve().is_relative_to(ROOT), "Not a source file")
    expect(info.st_nlink == 1, "Hard links are not supported")
    data = path.read_bytes()
    expect(b"\0" not in data, "Unexpected binary content")
    data.decode("utf-8")
    return data


def sources():
    raw = read_source(MANIFEST)
    doc = json.loads(raw, object_pairs_hook=unique)
    expect(set(doc) == {"version", "files"} and doc["version"] == VERSION,
           "Release version and manifest disagree")
    matrix = doc["files"]
    expect(isinstance(matrix, dict) and FIXED <= matrix.keys(), "Incomplete manifest")
    expect(MANIFEST not in matrix, "Manifest must not list itself")
    out = {MANIFEST: raw}
    seen = {MANIFEST.casefold()}
    for name, checksum in sorted(matrix.items()):
        expect(name.casefold() not in seen, "Path collision")
        seen.add(name.casefold())
        b = read_source(name)
        expect(digest(b) == checksum, f"Review changed bytes in {name}")
        out[name] = b
    plugin = json.loads(out["dsh/package.json"], object_pairs_hook=unique)
    expect(plugin.get("version") == VERSION, "DSH package version differs")
    return out


def layouts(files):
    source = f"Miliastra-Toolkit-{VERSION}"
    library = f"Miliastra-Knowledge-{VERSION}"
    process = f"Miliastra-Workflow-{VERSION}"
    plugin = f"dsh-miliastra-{VERSION}"
    kb = {"README.md": files["packaging/knowledge-start.md"]}
    flow = {}
    addon = {"LICENSE": files["LICENSE"], "resources/" + MANIFEST: files[MANIFEST]}
    for name, data in files.items():
        if name in {"LICENSE", "SECURITY.md"}:
            kb[name] = flow[name] = data
        if name.startswith(("knowledge/", "catalog/")) or name == "qx.py":
            kb[name] = data
        if name.startswith("workflow/"):
            target = name.removeprefix("workflow/")
            expect(target not in {"LICENSE", "SECURITY.md"}, "Conflicting workflow document")
            flow[target] = data
        if name.startswith("dsh/"):
            addon[name.removeprefix("dsh/")] = data
        elif name.startswith(("knowledge/", "catalog/", "tools/", "workflow/")) or name == "qx.py":
            addon["resources/" + name] = data
    expect(any(n.startswith("catalog/") for n in kb), "Catalog is missing")
    return {
        source + ".zip": (source, files),
        library + ".zip": (library, kb),
        process + ".zip": (process, flow),
        plugin + ".tgz": ("package", addon),
        plugin + ".zip": ("dsh-miliastra", addon),
    }


def zip_data(prefix, parts):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for name, content in sorted(parts.items()):
            entry = zipfile.ZipInfo(f"{prefix}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            z.writestr(entry, content, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return buf.getvalue()


def tgz_data(prefix, parts):
    buf = io.BytesIO()
    with gzip.GzipFile(fileobj=buf, mode="wb", filename="", mtime=0, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for name, content in sorted(parts.items()):
                entry = tarfile.TarInfo(f"{prefix}/{name}")
                entry.size = len(content)
                entry.mode = 0o644
                entry.mtime = entry.uid = entry.gid = 0
                entry.uname = entry.gname = ""
                tar.addfile(entry, io.BytesIO(content))
    return buf.getvalue()


def archives(files):
    lines = []
    for name, (prefix, parts) in sorted(layouts(files).items()):
        contents = (tgz_data if name.endswith(".tgz") else zip_data)(prefix, parts)
        lines.append(f"{digest(contents)}  {name}\n")
        yield name, contents
    yield LEGEND, "".join(lines).encode("ascii")


def verify(where, files):
    expect(where.is_dir(), "Release directory missing")
    expect({p.name for p in where.iterdir()} == set(layouts(files)) | {LEGEND},
           "Unexpected files or missing archive")
    for name, data in archives(files):
        p = where / name
        expect(not p.is_symlink() and p.is_file() and p.read_bytes() == data,
               f"Local rebuild disagrees with {name}")


def build(where, files):
    expect(not where.exists() and not where.is_symlink(), "Choose a new output directory")
    where.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=where.parent, prefix=".build-") as tmp:
        staging = Path(tmp) / "ready"
        staging.mkdir()
        for name, data in archives(files):
            with (staging / name).open("xb") as dst:
                dst.write(data)
        verify(staging, files)
        staging.rename(where)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="check reviewed inputs")
    mode.add_argument("--out", type=Path, help="build in a new directory relative to the project")
    mode.add_argument("--verify", type=Path, help="compare a directory to a local rebuild")
    args = parser.parse_args()
    try:
        files = sources()
        if args.out is not None:
            build(ROOT / args.out, files)
        elif args.verify is not None:
            verify(ROOT / args.verify, files)
        print(json.dumps({"ok": True, "version": VERSION, "files": len(files),
                          "packages": {k: len(v) for k, (_, v) in layouts(files).items()}}))
        return 0
    except (OSError, TypeError, ValueError, KeyError, tarfile.TarError) as exc:
        reason = "Cannot read or write required file" if isinstance(exc, OSError) else str(exc)
        parser.error(reason)


if __name__ == "__main__":
    raise SystemExit(main())
