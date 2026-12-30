param([switch]$Check)
$ErrorActionPreference = "Stop"
$previousCheck = $env:LIVELENS_PACK_CHECK
$previousCache = $env:PYINSTALLER_CONFIG_DIR
$previousXet = $env:HF_XET_CACHE
Push-Location -LiteralPath $PSScriptRoot
try {
    $python = Join-Path $PSScriptRoot 'venv\Scripts\python.exe'
    $csc = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
    $speech = Get-ChildItem -Path "$env:WINDIR\Microsoft.NET\assembly\GAC_MSIL\System.Speech\*\System.Speech.dll" |
        Select-Object -First 1 -ExpandProperty FullName
    if (-not $speech) { throw 'Missing .NET Framework System.Speech.dll' }
    if (-not (Test-Path -LiteralPath $python)) { throw 'Create venv and install Python requirements before packaging.' }
    $flavor = if ($Check) { 'check' } else { 'release' }
    $dest = if ($Check) { 'dist\check' } else { 'dist' }
    $build = "build\$flavor"
    $env:LIVELENS_PACK_CHECK = if ($Check) { '1' } else { '0' }
    $env:PYINSTALLER_CONFIG_DIR = Join-Path $PSScriptRoot 'build\pyinstaller-cache'
    $env:HF_XET_CACHE = Join-Path $PSScriptRoot 'build\xet-cache'
    New-Item -ItemType Directory -Force -Path $build | Out-Null
    & $csc /nologo /target:exe /platform:x64 /optimize+ /codepage:65001 "/reference:$speech" "/out:$build\VoiceBridge.exe" 'src\VoiceBridge.cs'
    if ($LASTEXITCODE) { throw 'VoiceBridge compilation failed.' }
    & $python -m PyInstaller --noconfirm --workpath $build --distpath $dest 'LiveLens.spec'
    if ($LASTEXITCODE) { throw 'PyInstaller failed.' }
    $app = Join-Path $PSScriptRoot "$dest\LiveLens\LiveLens.exe"
    if (-not $Check) {
        $output = Split-Path -Parent $app
        if (Test-Path -LiteralPath 'src\models') {
            Copy-Item -LiteralPath 'src\models' -Destination $output -Recurse -Force
        }
        Copy-Item -LiteralPath 'ocrpacks' -Destination $output -Recurse -Force
        foreach ($file in 'docs','licenses','NOTICE.md','使用说明.md','第三方说明.md','界面示例.png','翻译效果.png','悬浮控制条.png','先读我.txt','译文对比.html') {
            if (Test-Path -LiteralPath $file) {
                Copy-Item -LiteralPath $file -Destination $output -Recurse -Force
            }
        }
    }
    if ($Check) {
        $process = Start-Process -FilePath $app -WindowStyle Hidden -Wait -PassThru
        Get-Content -LiteralPath "$dest\LiveLens\pack_check.log" -Encoding UTF8
        if ($process.ExitCode -ne 0) { throw "Packaged check failed ($($process.ExitCode))." }
    }
    Write-Output "Built $app"
} finally {
    $env:LIVELENS_PACK_CHECK = $previousCheck
    $env:PYINSTALLER_CONFIG_DIR = $previousCache
    $env:HF_XET_CACHE = $previousXet
    Pop-Location
}
