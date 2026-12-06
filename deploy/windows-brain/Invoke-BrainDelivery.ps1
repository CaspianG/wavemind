#requires -Version 5.1
[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)][ValidateSet('Verify', 'Seal', 'Install', 'Upgrade', 'Rollback')][string]$Mode,
    [Parameter(Mandatory)][string]$Package,
    [Parameter(Mandatory)][string]$Manifest,
    [Parameter(Mandatory)][string]$ApprovalSha256,
    [Parameter(Mandatory)][string]$PackageSha256,
    [string]$ReleaseDirectory,
    [string]$ExpectedInstalledVersion,
    [switch]$RecoveryCopyVerified
)
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'ReleaseGate.psm1') -Force

function Local-Path([string]$Path) {
    if ($Path -notmatch '^[A-Za-z]:\\[^:]+$') { throw 'Expected an absolute local path.' }
    $full = [IO.Path]::GetFullPath($Path)
    if ([IO.DriveInfo]::new($full.Substring(0, 3)).DriveType -ne 'Fixed') { throw 'Local fixed drive required.' }
    for ($p = $full; $p; $p = [IO.Path]::GetDirectoryName($p)) {
        if (([IO.File]::GetAttributes($p) -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
            throw 'Release inputs and destinations cannot traverse reparse points.'
        }
    }
    return $full
}

$file = Local-Path $Package
if ([IO.Path]::GetExtension($file) -ine '.msix') { throw 'Expected an MSIX package.' }
$bytes = [IO.File]::ReadAllBytes((Local-Path $Manifest))
# Hold a non-write/non-delete-sharing handle through verification AND consumption.
$handle = [IO.File]::Open($file, 'Open', 'Read', 'Read')
try {
    $lock = Test-BrainRelease $handle $bytes $ApprovalSha256 $PackageSha256
    if ($Mode -eq 'Verify') { "Verified signed WaveMind.Brain $($lock.version)"; return }
    if ($Mode -eq 'Seal') {
        $dest = Join-Path (Local-Path $ReleaseDirectory) "WaveMind.Brain-$($lock.version)-x64.msix"
        if ($PSCmdlet.ShouldProcess($dest, 'Create verified release copy')) {
            $stage = Join-Path ([IO.Path]::GetDirectoryName($dest)) ([guid]::NewGuid().ToString() + '.partial')
            $out = [IO.File]::Open($stage, 'CreateNew', 'Write', 'None')
            try {
                try { $handle.Position = 0; $handle.CopyTo($out); $out.Flush($true) } finally { $out.Dispose() }
                [IO.File]::Move($stage, $dest) # same directory, refuses overwrite
            } finally { if ([IO.File]::Exists($stage)) { [IO.File]::Delete($stage) } }
        }
        return
    }
    $installed = @(Get-AppxPackage -Name 'WaveMind.Brain' -ErrorAction Stop)
    if ($installed.Count -gt 1 -or ($installed.Count -eq 1 -and $installed[0].Publisher -cne $lock.publisher)) {
        throw 'Ambiguous or conflicting installed package identity.'
    }
    $current = if ($installed.Count) { $installed[0].Version.ToString() } else { '' }
    $transition = Get-ApprovedTransition $Mode ([version]$lock.version) $current $ExpectedInstalledVersion $RecoveryCopyVerified.IsPresent
    if ($PSCmdlet.ShouldProcess("WaveMind.Brain $($lock.version) for current user", $transition)) {
        # Never terminate an in-use process, run an app, restore a profile or remove a package.
        if ($transition -eq 'Rollback') { Add-AppxPackage -Path $file -ForceUpdateFromAnyVersion -ErrorAction Stop }
        else { Add-AppxPackage -Path $file -ErrorAction Stop }
        $after = @(Get-AppxPackage -Name 'WaveMind.Brain' -ErrorAction Stop)
        if ($after.Count -ne 1 -or $after[0].Publisher -cne $lock.publisher -or
            $after[0].Version.ToString() -cne $lock.version) { throw 'Post-deployment identity mismatch.' }
    }
} finally { $handle.Dispose() }
