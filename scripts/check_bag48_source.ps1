[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$ScriptPath)

# Probe the shipped G48 fixture's generated source before launching the game.
$ErrorActionPreference = 'Stop'
$source = [IO.File]::ReadAllText((Resolve-Path -LiteralPath $ScriptPath).Path)
$issues = @()
foreach ($probe in @(
    @('Setup', 'G48IIndex', 'DzCreateFrame'),
    @('Pickup', 'G48UIndex', 'G48Free'),
    @('Paint', 'G48PIndex', 'DzFrame')
)) {
    $fn = [regex]::Match($source, ('(?ms)^\s*function Trig_G48' + $probe[0] + 'Actions\b.*?^\s*endfunction\b')).Value
    $loop = [regex]::Match($fn, ('(?ms)exitwhen\s+udg_' + $probe[1] + '\s*>\s*48\b(?<body>.*?)^\s*endloop\b'))
    if (!$loop.Success -or !$loop.Groups['body'].Value.Contains($probe[2])) {
        $issues += "G48$($probe[0]): expected $($probe[2]) inside the 48-slot loop"
    }
}
if ($source -match '(?m)^\s*set\s+udg_G48\w+(?:\[[^\]]+\])?\s*=\s*错误\s*$') {
    $issues += 'G48 assignment contains the editor error placeholder'
}
$branch = [regex]::Match($source, '(?ms)^\s*if[^\r\n]*udg_G48Free\s*>\s*0[^\r\n]*then\b(?<yes>.*?)^\s*else\b(?<no>.*?)^\s*endif\b')
if (!$branch.Success -or !$branch.Groups['yes'].Value.Contains('SaveItemHandle') -or $branch.Groups['yes'].Value.Contains('SetItemPosition') -or !$branch.Groups['no'].Value.Contains('SetItemPosition')) {
    $issues += 'G48Pickup: empty-slot and full-bag actions are in the wrong branches'
}
if ($issues.Count) { $issues | Write-Output; exit 1 }
Write-Output 'G48 source probes passed. Compiler and game checks still required.'
exit 0