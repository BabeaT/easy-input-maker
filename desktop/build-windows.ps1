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
tar -a -cf ../build-studio/BabeaTStudio-Windows-x64.zip -C ../build-studio/dist BabeaTStudio
if ($LASTEXITCODE -ne 0) { throw 'ZIP creation failed' }
Get-FileHash ../build-studio/BabeaTStudio-Windows-x64.zip
