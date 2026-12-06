# Brain Windows delivery: candidate, signature, deployment

This is **delivery tooling, not a released installer**. It builds a per-user
x64 desktop MSIX with its own interpreter; the target does not need developer
tools, system Python, pip, a registry login, or an online updater. No production
wheel set, production certificate, timestamped package, successful upgrade or
data-preservation acceptance run is supplied. D2 remains unverified.

## 1. Approve inputs outside the build

Use an access-controlled **offline, disposable build host** with Windows x64,
full CPython matching the embedded runtime exactly, pip, .NET Framework's
`csc.exe`, and the Windows SDK's [MakeAppx](https://learn.microsoft.com/en-us/windows/msix/package/create-app-package-with-makeappx-tool).
Pin the build VM image and the source revision of these scripts in the release
record. Use separate input, scratch, and output directories on local fixed
drives with adequate space. No live Brain profile belongs on the build host.

1. Copy [runtime.example.json](../../deploy/windows-brain/runtime.example.json)
   to an external release workspace. It is intentionally rejected as checked in.
   The release owner supplies the exact MSIX four-part version, certificate
   subject as MSIX publisher, SHA-256 of the DER release certificate (not its
   SHA-1 store thumbprint), tool hashes, CPython patch version, and pip version.
2. Provide the vetted official `python-X.Y.Z-embed-amd64.zip` and **local
   wheel files** for WaveMind *from the approved revision* and its complete
   Windows x64 dependency closure. Record the filename, distribution, exact
   version and SHA-256 of each wheel; retain build provenance and license
   review. An arbitrary public `wavemind==2.14.0` is not proof of that revision.
   Set `extras` deliberately, e.g. `["signed-outcomes"]` only for releases
   requiring that supported extra. Do not copy a developer venv, cache or key.
3. Independently review and approve the manifest bytes, set `status: approved`
   before hashing the final bytes, and distribute the approved digest through
   a separately authenticated release record. Generating both a manifest and
   its purported approval on an untrusted build host establishes no trust.

## 2. Build the candidate

From the checkout, with **absolute local** paths substituted:

```powershell
$tools = 'C:\Tools\wavemind\deploy\windows-brain'
$sdk = 'C:\Program Files (x86)\Windows Kits\10\bin\10.0.26100.0\x64'
$compiler = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
& 'C:\BuildPython\python.exe' -I -B "$tools\build_candidate.py" `
  --manifest C:\Build\approved.json --approval-sha256 $approvedManifestDigest `
  --inputs C:\Build\artifacts --scratch C:\Build\scratch `
  --makeappx "$sdk\makeappx.exe" --csc $compiler `
  --output C:\Build\out\Brain.candidate.msix
if ($LASTEXITCODE) { throw 'Candidate build failed' }
```

The builder hashes private copies of only the enumerated inputs, checks wheel
metadata, runtime markers, Python and wheel compatibility, transitive extras,
and missing or surplus packages. Direct URL dependencies are rejected. pip
installs only the listed local wheels with no resolver, index, sdists, or cache;
the builder first validates the closure separately. Before MakeAppx runs, the
isolated embedded interpreter must import the bundled WaveMind, start the
Brain-only application's lifespan against a disposable synthetic profile, and
return the owner HTML, stylesheet, and all three JavaScript modules through
in-process HTTP requests. It opens no HTTP listener and uses no real profile.
This tests packaged resources, not browser rendering or an installed MSIX.
MakeAppx validates the package; existing output is never replaced.
This is a repeatable input/command recipe, **not** a bit-identical-build claim:
compiler/ZIP metadata and subsequent signing/timestamps can vary.

## 3. Sign externally; seal only a verified release

Hash and retain the unsigned candidate. In the approved signer's environment,
sign a **copy** using the corresponding production code-signing key and an
approved RFC 3161 timestamp. See [Microsoft's MSIX signing guide](https://learn.microsoft.com/en-us/windows/msix/package/sign-app-package-using-signtool).
For a protected certificate store, an operator might use:

```powershell
& "$sdk\signtool.exe" sign /fd SHA256 /sha1 $storeThumbprint /tr $approvedTsa /td SHA256 C:\Signing\Brain.signed.msix
if ($LASTEXITCODE) { throw 'Signing failed' }
& "$sdk\signtool.exe" verify /pa /all /tw /v C:\Signing\Brain.signed.msix
if ($LASTEXITCODE) { throw 'Signature verification failed or warned' }
```

The timestamp step requires separately approved access or the signing service;
it is **not part of the offline build**. No tool here installs a root, imports a
certificate, accesses a private key, or publishes a package. Trust policy and
revocation evidence must be provisioned by the administrator. Do not weaken
Windows policy to get past verification. Record the final signed package hash
via the independent release channel. Use the reviewed scripts in a clean,
standard Windows PowerShell 5.1 session, not scripts supplied by a candidate.

```powershell
$gate = "$tools\Invoke-BrainDelivery.ps1"
$approved = @{
  Package = 'C:\Signing\Brain.signed.msix'; PackageSha256 = $approvedSignedDigest
  Manifest = 'C:\Build\approved.json'; ApprovalSha256 = $approvedManifestDigest
}
& $gate -Mode Verify @approved
& $gate -Mode Seal @approved -ReleaseDirectory C:\Releases
```

Every mode rechecks the signed bytes, exact approval manifest, trusted
timestamped embedded signature, pinned signer and code-signing EKU, embedded
runtime lock, and package name/publisher/version/architecture. Seal creates a
new file in an existing release directory; it cannot overwrite an old release.
A candidate, self-issued substitute, hash mismatch, absent timestamp, wrong
identity, or unreadable signature is not a release. A valid signature attests
who signed those bytes; it does not prove runtime correctness.

## 4. Install, upgrade, rollback

Install on a disposable clean VM first. Point `$approved.Package` at the
verified MSIX there. `Verify` never installs; adding `-WhatIf` to an install
mode checks release and transition preconditions without calling deployment.

```powershell
& $gate -Mode Install @approved
# When a later signed version is approved, use THAT package's approval:
& $gate -Mode Upgrade @newApproval -ExpectedInstalledVersion '1.0.0.0' -RecoveryCopyVerified
# Only for an explicitly authorized return to the approved, older BINARY:
& $gate -Mode Rollback @oldApproval -ExpectedInstalledVersion '1.1.0.0' -RecoveryCopyVerified
```

The script uses native [per-user MSIX deployment](https://learn.microsoft.com/en-us/powershell/module/appx/add-appxpackage).
Install requires absence, upgrade requires a higher version, rollback requires
a lower version, and both require the exact expected installed version and
matching publisher. No force shutdown, unregister, unsigned install, package
repair, or uninstall/reinstall fallback. Stop the Brain console before an
update. On failure, stop and inspect the registered identity and deployment
log before any retry. The script does not claim an automatic restore.

Launch **WaveMind Brain** from Start only when ready. `init` requires an
explicit, existing empty local directory, e.g. a user-private
`C:\BrainData\Alice` with OS ACLs set by its owner. `state\` and `owner.key`
stay there, outside package-managed or redirected AppData. `serve` uses only
the existing loopback service on 127.0.0.1; installation starts no service,
listener, startup task, update job, or firewall rule. Local data remains
plaintext. Choose `doctor` to inspect an initialized profile. Do not expose or
print its key. The launcher never chooses a default profile. Before `serve`
or `doctor`, it checks for a nonempty key, initialized auth store, and main
Brain database without opening them for writing. The experience database is
lazy: its absence is normal before materialization, but not when the main
store references materialized experience or orphan sidecars remain. If the
preflight finds a partial or ambiguous profile, it stops without creating
replacement files. Close writers and inspect a separate recovery copy; this
check is not a full integrity test.

**RecoveryCopyVerified is an operator attestation, not a backup command.**
Before changing binaries, stop writers; preserve the protected profile and key
under your authorized cold-backup procedure. Test recovery into a **different**
protected directory. Also consult [Brain backup/restore limitations](personal.md#results-removal-and-portability):
a logical archive does not carry credentials or all live access grants. Never
open a newer/migrated profile using an older binary without independent schema
compatibility evidence. Test the old binary on a separate, pre-upgrade recovery
copy; preserve the newer profile untouched. Package operations never take a
profile argument, replace a database, roll back revocations, or delete user data.

## 5. Evidence before distribution

- Lightweight checks: `python -B -m unittest discover -s deploy/windows-brain -v`
  and `powershell -NoProfile -File deploy/windows-brain/Test-Transitions.ps1`.
  Set `$env:WM_REQUIRE_WINDOWS_SDK = '1'` on the Windows release-check runner:
  missing x64 MakeAppx, the .NET Framework compiler, or Windows PowerShell then
  fails the fixture instead of skipping it. The SDK test compiles the launcher
  and packs an inert fixture. The app smoke also runs with the test interpreter
  against a disposable profile. Neither is a full embedded-runtime build,
  signing run, installed-package test, or live user-profile check.
- Outstanding: build from real approved artifacts on a clean offline host, sign
  and verify with the production trust chain, exercise failure for a tampered
  package and wrong trusted signer, then install on a clean standard-user VM
  without Python/SDK. Validate initial launch, key ACL, loopback-only binding,
  add a nonsecret canary, backup, clean shutdown, signed upgrade, authenticated
  canary and access checks, rejection of wrong-version/in-use deployments, and
  signed rollback against a separate compatible copy. Record the exact Windows
  build, release/lock digests, cert fingerprint, and outcomes. Finally compare
  external profile/key hashes before/after uninstall **on that VM only**.
