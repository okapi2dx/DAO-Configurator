$ErrorActionPreference = 'Stop'

$appRoot = Split-Path $PSScriptRoot
$output = New-Item -ItemType Directory -Force (Join-Path $appRoot 'build/webview2')
$stage = New-Item -ItemType Directory (Join-Path $output ('build-' + [guid]::NewGuid().ToString('N')))
$sdkVersion = '1.0.4370.26'
$sdkHash = '1C0DACAC84B70109B3FD42F90C53A0BA942ABC3A87590D7A4E0CCD86E4A06CF4'
$sdkFile = Join-Path $output "webview2-$sdkVersion.zip"
if (!(Test-Path -LiteralPath $sdkFile)) {
    $download = Join-Path $stage 'download.zip'
    Invoke-WebRequest "https://api.nuget.org/v3-flatcontainer/microsoft.web.webview2/$sdkVersion/microsoft.web.webview2.$sdkVersion.nupkg" -OutFile $download
    if ((Get-FileHash -LiteralPath $download).Hash -ne $sdkHash) { throw 'WebView2 SDK checksum mismatch.' }
    Move-Item -LiteralPath $download -Destination $sdkFile
}
if ((Get-FileHash -LiteralPath $sdkFile).Hash -ne $sdkHash) { throw 'WebView2 SDK checksum mismatch.' }

npm --prefix (Join-Path $appRoot 'desktop') run version:check
if ($LASTEXITCODE -ne 0) { throw 'Version check failed.' }
npm --prefix (Join-Path $appRoot 'desktop') run build:ui
if ($LASTEXITCODE -ne 0) { throw 'UI build failed.' }

$version = (Get-Content -LiteralPath (Join-Path $appRoot 'VERSION') -Raw).Trim()
$payload = New-Item -ItemType Directory (Join-Path $stage 'payload')
Expand-Archive -LiteralPath $sdkFile -DestinationPath (Join-Path $stage 'sdk')
Copy-Item -LiteralPath (Join-Path $appRoot 'dao-config/build') -Destination (Join-Path $payload 'ui') -Recurse
Copy-Item -LiteralPath (Join-Path $appRoot 'desktop/ss001-deadzone.ps1') -Destination $payload
Copy-Item -LiteralPath (Join-Path $appRoot 'LICENSE') -Destination (Join-Path $payload 'DAO-LICENSE.txt')
Copy-Item -LiteralPath "$stage/sdk/LICENSE.txt","$stage/sdk/NOTICE.txt" -Destination $payload
Copy-Item -LiteralPath "$stage/sdk/lib/net462/Microsoft.Web.WebView2.Core.dll","$stage/sdk/lib/net462/Microsoft.Web.WebView2.WinForms.dll","$stage/sdk/runtimes/win-x64/native/WebView2Loader.dll" -Destination $payload
$bridge = (Get-Content -LiteralPath (Join-Path $PSScriptRoot 'bridge.js') -Raw).Replace('__DAO_VERSION__', $version.Substring(1))
Set-Content -LiteralPath (Join-Path $payload 'bridge.js') -Value $bridge -Encoding utf8NoBOM
Get-ChildItem -LiteralPath $PSScriptRoot -Filter '*.cs' | Copy-Item -Destination $stage
Compress-Archive -Path "$payload/*" -DestinationPath "$stage/payload.zip"

$artifact = "DAO-Configurator-WebView2-$version.exe"
Push-Location $stage
try {
    $compiler = Join-Path $env:WINDIR 'Microsoft.NET/Framework64/v4.0.30319/csc.exe'
    $references = '/r:payload/Microsoft.Web.WebView2.Core.dll', '/r:payload/Microsoft.Web.WebView2.WinForms.dll',
        '/r:System.Web.Extensions.dll', '/r:System.IO.Compression.dll', '/r:System.IO.Compression.FileSystem.dll'
    & $compiler /nologo /codepage:65001 /target:winexe /platform:x64 /optimize+ "/out:$artifact" /resource:payload.zip,payload.zip @references *.cs
    if ($LASTEXITCODE -ne 0) { throw 'WebView2 host build failed.' }
    $file = Get-Item -LiteralPath $artifact
    if ($file.Length -ge 20000000) { throw "Portable EXE exceeds 20 MB ($($file.Length) bytes)." }
    Copy-Item -LiteralPath $file.FullName -Destination $output -Force
    Get-Item -LiteralPath (Join-Path $output $artifact) | Select-Object FullName, Length
} finally { Pop-Location }
