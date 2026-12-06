"""Small synthetic fixtures; never sign, install, start Brain or open a real profile."""

import hashlib
import json
import os
import platform
import shutil
import subprocess
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import build_candidate as build
import launch


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.root = Path(self.dir.name)
        self.lock = json.loads((build.HERE / "runtime.example.json").read_bytes())
        self.lock.update(
            status="approved",
            python=platform.python_version(),
            version="1.2.3.0",
            publisher="CN=Synthetic",
            release_cert_sha256="1" * 64,
            makeappx_sha256="2" * 64,
            csc_sha256="3" * 64,
        )
        self.lock["runtime"] = {
            "file": f"python-{self.lock['python']}-embed-amd64.zip",
            "sha256": "4" * 64,
        }
        self.lock["wheels"] = []

    def wheel(self, name, version, requirements=(), extras=()):
        filename = f"{name}-{version}-py3-none-any.whl"
        with zipfile.ZipFile(self.root / filename, "w") as z:
            meta = [f"Name: {name}", f"Version: {version}"]
            meta += ["Requires-Dist: " + req for req in requirements]
            meta += ["Provides-Extra: " + extra for extra in extras]
            z.writestr(f"{name}-{version}.dist-info/METADATA", "\n".join(meta) + "\n\n")
        self.lock["wheels"].append(
            dict(
                name=name,
                file=filename,
                version=version,
                sha256=build.digest(self.root / filename),
            )
        )

    def test_exact_manifest_approval_and_fail_closed_template(self):
        template = build.HERE / "runtime.example.json"
        with self.assertRaisesRegex(ValueError, "unapproved"):
            build.approved(template, build.digest(template))
        self.wheel("wavemind", "1.0")
        path = self.root / "approved.json"
        path.write_text(json.dumps(self.lock))
        self.assertEqual(self.lock, build.approved(path, build.digest(path))[0])
        pin = build.digest(path)
        path.write_text(path.read_text() + " ")
        with self.assertRaisesRegex(ValueError, "approval|approved"):
            build.approved(path, pin)
        self.lock["wheels"][0]["file"] = "../bad.whl"
        path.write_text(json.dumps(self.lock))
        with self.assertRaisesRegex(ValueError, "unsafe"):
            build.approved(path, build.digest(path))

    def test_closed_wheel_set_including_transitive_extras(self):
        self.wheel("wavemind", "1.0", ["adapter[web]>=2"])
        self.wheel("adapter", "2.0", ["http==1; extra == 'web'"], ["web"])
        with self.assertRaisesRegex(ValueError, "http"):
            build.closure(self.lock, self.root)
        self.wheel("http", "1")
        build.closure(self.lock, self.root)
        self.wheel("accidental", "1")
        with self.assertRaisesRegex(ValueError, "unneeded"):
            build.closure(self.lock, self.root)

    def test_no_remote_or_unsafe_archive_inputs(self):
        self.wheel("wavemind", "1", ["dep @ https://fixture.invalid/pkg.whl"])
        with self.assertRaisesRegex(ValueError, "URL"):
            build.closure(self.lock, self.root)
        for unsafe in (
            "../escape",
            "/absolute",
            "C:/bad",
            "sub/file:stream",
            "sub/COM1.txt",
        ):
            with zipfile.ZipFile(self.root / "test.zip", "w") as z:
                z.writestr(unsafe, b"")
            with (
                zipfile.ZipFile(self.root / "test.zip") as z,
                self.assertRaises(ValueError),
            ):
                build.safe_zip(z)

    @unittest.skipUnless(os.name == "nt", "Windows launcher")
    def test_profile_preconditions_and_loopback(self):
        data = self.root / "private data"
        data.mkdir()
        self.assertEqual(
            launch.command("init", str(data), [self.root / "bin"])[0], "init"
        )
        with self.assertRaisesRegex(ValueError, "outside"):
            launch.command("init", str(data), [self.root])
        with self.assertRaises(ValueError):
            launch.command("serve", str(data), [])
        (data / "owner.key").write_text("synthetic")
        (data / "state").mkdir()
        (data / "state" / "brain-auth.sqlite3").touch()
        with self.assertRaisesRegex(ValueError, "EMPTY"):
            launch.command("init", str(data), [])
        args = launch.command("serve", str(data), [])
        self.assertEqual(args[-2:], ["--host", "127.0.0.1"])
        self.assertEqual((data / "owner.key").read_text(), "synthetic")

    def test_layout_has_only_manual_full_trust_launch(self):
        build.layout(self.root, self.lock, b"approved-test")
        manifest = ET.parse(self.root / "AppxManifest.xml")
        self.assertEqual(
            manifest.find("{*}Identity").get("Version"), self.lock["version"]
        )
        self.assertEqual(
            [x.get("Name") for x in manifest.findall(".//{*}Capability")],
            ["runFullTrust"],
        )
        self.assertEqual(
            manifest.find(".//{*}Application").get("Executable"), "Brain.exe"
        )
        self.assertFalse(manifest.findall(".//{*}Extension"))
        for image in ("Store", "Tile", "Small"):
            self.assertTrue(
                (self.root / "Assets" / (image + ".png"))
                .read_bytes()
                .startswith(b"\x89PNG")
            )

    @unittest.skipUnless(os.name == "nt", "Windows SDK synthetic packaging")
    def test_sdk_packs_tiny_fixture_and_release_rejects_unsigned_bytes(self):
        sdk = Path(os.environ["ProgramFiles(x86)"]) / "Windows Kits/10/bin"
        tools = sorted(sdk.glob("*/x64/makeappx.exe"))
        csc = (
            Path(os.environ["SystemRoot"])
            / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        )
        if not tools or not csc.is_file() or not shutil.which("powershell"):
            self.skipTest("local Microsoft SDK/compiler/Windows PowerShell needed")
        payload = self.root / "payload"
        payload.mkdir()
        self.wheel("wavemind", "1")
        raw = json.dumps(self.lock).encode()
        manifest = self.root / "lock.json"
        manifest.write_bytes(raw)
        build.layout(payload, self.lock, raw)
        subprocess.run(
            [
                str(csc),
                "/nologo",
                "/platform:x64",
                "/out:" + str(payload / "Brain.exe"),
                str(build.HERE / "BrainLauncher.cs"),
            ],
            cwd=self.root,
            check=True,
            capture_output=True,
        )
        candidate = self.root / "inert.candidate.msix"
        run = subprocess.run(
            [
                str(tools[-1]),
                "pack",
                "/no",
                "/h",
                "SHA256",
                "/d",
                str(payload),
                "/p",
                str(candidate),
            ],
            cwd=self.root,
            capture_output=True,
        )
        self.assertEqual(
            run.returncode, 0, (run.stdout + run.stderr).decode(errors="replace")
        )
        gate = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-File",
                str(build.HERE / "Invoke-BrainDelivery.ps1"),
                "-Mode",
                "Verify",
                "-Package",
                str(candidate),
                "-Manifest",
                str(manifest),
                "-ApprovalSha256",
                hashlib.sha256(raw).hexdigest(),
                "-PackageSha256",
                build.digest(candidate),
            ],
            env={k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"},
            capture_output=True,
        )
        self.assertNotEqual(gate.returncode, 0)
        self.assertIn(b"timestamped release signature", gate.stderr)


if __name__ == "__main__":
    unittest.main()
