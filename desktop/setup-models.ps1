$ErrorActionPreference = 'Stop'
# Same order as recognizer.py. The environment variable LOCALAPPDATA can point
# somewhere else when this is started from a sandboxed program.
$base = if ($env:BABEAT_MODEL_DIR) { $env:BABEAT_MODEL_DIR }
    elseif ($env:BABEAT_DATA_DIR) { Join-Path $env:BABEAT_DATA_DIR 'Models' }
    else { Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'BabeaVoice/Models' }
New-Item -ItemType Directory -Path $base -Force | Out-Null
$packages = @(
    @('asr-models', 'sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2025-09-09'),
    @('asr-models', 'sherpa-onnx-x-asr-160ms-streaming-zipformer-transducer-zh-en-punct-int8-2026-06-05')
)
foreach ($package in $packages) {
    $name = $package[1]
    if (Test-Path (Join-Path $base "$name/tokens.txt")) { continue }
    $archive = Join-Path $base ($name + '.tar.bz2')
    $url = 'https://github.com/k2-fsa/sherpa-onnx/releases/download/' + $package[0] + '/' + $name + '.tar.bz2'
    Invoke-WebRequest -Uri $url -OutFile $archive
    tar -xjf $archive -C $base
    if ($LASTEXITCODE -ne 0) { throw "Extraction failed for $name" }
    Remove-Item -LiteralPath $archive
}
