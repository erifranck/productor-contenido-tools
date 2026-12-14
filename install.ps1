# Copy every skill's scripts into %USERPROFILE%\clip-sorter (the flat runtime folder the skills refer to).
# Keeps .venv and ~/.clip_sorter.json untouched. Usage: powershell -ExecutionPolicy Bypass -File install.ps1 [target]
param([string]$Dst = (Join-Path $env:USERPROFILE 'clip-sorter'))
$Src = Join-Path $PSScriptRoot 'skills'
New-Item -ItemType Directory -Force -Path $Dst, (Join-Path $Dst 'caption_styles'), (Join-Path $Dst 'fonts') | Out-Null
Copy-Item (Join-Path $Src 'clip-sorter\clip_sorter.py'), (Join-Path $Src 'audio-match\audio_match.py') $Dst
Copy-Item (Join-Path $Src 'clip-review\review.py'), (Join-Path $Src 'clip-review\review.html'), (Join-Path $Src 'clip-review\Revisar clips.bat') $Dst
Copy-Item (Join-Path $Src 'clip-cutter\clip_cutter.py'), (Join-Path $Src 'clip-cutter\vision.py'), (Join-Path $Src 'captions\captions.py') $Dst
New-Item -ItemType Directory -Force -Path (Join-Path $Dst 'assets') | Out-Null
Copy-Item (Join-Path $Src 'clip-cutter\assets\COMO_IMPORTAR.pdf') (Join-Path $Dst 'assets')
Copy-Item (Join-Path $Src 'captions\caption_styles\*') (Join-Path $Dst 'caption_styles') -Include *.py, README.md
Copy-Item (Join-Path $Src 'captions\fonts\*') (Join-Path $Dst 'fonts')
# example presets: never overwrite ones saved in the editor
$Presets = Join-Path $Dst 'caption_presets'
New-Item -ItemType Directory -Force -Path $Presets | Out-Null
Get-ChildItem (Join-Path $Src 'captions\caption_presets\*.json') | ForEach-Object {
  if (-not (Test-Path (Join-Path $Presets $_.Name))) { Copy-Item $_.FullName $Presets }
}
Write-Host "Installed into $Dst"
