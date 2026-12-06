# Pure deployment policy tests; no Appx cmdlets, signers or profiles.
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $PSScriptRoot 'ReleaseGate.psm1') -Force
foreach ($case in @(
    @('Install', '1.0.0.0', '', '', $false, $true),
    @('Install', '1.0.0.0', '1.0.0.0', '', $false, $false),
    @('Upgrade', '2.0.0.0', '1.0.0.0', '1.0.0.0', $true, $true),
    @('Upgrade', '2.0.0.0', '1.0.0.0', '1.0.0.0', $false, $false),
    @('Upgrade', '2.0.0.0', '1.0.0.0', '1.1.0.0', $true, $false),
    @('Upgrade', '1.0.0.0', '2.0.0.0', '2.0.0.0', $true, $false),
    @('Rollback', '1.0.0.0', '2.0.0.0', '2.0.0.0', $true, $true),
    @('Rollback', '2.0.0.0', '1.0.0.0', '1.0.0.0', $true, $false)
)) {
    $argsForTest = $case[0..4]
    try { $null = Get-ApprovedTransition @argsForTest; $allowed = $true }
    catch { $allowed = $false }
    if ($allowed -ne $case[5]) { throw "Unexpected transition verdict: $case" }
}
'8 deployment policy cases passed (no installation).'
