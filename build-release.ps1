$ErrorActionPreference = 'Stop'

$root = $PSScriptRoot
$firmwareInput = Join-Path $root 'release-inputs\DAO_SS001_ENTRY-V1.00.hex'
$avrdudeExecutable = Join-Path $root 'app\beef-tool\avrdude\avrdude.exe'
$avrdudeConfig = Join-Path $root 'app\beef-tool\avrdude\avrdude.conf'
$releaseDirectory = Join-Path $root 'release'
$expectedFirmwareSha256 = '95bc92dac603600b55d945ff672e2e2a4371500af92080ab29afb3371678806f'

if (-not (Test-Path $firmwareInput -PathType Leaf)) {
    throw "Firmware input not found. $firmwareInput"
}

foreach ($requiredFile in @($avrdudeExecutable, $avrdudeConfig)) {
    if (-not (Test-Path $requiredFile -PathType Leaf)) {
        throw "AVRDUDE runtime file not found. $requiredFile"
    }
}

$nodeVersion = (node --version).Trim()
if ($LASTEXITCODE -ne 0 -or $nodeVersion -notmatch '^v24\.') {
    throw "Node.js 24.x is required. Detected $nodeVersion"
}

$firmwareHash = (Get-FileHash $firmwareInput -Algorithm SHA256).Hash.ToLowerInvariant()
if ($firmwareHash -ne $expectedFirmwareSha256) {
    throw "ENTRY firmware SHA-256 mismatch. Expected $expectedFirmwareSha256, got $firmwareHash"
}

Push-Location (Join-Path $root 'app\beef-config')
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

$builtExecutable = Join-Path $root 'app\build\DAO-Configurator-V1.01.exe'
if (-not (Test-Path $builtExecutable -PathType Leaf)) {
    throw "Built executable not found. $builtExecutable"
}

New-Item -ItemType Directory -Force $releaseDirectory | Out-Null
$releaseExecutable = Join-Path $releaseDirectory 'DAO-Configurator-V1.00.exe'
$releaseFirmware = Join-Path $releaseDirectory 'DAO_SS001_ENTRY-V1.00.hex'

Copy-Item $builtExecutable $releaseExecutable -Force
Copy-Item $firmwareInput $releaseFirmware -Force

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
