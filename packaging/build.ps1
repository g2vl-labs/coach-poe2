# Builds dist\CoachPoE2-Setup-<version>.exe and its .sha256.
# Needs Python 3.11+ with tkinter and Inno Setup 6.
[CmdletBinding()]
param([string]$Python = "")

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$Venv = Join-Path $Root ".venv"
$VenvPython = Join-Path $Venv "Scripts\python.exe"

function Invoke-Checked([string]$Program, [string[]]$Arguments) {
    # Native tools write progress to stderr: judge them by the exit code
    $ErrorActionPreference = "Continue"
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Failed ($LASTEXITCODE): $Program $Arguments" }
}

function Find-InnoCompiler {
    $candidates = @(
        $env:ISCC,
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe"),
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe")
    )
    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path $candidate)) { return $candidate }
    }
    throw "Inno Setup 6 was not found. Install it or set the ISCC environment variable to ISCC.exe."
}

if (-not (Test-Path $VenvPython)) {
    if ($Python) { Invoke-Checked $Python @("-m", "venv", $Venv) }
    else { Invoke-Checked "py" @("-3", "-m", "venv", $Venv) }
}
$Compiler = Find-InnoCompiler
Invoke-Checked $VenvPython @("-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-e", "$Root[dev]")

$Version = (Select-String -Path (Join-Path $Root "src\coach_poe2\__init__.py") -Pattern '__version__ = "([^"]+)"').Matches[0].Groups[1].Value
$Dist = Join-Path $Root "dist"
Invoke-Checked $VenvPython @(
    "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN",
    "--distpath", $Dist, "--workpath", (Join-Path $Root "build"), (Join-Path $PSScriptRoot "coach.spec")
)
Invoke-Checked $Compiler @("/Qp", "/DAppVersion=$Version", (Join-Path $PSScriptRoot "installer.iss"))

$Setup = Join-Path $Dist "CoachPoE2-Setup-$Version.exe"
$Hash = (Get-FileHash $Setup -Algorithm SHA256).Hash.ToLower()
[IO.File]::WriteAllText("$Setup.sha256", "$Hash  $(Split-Path -Leaf $Setup)`n")
Write-Host "Ready: $Setup"
Write-Host "SHA-256: $Hash"
