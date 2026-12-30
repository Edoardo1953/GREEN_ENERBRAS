$ErrorActionPreference = "Stop"
$projectDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)

$roiConfigPath = Join-Path $projectDir "roi_config.js"
$adminIndexPath = Join-Path $projectDir "admin\index.html"
$userDashPath = Join-Path $projectDir "user\dashboard.html"

$currentVal = "5.00%"
$futureVal = "19.50%"

if (Test-Path $roiConfigPath) {
    $cfgText = [System.IO.File]::ReadAllText($roiConfigPath, [System.Text.Encoding]::UTF8)
    if ($cfgText -match 'project_roi_current\s*:\s*"([^"]+)"') {
        $currentVal = $matches[1]
    }
    if ($cfgText -match 'project_roi_future\s*:\s*"([^"]+)"') {
        $futureVal = $matches[1]
    }
}

Write-Host "Valori attuali del Target ROI Annuo:" -ForegroundColor Cyan
Write-Host "  - In corso 2025/2026 : $currentVal" -ForegroundColor White
Write-Host "  - A regime           : $futureVal" -ForegroundColor White
Write-Host ""

function Read-RoiValue {
    param(
        [string]$Label,
        [string]$DefaultValue
    )
    while ($true) {
        $raw = Read-Host "Nuovo ROI '$Label' [invio per mantenere $DefaultValue]"
        if ([string]::IsNullOrWhiteSpace($raw)) {
            return $DefaultValue
        }
        $cleaned = $raw.Trim().Replace(',', '.') -replace '\s+', ''
        $numericPart = if ($cleaned.EndsWith('%')) { $cleaned.Substring(0, $cleaned.Length - 1) } else { $cleaned }
        if ($numericPart -match '^-?\d+(\.\d+)?$') {
            return "$numericPart%"
        }
        Write-Host "Valore non valido. Inserisci un numero (es. 5.00 oppure 19,5)." -ForegroundColor Red
    }
}

$newCurrent = Read-RoiValue -Label "In corso 2025/2026" -DefaultValue $currentVal
$newFuture = Read-RoiValue -Label "A regime" -DefaultValue $futureVal
$version = (Get-Date).ToString("yyyyMMddHHmmss")

Write-Host ""
Write-Host "Aggiornamento file locali in corso..." -ForegroundColor Cyan

# 1. Aggiorna roi_config.js
$newCfg = @"
// Configurazione condivisa Target ROI Annuo (visibile a tutti gli utenti su tutti i dispositivi)
// Puoi aggiornare questi valori automaticamente con "2 - AGGIORNA TARGET ROI.bat"
// oppure direttamente dalla matita in vista Admin (se Firebase consente la scrittura).
window.ROI_CONFIG = {
    version: "$version",
    project_roi_current: "$newCurrent",
    project_roi_future: "$newFuture"
};
"@ + "`n"
[System.IO.File]::WriteAllText($roiConfigPath, $newCfg, $utf8NoBom)
Write-Host "  [OK] roi_config.js aggiornato ($newCurrent / $newFuture, v=$version)" -ForegroundColor Green

# 2. Aggiorna admin/index.html
if (Test-Path $adminIndexPath) {
    $adminHtml = [System.IO.File]::ReadAllText($adminIndexPath, [System.Text.Encoding]::UTF8)
    $adminHtml = [regex]::Replace($adminHtml, '(<span id="kpi-roi-current"[^>]*>)[^<]*(</span>)', "`${1}$newCurrent`${2}")
    $adminHtml = [regex]::Replace($adminHtml, '(<span id="kpi-roi-future"[^>]*>)[^<]*(</span>)', "`${1}$newFuture`${2}")
    $adminHtml = [regex]::Replace($adminHtml, 'roi_config\.js\?v=[0-9A-Za-z_-]+', "roi_config.js?v=$version")
    [System.IO.File]::WriteAllText($adminIndexPath, $adminHtml, $utf8NoBom)
    Write-Host "  [OK] admin/index.html aggiornato" -ForegroundColor Green
}

# 3. Aggiorna user/dashboard.html
if (Test-Path $userDashPath) {
    $userHtml = [System.IO.File]::ReadAllText($userDashPath, [System.Text.Encoding]::UTF8)
    $userHtml = [regex]::Replace($userHtml, '(<span id="kpi-roi-user-current"[^>]*>)[^<]*(</span>)', "`${1}$newCurrent`${2}")
    $userHtml = [regex]::Replace($userHtml, '(<span id="kpi-roi-user-future"[^>]*>)[^<]*(</span>)', "`${1}$newFuture`${2}")
    $userHtml = [regex]::Replace($userHtml, 'roi_config\.js\?v=[0-9A-Za-z_-]+', "roi_config.js?v=$version")
    [System.IO.File]::WriteAllText($userDashPath, $userHtml, $utf8NoBom)
    Write-Host "  [OK] user/dashboard.html aggiornato" -ForegroundColor Green
}

# 4. Tentativo di sincronizzazione opzionale su Firebase RTDB
$firebaseBase = "https://green-enerbras-default-rtdb.europe-west1.firebasedatabase.app/settings"
$nowMs = [DateTimeOffset]::UtcNow.ToUnixTimeMilliseconds()
try {
    $curJson = ($newCurrent | ConvertTo-Json -Compress)
    $futJson = ($newFuture | ConvertTo-Json -Compress)
    $metaJson = (@{
        project_roi_current = @{ value = $newCurrent; baseConfigVersion = $version; updatedAt = $nowMs }
        project_roi_future  = @{ value = $newFuture; baseConfigVersion = $version; updatedAt = $nowMs }
    } | ConvertTo-Json -Depth 4 -Compress)

    Invoke-RestMethod -Method Put -Uri "$firebaseBase/project_roi_current.json" -ContentType "application/json" -Body $curJson -TimeoutSec 5 | Out-Null
    Invoke-RestMethod -Method Put -Uri "$firebaseBase/project_roi_future.json" -ContentType "application/json" -Body $futJson -TimeoutSec 5 | Out-Null
    Invoke-RestMethod -Method Put -Uri "$firebaseBase/project_roi_meta.json" -ContentType "application/json" -Body $metaJson -TimeoutSec 5 | Out-Null
    Write-Host "  [OK] Sincronizzato anche su Firebase Realtime Database." -ForegroundColor Green
} catch {
    Write-Host "  [INFO] Firebase in sola lettura (normale se non hai ancora aggiornato le regole). I file locali restano comunque aggiornati." -ForegroundColor Yellow
}

# 5. Pubblicazione automatica opzionale su GitHub (solo i 3 file ROI)
Write-Host ""
$publish = Read-Host "Vuoi pubblicare subito online su GitHub? (S/N) [S]"
if ([string]::IsNullOrWhiteSpace($publish) -or $publish -match '^[SsYy]$') {
    try {
        Push-Location $projectDir
        git add -- roi_config.js admin/index.html user/dashboard.html
        git diff --cached --quiet
        if ($LASTEXITCODE -ne 0) {
            git commit -m "Aggiorna Target ROI: $newCurrent / $newFuture"
            if ($LASTEXITCODE -eq 0) {
                git push
                if ($LASTEXITCODE -eq 0) {
                    Write-Host ""
                    Write-Host "Pubblicazione su GitHub completata con successo!" -ForegroundColor Green
                } else {
                    Write-Host ""
                    Write-Host "Errore durante git push. Verifica la connessione o le credenziali GitHub." -ForegroundColor Red
                }
            } else {
                Write-Host ""
                Write-Host "Errore durante git commit." -ForegroundColor Red
            }
        } else {
            Write-Host "Nessuna modifica da pubblicare su GitHub." -ForegroundColor Yellow
        }
    } catch {
        Write-Host "Errore durante la pubblicazione su GitHub: $($_.Exception.Message)" -ForegroundColor Red
    } finally {
        Pop-Location
    }
} else {
    Write-Host "Pubblicazione saltata. I file locali sono stati comunque aggiornati." -ForegroundColor Yellow
}
