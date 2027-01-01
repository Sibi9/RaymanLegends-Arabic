# Rayman Legends Arabic localization installer (Windows PowerShell)
# - Backs up touched game files to <GameDir>\_arabic_backup\
# - Patches the two IPK bundles (font atlas + metrics + font effects)
# - Installs Arabic loc8 (Finnish slot 16) and intro subtitles SRT
# - Forces the Arabic/Finnish language via cmdline.txt + codex.ini (if present)
# Restore: run with -Uninstall, or copy files back from _arabic_backup\
param(
    [Parameter(Mandatory = $true)][string]$GameDir,
    [switch]$Uninstall
)
$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
$files = Join-Path $root 'files'
$py = Join-Path $root 'scripts\ipk_repack.py'
$backup = Join-Path $GameDir '_arabic_backup'
New-Item -ItemType Directory -Force $backup | Out-Null

function Backup-Once($rel) {
    $src = Join-Path $GameDir $rel
    $dst = Join-Path $backup ($rel -replace '[\\/:]', '_')
    if ((Test-Path $src) -and -not (Test-Path $dst)) { Copy-Item $src $dst -Force }
}

if ($Uninstall) {
    foreach ($rel in @('Bundle_PC.ipk','persistentLoading_PC.ipk',
                       'EngineData\Localisation\localisation.loc8')) {
        $bak = Join-Path $backup ($rel -replace '[\\/:]', '_')
        if (Test-Path $bak) { Copy-Item $bak (Join-Path $GameDir $rel) -Force; Write-Host "restored $rel" }
    }
    $cl = Join-Path $GameDir 'cmdline.txt'
    if (Test-Path $cl) { Remove-Item $cl -Force; Write-Host 'removed cmdline.txt' }
    Write-Host 'Uninstall done. If codex.ini was changed, set its Language= line back manually.'
    return
}

foreach ($rel in @('Bundle_PC.ipk','persistentLoading_PC.ipk',
                   'EngineData\Localisation\localisation.loc8','codex.ini')) {
    Backup-Once $rel
}

Write-Host 'Patching persistentLoading_PC.ipk (font atlas)...'
py $py (Join-Path $GameDir 'persistentLoading_PC.ipk') `
    (Join-Path $backup 'persistentLoading_PC.patched.ipk') `
    --replace "cache/itf_cooked/pc/enginedata/misc/fonts/font02_0.tga.ckd=$(Join-Path $files 'font02_0.tga.ckd')"
Copy-Item (Join-Path $backup 'persistentLoading_PC.patched.ipk') (Join-Path $GameDir 'persistentLoading_PC.ipk') -Force

Write-Host 'Patching Bundle_PC.ipk (font metrics + effects)...'
py $py (Join-Path $GameDir 'Bundle_PC.ipk') `
    (Join-Path $backup 'Bundle_PC.patched.ipk') `
    --replace "cache/itf_cooked/pc/enginedata/misc/fonts/font02.tfn.ckd=$(Join-Path $files 'font02.tfn.ckd')" `
    --replace "cache/itf_cooked/pc/enginedata/gameconfig/fonteffectpresets.isg.ckd=$(Join-Path $files 'fonteffectpresets.isg.ckd')"
Copy-Item (Join-Path $backup 'Bundle_PC.patched.ipk') (Join-Path $GameDir 'Bundle_PC.ipk') -Force

Copy-Item (Join-Path $files 'localisation.loc8') (Join-Path $GameDir 'EngineData\Localisation\localisation.loc8') -Force
Copy-Item (Join-Path $files 'cine_gameintro.srt') (Join-Path $GameDir 'video\cine_gameintro.srt') -Force

# Force Arabic (Finnish slot 16): cmdline.txt is read by the engine at boot.
if (-not (Test-Path (Join-Path $GameDir 'cmdline.txt'))) {
    Set-Content -Path (Join-Path $GameDir 'cmdline.txt') `
        -Value 'width=1600;height=900;fullscreen=1;language=16;' -Encoding ascii -NoNewline
    Write-Host 'cmdline.txt written (language=16). Adjust width/height to your screen if needed.'
}
# CODEX crack users: its Language= drives GetCurrentGameLanguage().
$codex = Join-Path $GameDir 'codex.ini'
if (Test-Path $codex) {
    $bytes = [IO.File]::ReadAllBytes($codex)
    $text = [Text.Encoding]::GetEncoding('iso-8859-1').GetString($bytes)
    if ($text -match '(?m)^Language=\S+') {
        $text2 = [regex]::Replace($text, '(?m)^Language=\S+', 'Language=finnish')
        [IO.File]::WriteAllBytes($codex, [Text.Encoding]::GetEncoding('iso-8859-1').GetBytes($text2))
        Write-Host 'codex.ini Language set to finnish (Arabic slot).'
    }
}
Write-Host 'Done. Launch the game: menus and dialogue bubbles are Arabic; intro subtitles enabled.'
Write-Host 'Backup of originals is in _arabic_backup\ — run with -Uninstall to roll back.'
