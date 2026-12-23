param([string]$Python = (Join-Path $PSScriptRoot '.venv/Scripts/python.exe'))
$ErrorActionPreference = 'Stop'
$Python = (Resolve-Path -LiteralPath $Python).Path
Set-Location $PSScriptRoot
$buildArgs = @(
    '--noconfirm', '--windowed', '--name', 'BabeaTStudio'
    '--icon', (Join-Path $PSScriptRoot 'ui/brand/studio.ico')
    '--add-data', ((Join-Path $PSScriptRoot 'ui') + ':ui')
    '--collect-all', 'sherpa_onnx'
    '--hidden-import', 'bleak.backends.winrt.client'
    '--hidden-import', 'bleak.backends.winrt.scanner'
    '--distpath', '../build-studio/dist', '--workpath', '../build-studio/pyinstaller'
    '--specpath', '../build-studio', (Join-Path $PSScriptRoot 'studio_app.py')
)
& $Python -m PyInstaller @buildArgs
if ($LASTEXITCODE -ne 0) { throw 'BabeaT Studio packaging failed' }
$bundle = '../build-studio/dist/BabeaTStudio'
Copy-Item README.md (Join-Path $bundle 'README.md')
Copy-Item setup-models.ps1 (Join-Path $bundle 'setup-models.ps1')
Copy-Item ../LICENSE (Join-Path $bundle 'LICENSE')
Copy-Item ../THIRD_PARTY_NOTICES.md (Join-Path $bundle 'THIRD_PARTY_NOTICES.md')
$noticeDir = Join-Path $bundle 'licenses'
New-Item -ItemType Directory -Path $noticeDir -Force | Out-Null
$packages = & $Python -c "import sysconfig; print(sysconfig.get_path('purelib'))"
foreach ($dist in Get-ChildItem -LiteralPath $packages -Directory -Filter '*.dist-info') {
    $licenses = Join-Path $dist.FullName 'licenses'
    $older = @(Get-ChildItem -LiteralPath $dist.FullName -File | Where-Object Name -Match '^(LICENSE|COPYING|NOTICE)')
    if ((Test-Path -LiteralPath $licenses) -or $older.Count) {
        $dest = Join-Path $noticeDir $dist.Name
        New-Item -ItemType Directory -Path $dest -Force | Out-Null
        if (Test-Path -LiteralPath $licenses) { Copy-Item -LiteralPath $licenses -Destination $dest -Recurse }
        foreach ($file in $older) { Copy-Item -LiteralPath $file.FullName -Destination $dest }
    }
}
tar -a -cf ../build-studio/BabeaTStudio-Windows-x64.zip -C ../build-studio/dist BabeaTStudio
if ($LASTEXITCODE -ne 0) { throw 'ZIP creation failed' }
Get-FileHash ../build-studio/BabeaTStudio-Windows-x64.zip
