"""Build an unsigned MSIX candidate from an externally approved local closure."""

import argparse
import ctypes
import hashlib
import json
import os
import platform
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
import zlib
from email.parser import BytesParser
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEX = re.compile("[0-9a-f]{64}")


def fail(message):
    raise ValueError(message)


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            sha.update(chunk)
    return sha.hexdigest()


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            fail("duplicate manifest key: " + k)
        result[k] = v
    return result


def approved(path, expected):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        fail("runtime manifest is not the separately approved SHA-256")
    lock = json.loads(raw, object_pairs_hook=unique)
    if lock["schema"] != "wavemind.brain.windows.v1" or lock["status"] != "approved":
        fail("unapproved runtime manifest")
    if not HEX.fullmatch(lock["release_cert_sha256"]) or not lock[
        "publisher"
    ].startswith("CN="):
        fail("explicit release certificate and publisher required")
    if lock["publisher"] == "CN=UNAPPROVED" or not re.fullmatch(
        r"[1-9]\d{0,4}(\.\d{1,5}){3}", lock["version"]
    ):
        fail("invalid release identity")
    if any(int(v) > 65535 or str(int(v)) != v for v in lock["version"].split(".")):
        fail("invalid MSIX version")
    if not re.fullmatch(r"3\.\d{1,2}\.\d{1,3}", lock["python"]):
        fail("exact CPython patch version required")
    if lock["runtime"]["file"] != f"python-{lock['python']}-embed-amd64.zip":
        fail("expected the pinned amd64 CPython embeddable distribution")
    if not isinstance(lock["extras"], list) or not all(
        re.fullmatch(r"[a-z0-9-]+", x) for x in lock["extras"]
    ):
        fail("invalid root extras")
    if not lock["wheels"] or not all(
        HEX.fullmatch(v) for v in (lock["makeappx_sha256"], lock["csc_sha256"])
    ):
        fail("pinned build tools and wheels required")
    seen = set()
    for entry in [lock["runtime"], *lock["wheels"]]:
        name = entry["file"]
        if (
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]+", name)
            or not HEX.fullmatch(entry["sha256"])
            or name.casefold() in seen
        ):
            fail("unsafe, duplicate or unpinned artifact")
        seen.add(name.casefold())
    return lock, raw


def safe_zip(z):
    seen = set()
    for info in z.infolist():
        name = info.filename.rstrip("/")
        if (
            "\\" in name
            or not name
            or info.flag_bits & 1
            or stat.S_ISLNK(info.external_attr >> 16)
            or name.casefold() in seen
        ):
            fail("unsafe or duplicate ZIP entry")
        for part in name.split("/"):
            if (
                part in {"", ".", ".."}
                or part.endswith((" ", "."))
                or re.search(r'[<>:"|?*\x00-\x1f]', part)
                or re.fullmatch(
                    r"(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(\..*)?", part, re.I
                )
            ):
                fail("unsafe ZIP path")
        seen.add(name.casefold())


def closure(lock, inputs):
    # Use the approved host pip's own PEP 440/508 parser, not a second installer.
    from pip._vendor.packaging.markers import default_environment
    from pip._vendor.packaging.requirements import Requirement
    from pip._vendor.packaging.specifiers import SpecifierSet
    from pip._vendor.packaging.tags import sys_tags
    from pip._vendor.packaging.utils import canonicalize_name, parse_wheel_filename

    tags, records = set(sys_tags()), {}
    for item in lock["wheels"]:
        name, version, _, wheel_tags = parse_wheel_filename(item["file"])
        if (
            name != canonicalize_name(item["name"])
            or str(version) != item["version"]
            or name in records
            or not tags.intersection(wheel_tags)
        ):
            fail("wrong platform, version, name or duplicate wheel: " + item["file"])
        with zipfile.ZipFile(inputs / item["file"]) as z:
            safe_zip(z)
            metadata = [
                n for n in z.namelist() if re.fullmatch(r"[^/]+\.dist-info/METADATA", n)
            ]
            if len(metadata) != 1:
                fail("ambiguous wheel metadata")
            meta = BytesParser().parsebytes(z.read(metadata[0]))
        if (
            canonicalize_name(meta["Name"]) != name
            or meta["Version"] != str(version)
            or lock["python"] not in SpecifierSet(meta.get("Requires-Python", ""))
        ):
            fail("wheel metadata does not match approval")
        reqs = [Requirement(r) for r in meta.get_all("Requires-Dist", [])]
        if any(r.url for r in reqs):
            fail("direct URL dependencies are not permitted")
        records[name] = (version, reqs, set(meta.get_all("Provides-Extra", [])))
    queue = [("wavemind", frozenset(lock["extras"]))]
    visited = set()
    while queue:
        name, extras = queue.pop()
        if (name, extras) in visited:
            continue
        visited.add((name, extras))
        if name not in records:
            fail("missing wheel: " + name)
        _, reqs, provided = records[name]
        if not extras <= provided:
            fail("undeclared extra on " + name)
        for req in reqs:
            if req.marker and not any(
                req.marker.evaluate(dict(default_environment(), extra=e))
                for e in {"", *extras}
            ):
                continue
            dep = canonicalize_name(req.name)
            if dep not in records or records[dep][0] not in req.specifier:
                fail("missing or incompatible dependency: " + str(req))
            queue.append((dep, frozenset(req.extras)))
    if set(records) != {name for name, _ in visited}:
        fail("wheelhouse contains unneeded approved entries")


def layout(stage, lock, raw):
    ns = "http://schemas.microsoft.com/appx/manifest/foundation/windows10"
    ET.register_namespace("", ns)
    ET.register_namespace(
        "uap", "http://schemas.microsoft.com/appx/manifest/uap/windows10"
    )
    ET.register_namespace(
        "rescap",
        "http://schemas.microsoft.com/appx/manifest/foundation/windows10/restrictedcapabilities",
    )
    manifest = ET.parse(HERE / "AppxManifest.xml")
    manifest.find(f"{{{ns}}}Identity").attrib.update(
        Publisher=lock["publisher"], Version=lock["version"]
    )
    manifest.write(stage / "AppxManifest.xml", encoding="utf-8", xml_declaration=True)
    (stage / "approved-runtime.json").write_bytes(raw)
    shutil.copyfile(HERE / "launch.py", stage / "launch.py")
    assets = stage / "Assets"
    assets.mkdir()
    for name, size in (("Store", 50), ("Small", 44), ("Tile", 150)):

        def chunk(tag, data):
            return (
                struct.pack(">I", len(data))
                + tag
                + data
                + struct.pack(">I", zlib.crc32(tag + data))
            )

        pixels = bytearray()
        for y in range(size):
            pixels.append(0)
            for x in range(size):
                pulse = abs((4 * x) % (2 * size) - size)
                pixels.extend(
                    (98, 231, 195)
                    if abs(y - (size + pulse) // 3) < size // 15
                    else (29, 44, 49)
                )
        (assets / (name + ".png")).write_bytes(
            b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(pixels)))
            + chunk(b"IEND", b"")
        )


def build(args):
    import pip

    if sys.platform != "win32":
        fail("build on a local Windows x64 host")
    for path in (
        args.manifest,
        args.inputs,
        args.makeappx,
        args.csc,
        args.output,
        args.scratch,
    ):
        if (
            not path.is_absolute()
            or not re.fullmatch(r"[a-zA-Z]:", path.drive)
            or ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) != 3
        ):
            fail("all paths must be absolute and on local fixed drives")
        if ".." in path.parts or any(
            p.is_symlink()
            or p.exists()
            and p.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
            for p in (path, *path.parents)
        ):
            fail("paths must not traverse reparse points or parent references")
    lock, raw = approved(args.manifest, args.approval_sha256)
    if (
        sys.platform != "win32"
        or platform.machine().lower() not in {"amd64", "x86_64"}
        or struct.calcsize("P") != 8
        or platform.python_version() != lock["python"]
        or pip.__version__ != lock["pip"]
    ):
        fail("use the approved Windows x64 CPython and pip versions")
    for tool, field in ((args.makeappx, "makeappx_sha256"), (args.csc, "csc_sha256")):
        if not tool.is_absolute() or digest(tool) != lock[field]:
            fail("build tool path or hash mismatch")
    if args.output.exists() or not args.output.name.endswith(".candidate.msix"):
        fail("output must be a NEW *.candidate.msix path")
    with tempfile.TemporaryDirectory(prefix="wm-msix-", dir=args.scratch) as tmp:
        root = Path(tmp).resolve()
        stage, inputs = root / "payload", root / "inputs"
        stage.mkdir()
        inputs.mkdir()
        for entry in [lock["runtime"], *lock["wheels"]]:
            source = args.inputs / entry["file"]
            if not source.is_file() or source.resolve().parent != args.inputs.resolve():
                fail("missing or nonlocal input: " + entry["file"])
            local = inputs / entry["file"]
            shutil.copyfile(source, local)
            if digest(local) != entry["sha256"]:
                fail("artifact SHA-256 mismatch: " + entry["file"])
        closure(lock, inputs)
        runtime = stage / "runtime"
        with zipfile.ZipFile(inputs / lock["runtime"]["file"]) as z:
            safe_zip(z)
            z.extractall(runtime)
        major, minor, _ = lock["python"].split(".")
        stem = f"python{major}{minor}"
        pth = runtime / (stem + "._pth")
        if not all(
            p.is_file()
            for p in (pth, runtime / "python.exe", runtime / (stem + ".zip"))
        ):
            fail("not an embeddable CPython layout")
        pth.write_text(
            f"{stem}.zip\n.\nLib/site-packages\nimport site\n", encoding="ascii"
        )
        package_dir = runtime / "Lib" / "site-packages"
        if package_dir.exists():
            fail("unexpected prepopulated interpreter")
        files = [str(inputs / item["file"]) for item in lock["wheels"]]
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PIP_")}
        env["PIP_CONFIG_FILE"] = os.devnull
        subprocess.run(
            [
                sys.executable,
                "-I",
                "-B",
                "-m",
                "pip",
                "--isolated",
                "--disable-pip-version-check",
                "install",
                "--no-input",
                "--no-index",
                "--no-deps",
                "--no-compile",
                "--no-cache-dir",
                "--only-binary=:all:",
                "--target",
                str(package_dir),
                *files,
            ],
            cwd=root,
            env=env,
            check=True,
        )
        subprocess.run(
            [
                str(runtime / "python.exe"),
                "-I",
                "-B",
                "-c",
                "import platform; from wavemind.brain.cli import main; "
                f"assert platform.python_version() == {lock['python']!r}; main(['--help'])",
            ],
            cwd=runtime,
            check=True,
        )
        layout(stage, lock, raw)
        subprocess.run(
            [
                str(args.csc),
                "/nologo",
                "/target:exe",
                "/platform:x64",
                "/optimize+",
                "/out:" + str(stage / "Brain.exe"),
                str(HERE / "BrainLauncher.cs"),
            ],
            cwd=root,
            check=True,
        )
        candidate = root / "unsigned.msix"
        subprocess.run(
            [
                str(args.makeappx),
                "pack",
                "/no",
                "/h",
                "SHA256",
                "/d",
                str(stage),
                "/p",
                str(candidate),
            ],
            cwd=root,
            check=True,
        )
        with candidate.open("rb") as source, args.output.open("xb") as target:
            shutil.copyfileobj(source, target)
    print("UNSIGNED CANDIDATE ONLY:", args.output, digest(args.output))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("manifest", "inputs", "makeappx", "csc", "output", "scratch"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--approval-sha256", required=True)
    build(parser.parse_args())
