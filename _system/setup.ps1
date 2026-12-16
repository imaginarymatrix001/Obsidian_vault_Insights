$ErrorActionPreference='Stop'
Set-Location $PSScriptRoot
if (Test-Path -LiteralPath 'runtime/paused') {throw 'Metered network protection active. Installation blocked.'}
if (!(Test-Path runtime/venv/Scripts/python.exe)) {
    python -m venv runtime/venv
}
$py=Join-Path $PSScriptRoot 'runtime\venv\Scripts\python.exe'
& $py -m pip install -r requirements.txt
if ($LASTEXITCODE) { throw 'Dependency installation failed' }
$env:HF_HUB_DISABLE_XET='1'
$env:HF_HUB_DOWNLOAD_TIMEOUT='180'
& $py -c "from core.common import *; from huggingface_hub import snapshot_download; snapshot_download(CONFIG['models']['whisper'],cache_dir=str(RUN/'whisper'),allow_patterns=['*.json','model.bin','vocabulary.*'])"
if ($LASTEXITCODE) {throw 'Whisper download failed'}
if (!(Test-Path runtime/ollama/ollama.exe)) {
    $r=Invoke-RestMethod https://api.github.com/repos/ollama/ollama/releases/latest
    $a=$r.assets | Where-Object name -eq 'ollama-windows-amd64.zip'
    curl.exe -fsSL --retry 3 -o runtime/ollama.zip $a.browser_download_url
    if ($LASTEXITCODE -or "sha256:$((Get-FileHash runtime/ollama.zip).Hash)" -ne $a.digest) {throw 'Ollama checksum failed'}
    Expand-Archive runtime/ollama.zip runtime/ollama
}
$env:OLLAMA_NO_CLOUD='1'
$env:OLLAMA_HOST='127.0.0.1:11439'
$env:OLLAMA_MODELS=Join-Path $PSScriptRoot 'runtime\models'
$ollama=Join-Path $PSScriptRoot 'runtime\ollama\ollama.exe'
$model=& $py -c "from core.common import CONFIG;print(CONFIG['models']['llm'])"
$server=Start-Process -WindowStyle Hidden -FilePath $ollama -ArgumentList serve -PassThru
try {
    Start-Sleep 5
    if ($server.HasExited) {throw 'Could not start local model server'}
    & $ollama pull $model
    if ($LASTEXITCODE) { throw 'Ollama model installation failed' }
} finally {
    if (!$server.HasExited) { $server.Kill() }
}
& $py insights.py status
if ($LASTEXITCODE) {throw 'Initialization failed'}
& "$PSScriptRoot\schedule.ps1"
