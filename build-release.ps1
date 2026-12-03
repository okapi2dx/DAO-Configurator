$ErrorActionPreference = 'Stop'

$root = $PSScriptRoot
$firmwareOutput = Join-Path $root 'app\build\DAO_SS001_HID_LIGHT_BOARD_LED_REV9675.hex'
$releaseDirectory = Join-Path $root 'release'

$nodeVersion = (node --version).Trim()
if ($LASTEXITCODE -ne 0 -or $nodeVersion -notmatch '^v24\.') {
    throw "Node.js 24.x is required. Detected $nodeVersion"
}

New-Item -ItemType Directory -Force (Split-Path $firmwareOutput) | Out-Null
$previousPythonPath = $env:PYTHONPATH
try {
    $env:PYTHONPATH = "$(Join-Path $root 'audit');$(Join-Path $root 'firmware\entry-build-20261128')"
    Push-Location $root
    try {
        python audit/build_beef_analog_hold_experiment.py
        if ($LASTEXITCODE -ne 0) { throw "Firmware base build failed with exit code $LASTEXITCODE" }
        python audit/build_led_pwm.py --hid-light
        if ($LASTEXITCODE -ne 0) { throw "Firmware build failed with exit code $LASTEXITCODE" }
    }
    finally { Pop-Location }
}
finally { $env:PYTHONPATH = $previousPythonPath }
if (-not (Test-Path $firmwareOutput -PathType Leaf)) {
    throw "Built firmware not found. $firmwareOutput"
}

Push-Location (Join-Path $root 'app\dao-config')
try {
    npm ci
    if ($LASTEXITCODE -ne 0) {
        throw "Configurator dependency installation failed with exit code $LASTEXITCODE"
    }
}
finally {
    Pop-Location
}

Push-Location (Join-Path $root 'app\desktop')
try {
    npm ci
    if ($LASTEXITCODE -ne 0) {
        throw "Desktop dependency installation failed with exit code $LASTEXITCODE"
    }

    npm run dist
    if ($LASTEXITCODE -ne 0) {
        throw "Portable EXE build failed with exit code $LASTEXITCODE"
    }
}
finally {
    Pop-Location
}

$builtExecutable = Join-Path $root 'app\build\DAO-Configurator-V1.00.exe'
if (-not (Test-Path $builtExecutable -PathType Leaf)) {
    throw "Built executable not found. $builtExecutable"
}

New-Item -ItemType Directory -Force $releaseDirectory | Out-Null
$releaseExecutable = Join-Path $releaseDirectory 'DAO-Configurator-V1.00.exe'
$releaseFirmware = Join-Path $releaseDirectory 'DAO_SS001_ENTRY-V1.00.hex'

Copy-Item $builtExecutable $releaseExecutable -Force
Copy-Item $firmwareOutput $releaseFirmware -Force

$checksumLines = foreach ($file in @($releaseExecutable, $releaseFirmware)) {
    $hash = (Get-FileHash $file -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $([System.IO.Path]::GetFileName($file))"
}

[System.IO.File]::WriteAllLines(
    (Join-Path $releaseDirectory 'SHA256SUMS.txt'),
    $checksumLines,
    [System.Text.Encoding]::ASCII
)

Write-Output 'Release files created.'
Get-Content (Join-Path $releaseDirectory 'SHA256SUMS.txt')
