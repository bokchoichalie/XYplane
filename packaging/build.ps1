param(
    [switch]$Clean  # remove build/ and dist/ before building
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$build = Join-Path $root "build"
$dist = Join-Path $root "dist"

if ($Clean) {
    Remove-Item -Recurse -Force $build, $dist -ErrorAction SilentlyContinue
}

$init = Get-Content (Join-Path $root "xyplane\__init__.py") -Raw
if ($init -notmatch '__version__\s*=\s*"([^"]+)"') { throw "__version__ not found" }
$version = $Matches[1]

& $python -m PyInstaller --noconfirm --workpath $build --distpath $dist (Join-Path $PSScriptRoot "xyplane.spec")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$appDir = Join-Path $dist "XYplane"
if (-not (Test-Path (Join-Path $appDir "XYplane.exe"))) { throw "XYplane.exe missing" }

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
