param(
    [switch]$Clean,          # remove build/ and dist/ before building
    [switch]$SkipInstaller   # skip Inno Setup Setup.exe even if ISCC.exe is installed
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$build = Join-Path $root "build"
$dist = Join-Path $root "dist"

if ($Clean) {
    Remove-Item -Recurse -Force $build, $dist -ErrorAction SilentlyContinue
}

# Signing happens before zip/installer/hash steps so every artifact and SHA256SUMS contain the signed files.
function Sign-File($path) {
    if (-not $env:XYPLANE_SIGN_CERT_SHA1) { Write-Host "Signing skipped"; return }
    $signtool = (Get-Command signtool -ErrorAction SilentlyContinue).Source
    if (-not $signtool) { throw "signtool.exe not found (install the Windows SDK)" }
    & $signtool sign /sha1 $env:XYPLANE_SIGN_CERT_SHA1 /fd SHA256 /tr http://timestamp.digicert.com /td SHA256 $path
    if ($LASTEXITCODE -ne 0) { throw "signtool failed for $path" }
}
$init = Get-Content (Join-Path $root "xyplane\__init__.py") -Raw
if ($init -notmatch '__version__\s*=\s*"([^"]+)"') { throw "__version__ not found" }
$version = $Matches[1]

& $python -m PyInstaller --noconfirm --workpath $build --distpath $dist (Join-Path $PSScriptRoot "xyplane.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$appDir = Join-Path $dist "XYplane"
foreach ($name in "XYplane.exe", "xyplane-cli.exe") {
    if (-not (Test-Path (Join-Path $appDir $name))) { throw "$name missing" }
    Sign-File (Join-Path $appDir $name)
}

# A module that PyInstaller missed shows only in the built program, so its graph kinds must equal those of the source.
$job = Join-Path $PSScriptRoot "smoke_kinds.py"
Push-Location $root
$wanted = "$(& $python -m xyplane --background --python $job)"
$built = "$(& (Join-Path $appDir "xyplane-cli.exe") --background --python $job)"
Pop-Location
if (-not $wanted -or $built -ne $wanted) { throw "The built program lacks graph kinds.`nSource: $wanted`nBuilt: $built" }

# License files go beside the exe so users see them without opening _internal.
& $python (Join-Path $root "tools\third_party_notices.py")
if ($LASTEXITCODE -ne 0) { throw "third_party_notices.py failed" }
Copy-Item (Join-Path $root "LICENSE") (Join-Path $appDir "LICENSE.txt")
Copy-Item (Join-Path $root "THIRD_PARTY_NOTICES.txt") $appDir

$zip = Join-Path $dist "XYplane-$version-win64.zip"
Remove-Item -Force $zip -ErrorAction SilentlyContinue
Compress-Archive -Path $appDir -DestinationPath $zip
Write-Host "Built $appDir"
Write-Host "Built $zip"

$artifacts = @($zip)

if (-not $SkipInstaller) {
    $isccCmd = Get-Command ISCC -ErrorAction SilentlyContinue
    $isccCandidates = @()
    if ($isccCmd) { $isccCandidates += $isccCmd.Source }
    $isccCandidates += @(
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    )
    $iscc = $isccCandidates | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
    if ($iscc) {
        $setupExe = Join-Path $dist "XYplane-$version-Setup.exe"
        Remove-Item -Force $setupExe -ErrorAction SilentlyContinue
        & $iscc "/DAppVersion=$version" (Join-Path $PSScriptRoot "xyplane.iss")
        if ($LASTEXITCODE -ne 0) { throw "Inno Setup (ISCC) failed" }
        if (-not (Test-Path $setupExe)) { throw "Setup.exe missing" }
        Sign-File $setupExe
        $artifacts += $setupExe
        Write-Host "Built $setupExe"
    } else {
        Write-Host "Inno Setup (ISCC.exe) not found; skipping Setup.exe. Install with: winget install JRSoftware.InnoSetup"
    }
}

$sumsPath = Join-Path $dist "SHA256SUMS.txt"
$sumLines = foreach ($item in $artifacts) {
    $hash = (Get-FileHash $item -Algorithm SHA256).Hash
    "$hash  $(Split-Path -Leaf $item)"
}
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllLines($sumsPath, $sumLines, $utf8NoBom)
Write-Host "Built $sumsPath"
