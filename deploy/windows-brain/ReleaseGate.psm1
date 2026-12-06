Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Get-Digest([byte[]]$Bytes) {
    $sha = [Security.Cryptography.SHA256]::Create()
    try { return ([BitConverter]::ToString($sha.ComputeHash($Bytes))).Replace('-', '').ToLowerInvariant() }
    finally { $sha.Dispose() }
}

function Get-ApprovedTransition {
    param([string]$Mode, [version]$Target, [string]$Installed, [string]$ExpectedInstalled, [bool]$RecoveryReady)
    if ($Mode -eq 'Install' -and !$Installed -and !$ExpectedInstalled) { return 'Install' }
    if ($Mode -notin @('Upgrade', 'Rollback') -or !$RecoveryReady -or !$Installed -or
        $Installed -cne $ExpectedInstalled) {
        throw 'Installation state mismatch, or verified recovery copy not acknowledged.'
    }
    if ($Mode -eq 'Upgrade' -and $Target -gt [version]$Installed) { return 'Upgrade' }
    if ($Mode -eq 'Rollback' -and $Target -lt [version]$Installed) { return 'Rollback' }
    throw 'Wrong version direction; refusing replacement.'
}

function Read-Member($Zip, [string]$Name) {
    $items = @($Zip.Entries | Where-Object { $_.FullName -ieq $Name })
    if ($items.Count -ne 1 -or $items[0].Length -gt 1MB) { throw "Invalid package member: $Name" }
    $reader = $items[0].Open()
    $memory = New-Object IO.MemoryStream
    try {
        $reader.CopyTo($memory)
        return ,$memory.ToArray()
    } finally { $memory.Dispose(); $reader.Dispose() }
}

function Test-BrainRelease {
    param([IO.FileStream]$Package, [byte[]]$ManifestBytes, [string]$ApprovalHash, [string]$PackageHash)
    if ($ApprovalHash -cnotmatch '^[a-f0-9]{64}$' -or (Get-Digest $ManifestBytes) -cne $ApprovalHash) {
        throw 'Runtime approval hash mismatch.'
    }
    $lock = [Text.Encoding]::UTF8.GetString($ManifestBytes) | ConvertFrom-Json
    if ($lock.schema -cne 'wavemind.brain.windows.v1' -or $lock.status -cne 'approved' -or
        $lock.release_cert_sha256 -cnotmatch '^[a-f0-9]{64}$' -or
        $lock.version -cnotmatch '^[1-9][0-9]{0,4}(\.[0-9]{1,5}){3}$' -or
        $lock.publisher -ceq 'CN=UNAPPROVED' -or !$lock.publisher.StartsWith('CN=')) {
        throw 'Unapproved release identity.'
    }
    $Package.Position = 0
    $sha = [Security.Cryptography.SHA256]::Create()
    try { $actual = ([BitConverter]::ToString($sha.ComputeHash($Package))).Replace('-', '') }
    finally { $sha.Dispose() }
    if ($PackageHash -cnotmatch '^[a-f0-9]{64}$' -or
        $actual -ine $PackageHash) {
        throw 'Signed package hash mismatch.'
    }
    $signature = Get-AuthenticodeSignature -LiteralPath $Package.Name
    if ($signature.Status -ne 'Valid' -or $signature.SignatureType -ne 'Authenticode' -or
        !$signature.SignerCertificate -or !$signature.TimeStamperCertificate) {
        throw 'Windows did not validate a timestamped release signature.'
    }
    $leaf = $signature.SignerCertificate
    if ((Get-Digest $leaf.RawData) -cne $lock.release_cert_sha256) { throw 'Wrong release certificate.' }
    $eku = @($leaf.Extensions | Where-Object { $_.Oid.Value -eq '2.5.29.37' } |
        ForEach-Object { $_.EnhancedKeyUsages } | ForEach-Object { $_.Value })
    if ($eku -notcontains '1.3.6.1.5.5.7.3.3') { throw 'Code-signing certificate required.' }
    Add-Type -AssemblyName System.IO.Compression
    $Package.Position = 0
    $zip = [IO.Compression.ZipArchive]::new($Package, [IO.Compression.ZipArchiveMode]::Read, $true)
    try {
        if (!$zip.GetEntry('AppxSignature.p7x')) { throw 'MSIX lacks an embedded signature.' }
        if ((Get-Digest (Read-Member $zip 'approved-runtime.json')) -cne $ApprovalHash) {
            throw 'Package was not built with the approved runtime manifest.'
        }
        $xml = New-Object Xml.XmlDocument
        $xml.XmlResolver = $null
        $bytes = Read-Member $zip 'AppxManifest.xml'
        $stream = [IO.MemoryStream]::new($bytes)
        $settings = New-Object Xml.XmlReaderSettings
        $settings.DtdProcessing = [Xml.DtdProcessing]::Prohibit
        $reader = [Xml.XmlReader]::Create($stream, $settings)
        try { $xml.Load($reader) } finally { $reader.Dispose(); $stream.Dispose() }
        $id = $xml.Package.Identity
        if ($id.Name -cne 'WaveMind.Brain' -or $id.Publisher -cne $lock.publisher -or
            $id.Version -cne $lock.version -or $id.ProcessorArchitecture -cne 'x64') {
            throw 'Unexpected MSIX identity.'
        }
        return $lock
    } finally { $zip.Dispose() }
}

Export-ModuleMember -Function Test-BrainRelease, Get-ApprovedTransition
