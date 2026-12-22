$ErrorActionPreference = 'Stop'
# Downloads the open-source fonts used by the BLACKBOOK UI into ui/fonts.
# All fonts are SIL OFL 1.1 or Apache 2.0. They are not committed to the repo.
Set-Location $PSScriptRoot
$dir = Join-Path $PSScriptRoot 'ui/fonts'
New-Item -ItemType Directory -Path $dir -Force | Out-Null
$g = 'https://cdn.jsdelivr.net/gh/google/fonts@main'
$fonts = @(
    @("$g/ofl/anton/Anton-Regular.ttf", 'Anton-Regular.ttf'),
    @("$g/apache/permanentmarker/PermanentMarker-Regular.ttf", 'PermanentMarker-Regular.ttf'),
    @("$g/ofl/zcoolqingkehuangyou/ZCOOLQingKeHuangYou-Regular.ttf", 'ZCOOLQingKeHuangYou-Regular.ttf'),
    @("$g/ofl/rubikspraypaint/RubikSprayPaint-Regular.ttf", 'RubikSprayPaint-Regular.ttf'),
    @("$g/ofl/rubikwetpaint/RubikWetPaint-Regular.ttf", 'RubikWetPaint-Regular.ttf'),
    @("$g/ofl/sedgwickavedisplay/SedgwickAveDisplay-Regular.ttf", 'SedgwickAveDisplay-Regular.ttf'),
    @("$g/ofl/zhimangxing/ZhiMangXing-Regular.ttf", 'ZhiMangXing-Regular.ttf'),
    @('https://github.com/lxgw/LxgwWenKai-Screen/releases/latest/download/LXGWWenKaiScreen.ttf', 'LXGWWenKaiScreen.ttf')
)
$ProgressPreference = 'SilentlyContinue'
foreach ($f in $fonts) {
    $out = Join-Path $dir $f[1]
    if ((Test-Path $out) -and ((Get-Item $out).Length -gt 10000)) { Write-Output "ok   $($f[1])"; continue }
    try {
        Invoke-WebRequest -Uri $f[0] -OutFile $out -UseBasicParsing
        Write-Output "got  $($f[1])"
    } catch {
        Remove-Item $out -ErrorAction SilentlyContinue
        Write-Warning "skip $($f[1]): $($_.Exception.Message)"
    }
}
Write-Output 'Fonts done. Missing fonts fall back to KaiTi / Impact.'
