# Copy every skill's scripts into %USERPROFILE%\clip-sorter (the flat runtime folder the skills refer to).
# Keeps .venv and ~/.clip_sorter.json untouched. Usage: powershell -ExecutionPolicy Bypass -File install.ps1 [target]
param([string]$Dst = (Join-Path $env:USERPROFILE 'clip-sorter'))
$Src = Join-Path $PSScriptRoot 'skills'
New-Item -ItemType Directory -Force -Path $Dst, (Join-Path $Dst 'caption_styles'), (Join-Path $Dst 'fonts') | Out-Null
Copy-Item (Join-Path $Src 'clip-sorter\clip_sorter.py') $Dst
Copy-Item (Join-Path $Src 'clip-review\review.py'), (Join-Path $Src 'clip-review\review.html'), (Join-Path $Src 'clip-review\Revisar clips.bat') $Dst
Copy-Item (Join-Path $Src 'clip-cutter\clip_cutter.py'), (Join-Path $Src 'clip-cutter\guide_pdf.py'), (Join-Path $Src 'captions\captions.py') $Dst
Copy-Item (Join-Path $Src 'captions\caption_styles\*') (Join-Path $Dst 'caption_styles') -Include *.py, README.md
Copy-Item (Join-Path $Src 'captions\fonts\*') (Join-Path $Dst 'fonts')
Write-Host "Installed into $Dst"
