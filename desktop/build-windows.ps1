param([string]$Python = (Join-Path $PSScriptRoot '.venv/Scripts/python.exe'))
$ErrorActionPreference = 'Stop'
$Python = (Resolve-Path -LiteralPath $Python).Path
Set-Location $PSScriptRoot
$buildArgs = @(
    '--noconfirm', '--windowed', '--name', 'BabeaTStudio'
    '--icon', (Join-Path $PSScriptRoot 'ui/brand/studio.ico')
    '--add-data', ((Join-Path $PSScriptRoot 'ui') + ':ui')
    '--add-data', ((Join-Path $PSScriptRoot 'workflow_templates') + ':workflow_templates')
    '--add-data', ((Join-Path $PSScriptRoot '../features/speaker_assets/assets/waytoagi.eiad') + ':sounds')
    '--collect-all', 'sherpa_onnx'
    '--hidden-import', 'bleak.backends.winrt.client'
    '--hidden-import', 'bleak.backends.winrt.scanner'
    '--hidden-import', 'win32com.shell.shell'
    '--collect-data', 'pypinyin'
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
Copy-Item ../LICENSES (Join-Path $bundle 'LICENSES') -Recurse -Force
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

# Optional installer: winget install JRSoftware.InnoSetup
$iscc = @("${env:ProgramFiles(x86)}/Inno Setup 6/ISCC.exe", "$env:LOCALAPPDATA/Programs/Inno Setup 6/ISCC.exe") |
    Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if ($iscc) {
    $version = & $Python -c "import re; print(re.search(r'^VERSION = .([\d.]+)', open('studio_app.py', encoding='utf-8').read(), re.M).group(1))"
    & $iscc "/DAppVersion=$version" installer.iss
    if ($LASTEXITCODE -ne 0) { throw 'Installer creation failed' }
    Get-FileHash "../build-studio/BabeaTStudio-Setup-$version.exe"
} else {
    Write-Output 'Inno Setup 6 not found: ZIP only, no installer'
}
