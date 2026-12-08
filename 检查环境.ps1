param([string]$EditorUrl)
$ErrorActionPreference = 'Stop'
$script = Join-Path $PSScriptRoot 'scripts\doctor.py'
$candidates = @('py','python')
if ($env:VIRTUAL_ENV) {
    $venvPython = Join-Path $env:VIRTUAL_ENV 'Scripts\python.exe'
    if (Test-Path -LiteralPath $venvPython) { $candidates = @($venvPython) + $candidates }
}
foreach ($name in $candidates) {
    $cmd = Get-Command $name -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (!$cmd -or $cmd.Source -match '\\WindowsApps\\') { continue }
    $options = @()
    if ($name -eq 'py') { $options += '-3' }
    & $cmd.Source @options -c 'import sys; sys.exit(sys.version_info < (3,8))'
    if ($LASTEXITCODE -ne 0) { continue }
    $options += @('-B','-X','utf8',$script)
    if ($EditorUrl) { $options += @('--editor-url',$EditorUrl) }
    & $cmd.Source @options
    exit $LASTEXITCODE
}
Write-Output '未找到可用的 Python 3.8+。已有虚拟环境时可用其中的 python.exe 运行 scripts\doctor.py；也可先阅读 README 和随包模板。'
exit 1
