$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
py -3.13 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Python 3.13 is required' }
& .venv/Scripts/python.exe -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut((Join-Path $PSScriptRoot 'BabeaT Studio.lnk'))
$shortcut.TargetPath = Join-Path $PSScriptRoot '.venv/Scripts/pythonw.exe'
$data = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'BabeaVoice'
$shortcut.Arguments = '"' + (Join-Path $PSScriptRoot 'studio_app.py') + '" --data-dir "' + $data + '"'
$shortcut.WorkingDirectory = $PSScriptRoot
$shortcut.IconLocation = (Join-Path $PSScriptRoot 'ui/brand/studio.ico') + ',0'
$shortcut.Save()
Write-Output 'Next: run setup-models.ps1 and setup-fonts.ps1, then double-click BabeaT Studio.lnk'
