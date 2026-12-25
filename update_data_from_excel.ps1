Add-Type -AssemblyName System.IO.Compression.FileSystem

function ToDouble([string]$val) {
    if (!$val) { return 0.0 }
    $clean = $val.Trim().Replace(',', '.')
    $num = 0.0
    if ([double]::TryParse($clean, [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$num)) {
        return $num
    }
    return 0.0
}

function ColToNum([string]$col) {
    $num = 0
    foreach ($char in $col.ToCharArray()) {
        $num = $num * 26 + ([int]$char - [int][char]'A' + 1)
    }
    return $num
}

function NumToCol([int]$num) {
    $col = ""
    while ($num -gt 0) {
        $rem = ($num - 1) % 26
        $col = [char]([int][char]'A' + $rem) + $col
        $num = [Math]::Floor(($num - 1) / 26)
    }
    return $col
}

function Get-TransfertsExchangeData {
    param([string]$projectDir)
    
    $transfertsPath = Join-Path $projectDir "uploads\TRANSFERTS.xlsx"
    if (!(Test-Path $transfertsPath)) {
        $transfertsPath = Join-Path $projectDir "TRANSFERTS.xlsx"
    }
    if (!(Test-Path $transfertsPath)) {
        return @{ avgExchangeRate = 6.0164; currentExchangeRate = 5.8823 }
    }

    $tempCopy = Join-Path $projectDir "scratch_temp_transferts.xlsx"
    try {
        Copy-Item -Path $transfertsPath -Destination $tempCopy -Force
        $zip = [System.IO.Compression.ZipFile]::OpenRead($tempCopy)

        $ssEntry = $zip.GetEntry("xl/sharedStrings.xml")
        $sharedStrings = @()
        if ($ssEntry) {
            $reader = New-Object System.IO.StreamReader($ssEntry.Open())
            $ssXml = [xml]$reader.ReadToEnd()
            $reader.Close()
            foreach ($si in $ssXml.sst.si) {
                $sharedStrings += $si.InnerText
            }
        }

        $sheetEntry = $zip.GetEntry("xl/worksheets/sheet1.xml")
        $reader = New-Object System.IO.StreamReader($sheetEntry.Open())
        $sheetXml = [xml]$reader.ReadToEnd()
        $reader.Close()
        $zip.Dispose()
        if (Test-Path $tempCopy) { Remove-Item $tempCopy -Force }

        $sheetRows = @{}
        foreach ($row in $sheetXml.worksheet.sheetData.row) {
            $rNum = [int]$row.r
            $rowDict = @{}
            foreach ($c in $row.c) {
                $colLetter = $c.r -replace '[0-9]', ''
                $val = ""
                if ($c.v) {
                    if ($c.t -eq "s") { $val = $sharedStrings[[int]$c.v] }
                    else { $val = $c.v }
                }
                $rowDict[$colLetter] = $val
            }
            $sheetRows[$rNum] = $rowDict
        }

        $avgRate = 0.0
        $currentRate = 0.0

        # Current rate in H1
        if ($sheetRows[1] -and $sheetRows[1]['H']) {
            $currentRate = [double]::Parse($sheetRows[1]['H'].Replace(',', '.'), [System.Globalization.CultureInfo]::InvariantCulture)
        }

        # Look for "Cambio medio" in column G
        foreach ($rNum in $sheetRows.Keys) {
            $rDict = $sheetRows[$rNum]
            if ($rDict['G'] -and $rDict['G'] -like "*Cambio medio*") {
                $valRow = $rNum - 1
                if ($sheetRows[$valRow] -and $sheetRows[$valRow]['G']) {
                    $avgRate = [double]::Parse($sheetRows[$valRow]['G'].Replace(',', '.'), [System.Globalization.CultureInfo]::InvariantCulture)
                }
                break
            }
        }

        # Fallback to G48 if not found by label
        if ($avgRate -eq 0.0 -and $sheetRows[48] -and $sheetRows[48]['G']) {
            $avgRate = [double]::Parse($sheetRows[48]['G'].Replace(',', '.'), [System.Globalization.CultureInfo]::InvariantCulture)
        }

        if ($avgRate -eq 0.0) { $avgRate = 6.0164 }
        if ($currentRate -eq 0.0) { $currentRate = 5.8823 }

        return @{
            avgExchangeRate = $avgRate
            currentExchangeRate = $currentRate
        }
    } catch {
        Write-Host "Error parsing TRANSFERTS: $($_.Exception.Message)"
        if (Test-Path $tempCopy) { Remove-Item $tempCopy -Force }
        return @{ avgExchangeRate = 6.0164; currentExchangeRate = 5.8823 }
    }
}

function Get-ContabilitaBankTransactions {
    param([string]$projectDir)
    
    # 1. Try Python extraction first (handles complex formulas, inline strings, openpyxl)
    $pyScript = Join-Path $projectDir "extract_contabilita.py"
    if (Test-Path $pyScript) {
        try {
            $pyOutput = & python $pyScript $projectDir 2>$null
            if ($pyOutput) {
                $pyTxs = $pyOutput | ConvertFrom-Json
                if ($pyTxs -and $pyTxs.Count -gt 0) {
                    Write-Host "Totale movimenti bancari estratti con Python: $($pyTxs.Count)"
                    return $pyTxs
                }
            }
        } catch {
            Write-Host "Python extraction non riuscita, passaggio al parser PowerShell..."
        }
    }

    # 2. PowerShell fallback parser
    $searchPaths = @(
        (Join-Path $projectDir "uploads\CONTABILITA Green Enerbras One SCSp.xlsx"),
        (Join-Path $projectDir "CONTABILITA Green Enerbras One SCSp.xlsx"),
        ([System.IO.Path]::Combine([System.Environment]::GetFolderPath('Desktop'), "CONTABILITA Green Enerbras One SCSp.xlsx")),
        ([System.IO.Path]::Combine([System.Environment]::GetFolderPath('UserProfile'), "OneDrive\Desktop\CONTABILITA Green Enerbras One SCSp.xlsx"))
    )
    
    $xlsxPath = ""
    foreach ($p in $searchPaths) {
        if (Test-Path $p) {
            $xlsxPath = $p
            break
        }
    }
    
    if (!$xlsxPath) {
        return $null
    }
    
    Write-Host "Trovato file CONTABILITA: $xlsxPath"
    $tempCopy = Join-Path $projectDir "scratch_temp_contabilita.xlsx"
    
    try {
        Copy-Item -Path $xlsxPath -Destination $tempCopy -Force
        $zip = [System.IO.Compression.ZipFile]::OpenRead($tempCopy)
        
        # 1. Read shared strings if present
        $ssEntry = $zip.GetEntry('xl/sharedStrings.xml')
        $sharedStrings = @()
        if ($ssEntry) {
            $reader = New-Object System.IO.StreamReader($ssEntry.Open())
            $sXml = [xml]$reader.ReadToEnd()
            $reader.Close()
            foreach ($si in $sXml.sst.si) {
                $sharedStrings += $si.InnerText
            }
        }
        
        # 2. Find Compte Banque worksheet
        $wbEntry = $zip.GetEntry("xl/workbook.xml")
        $reader = New-Object System.IO.StreamReader($wbEntry.Open())
        $wbXml = [xml]$reader.ReadToEnd()
        $reader.Close()
        
        $sheetObj = $wbXml.workbook.sheets.sheet | Where-Object { $_.name -like "*Compte*Banque*" -or $_.name -like "*Banque*" } | Select-Object -First 1
        if (!$sheetObj) {
            $sheetObj = $wbXml.workbook.sheets.sheet[0]
        }
        
        $rId = $sheetObj.GetAttribute("id", "http://schemas.openxmlformats.org/officeDocument/2006/relationships")
        $relsEntry = $zip.GetEntry("xl/_rels/workbook.xml.rels")
        $reader = New-Object System.IO.StreamReader($relsEntry.Open())
        $relsXml = [xml]$reader.ReadToEnd()
        $reader.Close()
        
        $rel = $relsXml.Relationships.Relationship | Where-Object { $_.Id -eq $rId }
        $target = $rel.Target
        if ($target.StartsWith("/")) { $target = $target.Substring(1) } else { $target = "xl/" + $target }
        
        $sheetEntry = $zip.GetEntry($target)
        $reader = New-Object System.IO.StreamReader($sheetEntry.Open())
        $shXml = [xml]$reader.ReadToEnd()
        $reader.Close()
        $zip.Dispose()
        if (Test-Path $tempCopy) { Remove-Item $tempCopy -Force }
        
        # 3. Parse transactions
        $transactions = @()
        
        foreach ($row in $shXml.worksheet.sheetData.row) {
            $rNum = [int]$row.r
            if ($rNum -lt 7) { continue }
            
            $rowDict = @{}
            foreach ($c in $row.c) {
                $colLetter = $c.r -replace '[0-9]', ''
                $tAttr = $c.GetAttribute("t")
                $val = ""
                
                if ($tAttr -eq "inlineStr" -or ($c.is -and $c.is.t)) {
                    $val = if ($c.is.t -is [System.Array]) { $c.is.t[0] } else { $c.is.t }
                    if (!$val -and $c.is) { $val = $c.is.InnerText }
                } elseif ($tAttr -eq "s") {
                    $vVal = if ($c.v -is [System.Array]) { $c.v[0] } else { $c.v }
                    if ($vVal) {
                        $idx = [int]$vVal
                        if ($idx -lt $sharedStrings.Count) {
                            $val = $sharedStrings[$idx]
                        }
                    }
                } else {
                    $vVal = if ($c.v -is [System.Array]) { $c.v[0] } else { $c.v }
                    if ($vVal) { $val = $vVal }
                }
                $rowDict[$colLetter] = $val
            }
            
            $rawDate = if ($rowDict.ContainsKey('C')) { $rowDict['C'] } else { "" }
            $category = if ($rowDict.ContainsKey('I') -and $rowDict['I']) { $rowDict['I'].Trim() } else { "" }
            $description = if ($rowDict.ContainsKey('J') -and $rowDict['J']) { $rowDict['J'].Trim() } else { "" }
            $partner = if ($rowDict.ContainsKey('L') -and $rowDict['L']) { $rowDict['L'].Trim() } else { "" }
            $beneficiario = if ($rowDict.ContainsKey('M') -and $rowDict['M']) { $rowDict['M'].Trim() } else { "" }
            $ordinante = if ($rowDict.ContainsKey('K') -and $rowDict['K']) { $rowDict['K'].Trim() } else { "" }
            $rawAmount = if ($rowDict.ContainsKey('Q')) { $rowDict['Q'] } else { "" }
            $rawMontant = if ($rowDict.ContainsKey('O')) { $rowDict['O'] } else { "" }
            $rawTva = if ($rowDict.ContainsKey('P')) { $rowDict['P'] } else { "" }
            $statut = if ($rowDict.ContainsKey('H')) { $rowDict['H'].Trim() } else { "" }
            
            # Partner fallback
            if (!$partner) {
                if ($beneficiario) { $partner = $beneficiario }
                elseif ($ordinante) { $partner = $ordinante }
            }
            
            # Format date
            $formattedDate = ""
            if ($rawDate) {
                $numDate = 0.0
                if ([double]::TryParse($rawDate.Replace(',', '.'), [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$numDate)) {
                    if ($numDate -gt 30000 -and $numDate -lt 60000) {
                        $dt = [DateTime]::FromOADate($numDate)
                        $formattedDate = $dt.ToString("dd/MM/yyyy")
                    }
                } else {
                    $formattedDate = $rawDate.Trim()
                }
            }
            
            # Format amount
            $numAmount = 0.0
            if ($rawAmount) {
                $cleanAmt = $rawAmount.Trim().Replace(',', '.')
                [void][double]::TryParse($cleanAmt, [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$numAmount)
            } elseif ($rawMontant) {
                $cleanM = $rawMontant.Trim().Replace(',', '.')
                $nM = 0.0
                [void][double]::TryParse($cleanM, [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$nM)
                $nT = 0.0
                if ($rawTva) {
                    $cleanT = $rawTva.Trim().Replace(',', '.')
                    [void][double]::TryParse($cleanT, [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$nT)
                }
                $numAmount = $nM + $nT
            }
            
            # Row 7 is Saldo iniziale
            if ($rNum -eq 7) {
                $category = "Saldo iniziale"
                $formattedDate = ""
                $description = ""
                $partner = ""
                $numAmount = 0.0
            } else {
                if (!$formattedDate) { continue }
                if ($statut -eq "NON") { continue }
            }
            
            $tx = [PSCustomObject]@{
                date = $formattedDate
                category = $category
                description = $description
                partner = $partner
                amount = [Math]::Round($numAmount, 4)
            }
            $transactions += $tx
        }
        
        Write-Host "Totale movimenti bancari estratti da Compte Banque: $($transactions.Count)"
        return $transactions
    } catch {
        Write-Host "Errore durante estrazione CONTABILITA: $($_.Exception.Message)"
        if (Test-Path $tempCopy) { Remove-Item $tempCopy -Force }
        return $null
    }
}

function Get-CosernInflationData {
    param([string]$projectDir)
    
    # 1. Official Historical IPCA % lookup table (IBGE)
    $knownIpca = @{
        "08/2024" = -0.02
        "09/2024" = 0.44
        "10/2024" = 0.56
        "11/2024" = 0.39
        "12/2024" = 0.52
        "01/2025" = 0.16
        "02/2025" = 1.31
        "03/2025" = 0.56
        "04/2025" = 0.43
        "05/2025" = 0.26
        "06/2025" = 0.24
        "07/2025" = 0.26
        "08/2025" = -0.11
        "09/2025" = 0.48
        "10/2025" = 0.09
        "11/2025" = 0.18
        "12/2025" = 0.33
        "01/2026" = 0.33
        "02/2026" = 0.70
        "03/2026" = 0.88
        "04/2026" = 0.67
        "05/2026" = 0.58
        "06/2026" = 0.16
        "07/2026" = 0.07
        "08/2026" = -0.32
        "09/2026" = 0.82
        "10/2026" = 0.14
    }

    # Optional: check COSERN_Prezzi_Energia_Definitivo.xlsx for any additional inflation data
    $cosernDefPaths = @(
        (Join-Path $projectDir "uploads\COSERN_Prezzi_Energia_Definitivo.xlsx"),
        (Join-Path $projectDir "COSERN_Prezzi_Energia_Definitivo.xlsx"),
        ([System.IO.Path]::Combine([System.Environment]::GetFolderPath('Desktop'), "COSERN_Prezzi_Energia_Definitivo.xlsx")),
        ([System.IO.Path]::Combine([System.Environment]::GetFolderPath('UserProfile'), "OneDrive\Desktop\COSERN_Prezzi_Energia_Definitivo.xlsx"))
    )
    $cosernDefPath = ""
    foreach ($p in $cosernDefPaths) {
        if (Test-Path $p) { $cosernDefPath = $p; break }
    }

    if ($cosernDefPath) {
        try {
            $tempDef = Join-Path $projectDir "scratch_temp_coserndef.xlsx"
            Copy-Item $cosernDefPath $tempDef -Force
            $zipDef = [System.IO.Compression.ZipFile]::OpenRead($tempDef)
            
            $ssEntryDef = $zipDef.GetEntry('xl/sharedStrings.xml')
            $sharedStringsDef = @()
            if ($ssEntryDef) {
                $rdr = New-Object System.IO.StreamReader($ssEntryDef.Open())
                $sX = [xml]$rdr.ReadToEnd()
                $rdr.Close()
                foreach ($si in $sX.sst.si) { $sharedStringsDef += $si.InnerText }
            }

            $wbEntryDef = $zipDef.GetEntry('xl/workbook.xml')
            $rdr = New-Object System.IO.StreamReader($wbEntryDef.Open())
            $wbX = [xml]$rdr.ReadToEnd()
            $rdr.Close()

            $relsEntryDef = $zipDef.GetEntry('xl/_rels/workbook.xml.rels')
            $rdr = New-Object System.IO.StreamReader($relsEntryDef.Open())
            $relsX = [xml]$rdr.ReadToEnd()
            $rdr.Close()

            $shObjDef = $wbX.workbook.sheets.sheet | Where-Object { $_.name -like '*Antigravity*' -or $_.name -like '*inflazione*' } | Select-Object -First 1
            if ($shObjDef) {
                $rIdDef = $shObjDef.GetAttribute('id', 'http://schemas.openxmlformats.org/officeDocument/2006/relationships')
                $relDef = $relsX.Relationships.Relationship | Where-Object { $_.Id -eq $rIdDef }
                $targetDef = if ($relDef.Target.StartsWith('/')) { $relDef.Target.Substring(1) } else { 'xl/' + $relDef.Target }
                $shEntryDef = $zipDef.GetEntry($targetDef)
                if ($shEntryDef) {
                    $rdr = New-Object System.IO.StreamReader($shEntryDef.Open())
                    $shXmlDef = [xml]$rdr.ReadToEnd()
                    $rdr.Close()

                    foreach ($row in $shXmlDef.worksheet.sheetData.row) {
                        $rNum = [int]$row.r
                        if ($rNum -lt 2) { continue }
                        $rDict = @{}
                        foreach ($c in $row.c) {
                            $colL = $c.r -replace '[0-9]', ''
                            $v = $c.v
                            if ($v -and $c.GetAttribute('t') -eq 's') { $v = $sharedStringsDef[[int]$v] }
                            $rDict[$colL] = $v
                        }
                        $rawD = if ($rDict.ContainsKey('A')) { $rDict['A'] } else { '' }
                        $rawI = if ($rDict.ContainsKey('C')) { $rDict['C'] } else { '' }
                        if ($rawD -and $rawI) {
                            $nD = 0.0
                            $fD = ''
                            if ([double]::TryParse($rawD.Replace(',', '.'), [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$nD)) {
                                if ($nD -gt 30000 -and $nD -lt 60000) {
                                    $dtX = [DateTime]::FromOADate($nD)
                                    $fD = $dtX.ToString('MM/yyyy')
                                }
                            }
                            $nI = 0.0
                            if ($fD -and [double]::TryParse($rawI.Replace(',', '.'), [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$nI)) {
                                $knownIpca[$fD] = [Math]::Round($nI, 2)
                            }
                        }
                    }
                }
            }
            $zipDef.Dispose()
            if (Test-Path $tempDef) { Remove-Item $tempDef -Force }
        } catch {
            Write-Host "Nota lettura COSERN Definitivo: $($_.Exception.Message)"
        }
    }

    # 1b. Automatic monthly IPCA sync from Banco Central do Brasil (IBGE SGS Series 433)
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
        $startDateStr = (Get-Date).AddYears(-5).ToString('dd/MM/yyyy', [System.Globalization.CultureInfo]::InvariantCulture)
        $endDateStr = (Get-Date).ToString('dd/MM/yyyy', [System.Globalization.CultureInfo]::InvariantCulture)
        $bcbUrl = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.433/dados?formato=json&dataInicial=$startDateStr&dataFinal=$endDateStr"
        $bcbItems = Invoke-RestMethod -Uri $bcbUrl -TimeoutSec 10
        $bcbCount = 0
        $latestBcbPeriod = ""
        if ($bcbItems) {
            foreach ($item in $bcbItems) {
                if ($item.data -and $null -ne $item.valor) {
                    $parts = $item.data.ToString().Trim().Split('/')
                    if ($parts.Count -eq 3) {
                        $periodKey = "$($parts[1])/$($parts[2])"
                        $valNum = 0.0
                        if ([double]::TryParse($item.valor.ToString().Trim().Replace(',', '.'), [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$valNum)) {
                            $knownIpca[$periodKey] = [Math]::Round($valNum, 2)
                            $bcbCount++
                            $latestBcbPeriod = $periodKey
                        }
                    }
                }
            }
        }
        if ($bcbCount -gt 0) {
            Write-Host "IPCA ufficiale IBGE/BCB aggiornato automaticamente online ($bcbCount mesi, ultimo: $latestBcbPeriod)."
        }
    } catch {
        Write-Host "Avviso: impossibile scaricare IPCA online da BCB (uso dati locali): $($_.Exception.Message)"
    }

    # 2. Main Tariff Source: Controle_GD_TriStarOne.xlsx -> Foglio Preco (R$ x KWh) -> Colonna B (FATURA COSERN)
    $triStarSearchPaths = @(
        (Join-Path $projectDir "Controle_GD_TriStarOne.xlsx"),
        (Join-Path $projectDir "uploads\Controle_GD_TriStarOne.xlsx"),
        ([System.IO.Path]::Combine([System.Environment]::GetFolderPath('Desktop'), "Controle_GD_TriStarOne.xlsx")),
        ([System.IO.Path]::Combine([System.Environment]::GetFolderPath('UserProfile'), "OneDrive\Desktop\Controle_GD_TriStarOne.xlsx")),
        $cosernDefPath
    )

    $triStarPath = ""
    foreach ($p in $triStarSearchPaths) {
        if ($p -and (Test-Path $p)) {
            $triStarPath = $p
            break
        }
    }

    if (!$triStarPath) {
        Write-Host "File Controle_GD_TriStarOne.xlsx non trovato per estrazione tariffe Cosern."
        return $null
    }

    Write-Host "Lettura tariffe Cosern da file: $triStarPath"
    $tempCopy = Join-Path $projectDir "scratch_temp_cosern_tri.xlsx"
    try {
        Copy-Item $triStarPath $tempCopy -Force
        $zip = [System.IO.Compression.ZipFile]::OpenRead($tempCopy)

        $ssEntry = $zip.GetEntry('xl/sharedStrings.xml')
        $sharedStrings = @()
        if ($ssEntry) {
            $reader = New-Object System.IO.StreamReader($ssEntry.Open())
            $sXml = [xml]$reader.ReadToEnd()
            $reader.Close()
            foreach ($si in $sXml.sst.si) {
                $sharedStrings += $si.InnerText
            }
        }

        $wbEntry = $zip.GetEntry('xl/workbook.xml')
        $reader = New-Object System.IO.StreamReader($wbEntry.Open())
        $wbXml = [xml]$reader.ReadToEnd()
        $reader.Close()

        $relsEntry = $zip.GetEntry('xl/_rels/workbook.xml.rels')
        $reader = New-Object System.IO.StreamReader($relsEntry.Open())
        $relsXml = [xml]$reader.ReadToEnd()
        $reader.Close()

        # Target sheet: 'Preco (R$ x KWh)' or 'Antigravity'
        $sheetObj = $wbXml.workbook.sheets.sheet | Where-Object { $_.name -like '*Preco*' -or $_.name -like '*Pre*o*' } | Select-Object -First 1
        if (!$sheetObj) {
            $sheetObj = $wbXml.workbook.sheets.sheet | Where-Object { $_.name -like '*Antigravity*' } | Select-Object -First 1
        }
        if (!$sheetObj) {
            $sheetObj = $wbXml.workbook.sheets.sheet[0]
        }
        
        $rId = $sheetObj.GetAttribute('id', 'http://schemas.openxmlformats.org/officeDocument/2006/relationships')
        $rel = $relsXml.Relationships.Relationship | Where-Object { $_.Id -eq $rId }
        $target = if ($rel.Target.StartsWith('/')) { $rel.Target.Substring(1) } else { 'xl/' + $rel.Target }

        $sheetEntry = $zip.GetEntry($target)
        $reader = New-Object System.IO.StreamReader($sheetEntry.Open())
        $shXml = [xml]$reader.ReadToEnd()
        $reader.Close()
        $zip.Dispose()
        if (Test-Path $tempCopy) { Remove-Item $tempCopy -Force }

        $rows = @{}
        foreach ($row in $shXml.worksheet.sheetData.row) {
            $rNum = [int]$row.r
            $rowDict = @{}
            foreach ($c in $row.c) {
                $colLetter = $c.r -replace '[0-9]', ''
                $tAttr = $c.GetAttribute('t')
                $val = $c.v
                if ($val -and $tAttr -eq 's') { $val = $sharedStrings[[int]$val] }
                $rowDict[$colLetter] = $val
            }
            $rows[$rNum] = $rowDict
        }

        $result = @()
        $baseTariff = 0.0
        $currentInflationIndex = 100.0
        $chainBroken = $false

        $rowNums = $rows.Keys | Where-Object { $_ -ge 2 } | Sort-Object
        
        foreach ($r in $rowNums) {
            $rDict = $rows[$r]
            $rawDate = if ($rDict.ContainsKey('A')) { $rDict['A'] } else { '' }
            if (!$rawDate) { continue }
            
            $numDate = 0.0
            $formattedDate = ''
            $periodCode = ''
            if ([double]::TryParse($rawDate.Replace(',', '.'), [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$numDate)) {
                if ($numDate -gt 30000 -and $numDate -lt 60000) {
                    $dt = [DateTime]::FromOADate($numDate)
                    $formattedDate = $dt.ToString('MM/yyyy')
                    $periodCode = $dt.ToString('MMM-yy', [System.Globalization.CultureInfo]::InvariantCulture)
                }
            } else {
                $formattedDate = $rawDate.Trim()
                $periodCode = $rawDate.Trim()
            }
            if (!$formattedDate -or $formattedDate -eq 'Mês' -or $formattedDate -eq 'Mese') { continue }

            $rawTariff = if ($rDict.ContainsKey('B')) { $rDict['B'] } else { '' }
            $numTariff = 0.0
            if ($rawTariff) {
                [void][double]::TryParse($rawTariff.Trim().Replace(',', '.'), [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$numTariff)
            }

            if ($numTariff -le 0.0) { continue }

            if ($baseTariff -eq 0.0 -and $numTariff -gt 0) {
                $baseTariff = $numTariff
            }

            $tariffIndex = if ($baseTariff -gt 0 -and $numTariff -gt 0) { [Math]::Round(($numTariff / $baseTariff) * 100, 2) } else { $null }

            # Inflation IPCA lookup
            $hasInflation = $false
            $numInflation = 0.0
            if ($knownIpca.ContainsKey($formattedDate) -and $knownIpca[$formattedDate] -ne $null) {
                $numInflation = [double]$knownIpca[$formattedDate]
                $hasInflation = $true
            }

            $inflationIndex = $null
            if ($hasInflation -and (-not $chainBroken)) {
                if ($result.Count -eq 0) {
                    $currentInflationIndex = 100.0
                } else {
                    $currentInflationIndex = $currentInflationIndex * (1.0 + ($numInflation / 100.0))
                }
                $inflationIndex = [Math]::Round($currentInflationIndex, 2)
            } else {
                $chainBroken = $true
            }

            $result += [PSCustomObject]@{
                period = $formattedDate
                periodCode = $periodCode
                tariff = [Math]::Round($numTariff, 8)
                inflation = if ($hasInflation) { [Math]::Round($numInflation, 2) } else { $null }
                tariffIndex = $tariffIndex
                inflationIndex = $inflationIndex
            }
        }

        Write-Host "Dati COSERN Inflazione estratti da Controle_GD_TriStarOne (Preco R$ x KWh): $($result.Count) mesi."
        return $result
    } catch {
        Write-Host "Errore parsing Cosern Inflation: $($_.Exception.Message)"
        if (Test-Path $tempCopy) { Remove-Item $tempCopy -Force }
        return $null
    }
}

function Get-ImpiantiModulesData {
    param([string]$projectDir)
    
    $searchPaths = @(
        (Join-Path $projectDir "uploads\Impianti Tri Star.xlsx"),
        (Join-Path $projectDir "Impianti Tri Star.xlsx"),
        ([System.IO.Path]::Combine([System.Environment]::GetFolderPath('Desktop'), "Impianti Tri Star.xlsx")),
        ([System.IO.Path]::Combine([System.Environment]::GetFolderPath('UserProfile'), "OneDrive\Desktop\Impianti Tri Star.xlsx"))
    )

    $xlsxPath = ""
    foreach ($p in $searchPaths) {
        if (Test-Path $p) {
            $xlsxPath = $p
            break
        }
    }

    if (!$xlsxPath) {
        Write-Host "File Impianti Tri Star.xlsx non trovato."
        return $null
    }

    Write-Host "Trovato file Impianti Tri Star: $xlsxPath"
    $tempCopy = Join-Path $projectDir "scratch_temp_impianti.xlsx"
    try {
        Copy-Item $xlsxPath $tempCopy -Force
        $zip = [System.IO.Compression.ZipFile]::OpenRead($tempCopy)

        $ssEntry = $zip.GetEntry('xl/sharedStrings.xml')
        $sharedStrings = @()
        if ($ssEntry) {
            $reader = New-Object System.IO.StreamReader($ssEntry.Open())
            $sXml = [xml]$reader.ReadToEnd()
            $reader.Close()
            foreach ($si in $sXml.sst.si) {
                $sharedStrings += $si.InnerText
            }
        }

        $sheetEntry = $zip.GetEntry('xl/worksheets/sheet1.xml')
        $reader = New-Object System.IO.StreamReader($sheetEntry.Open())
        $shXml = [xml]$reader.ReadToEnd()
        $reader.Close()
        $zip.Dispose()
        if (Test-Path $tempCopy) { Remove-Item $tempCopy -Force }

        $sheetRows = @{}
        foreach ($row in $shXml.worksheet.sheetData.row) {
            $rNum = [int]$row.r
            $rowDict = @{}
            foreach ($c in $row.c) {
                $colLetter = $c.r -replace '[0-9]', ''
                $tAttr = $c.GetAttribute('t')
                $val = ""
                if ($c.v) {
                    $rawV = if ($c.v -is [System.Array]) { $c.v[0] } else { $c.v }
                    if ($tAttr -eq "s") {
                        $sIdx = 0
                        if ([int]::TryParse($rawV, [ref]$sIdx) -and $sIdx -lt $sharedStrings.Count) {
                            $val = $sharedStrings[$sIdx]
                        } else {
                            $val = $rawV
                        }
                    } else {
                        $val = $rawV
                    }
                }
                $rowDict[$colLetter] = [string]$val
            }
            $sheetRows[$rNum] = $rowDict
        }

        $modules = @()
        $rowNums = $sheetRows.Keys | Where-Object { $_ -ge 2 } | Sort-Object
        foreach ($r in $rowNums) {
            $rDict = $sheetRows[$r]
            $idRaw = if ($rDict.ContainsKey('A') -and $rDict['A']) { $rDict['A'].Trim() } else { '' }
            if (!$idRaw) { continue }
            $numId = 0
            if (![int]::TryParse($idRaw, [ref]$numId)) { continue }

            $impName = if ($rDict.ContainsKey('B') -and $rDict['B']) { $rDict['B'].Trim() } else { ('USINA {0:D2}' -f $numId) }
            $nome = if ($rDict.ContainsKey('C') -and $rDict['C']) { $rDict['C'].Trim() } else { '' }
            $loc = if ($rDict.ContainsKey('D') -and $rDict['D']) { $rDict['D'].Trim() } else { '' }
            $zona = if ($rDict.ContainsKey('E') -and $rDict['E']) { $rDict['E'].Trim() } else { '' }
            $lotto = if ($rDict.ContainsKey('F') -and $rDict['F']) { $rDict['F'].Trim() } else { '' }
            $superficie = if ($rDict.ContainsKey('G') -and $rDict['G']) { $rDict['G'].Trim() } else { '' }

            $invRaw = if ($rDict.ContainsKey('H') -and $rDict['H']) { $rDict['H'].Trim() } else { '0' }
            $numInv = 0.0
            if ($invRaw) {
                [void][double]::TryParse($invRaw.Replace(',', '.'), [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$numInv)
            }

            $stato = if ($rDict.ContainsKey('J') -and $rDict['J']) { $rDict['J'].Trim() } else { '' }
            $gruppo = if ($rDict.ContainsKey('K') -and $rDict['K']) { $rDict['K'].Trim() } else { '' }
            $contratto = if ($rDict.ContainsKey('L') -and $rDict['L']) { $rDict['L'].Trim() } else { '' }
            $locatore = if ($rDict.ContainsKey('M') -and $rDict['M']) { $rDict['M'].Trim() } else { '' }
            
            $affitto = if ($rDict.ContainsKey('P') -and $rDict['P']) { $rDict['P'].Trim() } else { '' }
            $autCosern = if ($rDict.ContainsKey('Q') -and $rDict['Q']) { $rDict['Q'].Trim() } else { '' }
            
            $rawDate = if ($rDict.ContainsKey('R') -and $rDict['R']) { $rDict['R'].Trim() } else { '' }
            $formattedDate = ''
            if ($rawDate) {
                $numDate = 0.0
                if ([double]::TryParse($rawDate.Replace(',', '.'), [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$numDate)) {
                    if ($numDate -gt 30000 -and $numDate -lt 60000) {
                        $dt = [DateTime]::FromOADate($numDate)
                        $formattedDate = $dt.ToString('dd/MM/yyyy')
                    }
                } else {
                    $formattedDate = $rawDate
                }
            }

            $cliente = if ($rDict.ContainsKey('S') -and $rDict['S']) { $rDict['S'].Trim() } else { '' }
            $locatario = if ($rDict.ContainsKey('T') -and $rDict['T']) { $rDict['T'].Trim() } else { '' }
            $internet = if ($rDict.ContainsKey('U') -and $rDict['U']) { $rDict['U'].Trim() } else { '' }
            $empresa = if ($rDict.ContainsKey('V') -and $rDict['V']) { $rDict['V'].Trim() } else { '' }
            $nomeUsinaTalita = if ($rDict.ContainsKey('W') -and $rDict['W']) { $rDict['W'].Trim() } else { '' }
            $codiceImpianto = if ($rDict.ContainsKey('X') -and $rDict['X']) { $rDict['X'].Trim() } else { '' }
            $codiceIniettore = if ($rDict.ContainsKey('Y') -and $rDict['Y']) { $rDict['Y'].Trim() } else { '' }
            $potenza = if ($rDict.ContainsKey('Z') -and $rDict['Z']) { $rDict['Z'].Trim() } else { '' }
            $nrAutCosern = if ($rDict.ContainsKey('AA') -and $rDict['AA']) { $rDict['AA'].Trim() } else { '' }
            $materialPlacas = if ($rDict.ContainsKey('AB') -and $rDict['AB']) { $rDict['AB'].Trim() } else { '' }
            $materialInversores = if ($rDict.ContainsKey('AC') -and $rDict['AC']) { $rDict['AC'].Trim() } else { '' }

            # Coordinates mapping
            $lat = -5.915
            $lng = -35.255
            if ($nome -like '*CIDADE BELA*' -or $loc -like '*CIDADE BELA*') {
                $lat = -6.042
                $lng = -35.232
            } elseif ($nome -like '*CAMINHO DOS VENTOS*' -or $loc -like '*CAMINHO DOS VENTOS*') {
                $lat = -5.352
                $lng = -36.002
            }

            $mod = [PSCustomObject]@{
                impianto = $impName
                nome = $nome
                localizzazione = $loc
                zona = $zona
                lotto = $lotto
                superficie = $superficie
                investimento = [Math]::Round($numInv, 2)
                stato = $stato
                gruppo = $gruppo
                contratto = $contratto
                locatore = $locatore
                affitto = $affitto
                internet = $internet
                autorizzazioneCosern = $autCosern
                dataAutorizzazione = $formattedDate
                cliente = $cliente
                locatario = $locatario
                empresa = $empresa
                nomeUsinaTalita = $nomeUsinaTalita
                codiceImpianto = $codiceImpianto
                codiceIniettore = $codiceIniettore
                potenza = $potenza
                nrAutCosern = $nrAutCosern
                materialPlacas = $materialPlacas
                materialInversores = $materialInversores
                lat = $lat
                lng = $lng
            }
            $modules += $mod
        }

        Write-Host "Impianti estratti: $($modules.Count) moduli."
        return $modules
    } catch {
        Write-Host "Errore estrazione Impianti: $($_.Exception.Message)"
        if (Test-Path $tempCopy) { Remove-Item $tempCopy -Force }
        return $null
    }
}

function Update-GreenEnerbrasData {
    $projectDir = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
    Write-Host "Cartella Progetto: $projectDir"

    $searchPaths = @(
        (Join-Path $projectDir "uploads\Controle_GD_TriStarOne.xlsx"),
        (Join-Path $projectDir "Controle_GD_TriStarOne.xlsx"),
        ([System.IO.Path]::Combine([System.Environment]::GetFolderPath('Desktop'), "Controle_GD_TriStarOne.xlsx")),
        ([System.IO.Path]::Combine([System.Environment]::GetFolderPath('UserProfile'), "OneDrive\Desktop\Controle_GD_TriStarOne.xlsx"))
    )

    $xlsxPath = ""
    foreach ($p in $searchPaths) {
        if (Test-Path $p) {
            $xlsxPath = $p
            break
        }
    }

    if (!$xlsxPath) {
        Write-Host "File Controle_GD_TriStarOne.xlsx non trovato, mantengo produzione esistente."
    } else {
        Write-Host "Trovato file Excel Produzione: $xlsxPath"
        $localCopy = Join-Path $projectDir "Controle_GD_TriStarOne.xlsx"
        if ($xlsxPath -ne $localCopy) {
            Copy-Item -Path $xlsxPath -Destination $localCopy -Force
        }
    }

    # 1. Read existing data.js
    $dataPath = Join-Path $projectDir "data.js"
    $jsContent = Get-Content -Path $dataPath -Raw
    $idxStart = $jsContent.IndexOf('{')
    $idxEnd = $jsContent.IndexOf("`r`nwindow.")
    if ($idxEnd -eq -1) { $idxEnd = $jsContent.IndexOf("`nwindow.") }
    if ($idxEnd -eq -1) { $idxEnd = $jsContent.LastIndexOf('}') + 1 }
    $jsonStr = $jsContent.Substring($idxStart, $idxEnd - $idxStart).Trim().TrimEnd(';')
    $appData = $jsonStr | ConvertFrom-Json

    # 2. Extract Production if file exists
    if ($xlsxPath) {
        try {
            $zip = [System.IO.Compression.ZipFile]::OpenRead($xlsxPath)
            
            $ssEntry = $zip.GetEntry("xl/sharedStrings.xml")
            $sharedStrings = @()
            if ($ssEntry) {
                $reader = New-Object System.IO.StreamReader($ssEntry.Open())
                $ssXml = [xml]$reader.ReadToEnd()
                $reader.Close()
                foreach ($si in $ssXml.sst.si) {
                    $sharedStrings += $si.InnerText
                }
            }

            $wbEntry = $zip.GetEntry("xl/workbook.xml")
            $reader = New-Object System.IO.StreamReader($wbEntry.Open())
            $wbXml = [xml]$reader.ReadToEnd()
            $reader.Close()
            
            $sheetObj = $wbXml.workbook.sheets.sheet | Where-Object { $_.name -like "*Faturamento*" } | Select-Object -First 1
            if ($sheetObj) {
                $rId = $sheetObj.GetAttribute("id", "http://schemas.openxmlformats.org/officeDocument/2006/relationships")
                $relsEntry = $zip.GetEntry("xl/_rels/workbook.xml.rels")
                $reader = New-Object System.IO.StreamReader($relsEntry.Open())
                $relsXml = [xml]$reader.ReadToEnd()
                $reader.Close()
                $rel = $relsXml.Relationships.Relationship | Where-Object { $_.Id -eq $rId }
                $target = $rel.Target
                if ($target.StartsWith("/")) { $target = $target.Substring(1) } else { $target = "xl/" + $target }
                
                $wsEntry = $zip.GetEntry($target)
                $reader = New-Object System.IO.StreamReader($wsEntry.Open())
                $wsXml = [xml]$reader.ReadToEnd()
                $reader.Close()
                $zip.Dispose()

                $sheetRows = @{}
                foreach ($row in $wsXml.worksheet.sheetData.row) {
                    $rNum = [int]$row.r
                    $rowDict = @{}
                    foreach ($c in $row.c) {
                        $colLetter = $c.r -replace '[0-9]', ''
                        $val = ""
                        if ($c.v) {
                            if ($c.t -eq "s") { $val = $sharedStrings[[int]$c.v] }
                            else { $val = $c.v }
                        }
                        $rowDict[$colLetter] = $val
                    }
                    $sheetRows[$rNum] = $rowDict
                }

                $row4 = $sheetRows[4]
                $row5 = $sheetRows[5]
                $row6 = $sheetRows[6]
                
                $priceCosernCol = ""
                $priceDiscountCol = ""
                $maxColNum = 50
                for ($i = 2; $i -le $maxColNum; $i++) {
                    $colLet = NumToCol $i
                    $val6 = if ($row6.ContainsKey($colLet)) { $row6[$colLet].Trim() } else { "" }
                    if ($val6 -like "*Pre*o*R$*KWh*(-)*" -or $val6 -like "*(-) 30%*") {
                        $priceDiscountCol = $colLet
                    } elseif ($val6 -like "*Pre*o*R$*KWh*") {
                        $priceCosernCol = $colLet
                    }
                }
                
                $priceCosernColNum = if ($priceCosernCol) { ColToNum $priceCosernCol } else { 7 }
                
                $usinaCols = @()
                for ($i = 2; $i -lt $priceCosernColNum; $i++) {
                    $colLet = NumToCol $i
                    $val6 = if ($row6.ContainsKey($colLet)) { $row6[$colLet].Trim() } else { "" }
                    if ($val6 -ne "") {
                        $usinaCols += $colLet
                    }
                }
                
                $startClientColNum = if ($priceDiscountCol) { (ColToNum $priceDiscountCol) + 1 } else { 10 }
                while ($startClientColNum -le $maxColNum) {
                    $colLet = NumToCol $startClientColNum
                    $val6 = if ($row6.ContainsKey($colLet)) { $row6[$colLet].Trim() } else { "" }
                    if ($val6 -ne "") { break }
                    $startClientColNum++
                }
                
                $clientCols = @()
                for ($i = $startClientColNum; $i -le $maxColNum; $i++) {
                    $colLet = NumToCol $i
                    $val6 = if ($row6.ContainsKey($colLet)) { $row6[$colLet].Trim() } else { "" }
                    $val5 = if ($row5.ContainsKey($colLet)) { $row5[$colLet].Trim() } else { "" }
                    if ($val6 -like "*TOTAL*") { break }
                    if ($val6 -eq "" -and $val5 -eq "") { break }
                    if ($val6 -ne "") {
                        $clientCols += $colLet
                    }
                }

                $newProduction = @()
                $rowKeys = $sheetRows.Keys | Where-Object { $_ -ge 7 } | Sort-Object
                
                foreach ($r in $rowKeys) {
                    $rDict = $sheetRows[$r]
                    $compVal = if ($rDict.ContainsKey('A')) { $rDict['A'] } else { "" }
                    if (!$compVal -or $compVal -eq "0") { continue }
                    
                    $period = ""
                    $numericDate = 0.0
                    if ([double]::TryParse($compVal.Replace(',', '.'), [System.Globalization.NumberStyles]::Any, [System.Globalization.CultureInfo]::InvariantCulture, [ref]$numericDate)) {
                        if ($numericDate -gt 30000 -and $numericDate -lt 60000) {
                            $dt = [DateTime]::FromOADate($numericDate)
                            $period = $dt.ToString("MM/yyyy")
                        }
                    } else {
                        $period = $compVal.Trim()
                    }
                    if (!$period) { continue }

                    $hasData = $false
                    for ($uIdx = 0; $uIdx -lt $usinaCols.Count; $uIdx++) {
                        $uCol = $usinaCols[$uIdx]
                        $kwhRaw = if ($rDict.ContainsKey($uCol)) { $rDict[$uCol] } else { "" }
                        $kwhVal = ToDouble $kwhRaw
                        if ($kwhVal -gt 0) {
                            $hasData = $true
                            break
                        }
                    }
                    if (!$hasData) { continue }

                    for ($uIdx = 0; $uIdx -lt $usinaCols.Count; $uIdx++) {
                        $uCol = $usinaCols[$uIdx]
                        $usinaId = ($uIdx + 1).ToString()
                        $usinaName = $row6[$uCol].Trim()

                        $kwhRaw = if ($rDict.ContainsKey($uCol)) { $rDict[$uCol] } else { "0" }
                        $kwhVal = ToDouble $kwhRaw

                        $cCol = if ($uIdx -lt $clientCols.Count) { $clientCols[$uIdx] } else { "" }
                        $clientName = if ($cCol -and $row6.ContainsKey($cCol)) { $row6[$cCol].Trim() } else { $usinaName }

                        $meterVal = ""
                        if ($cCol -and $row4 -and $row4.ContainsKey($cCol) -and $row4[$cCol]) {
                            $meterVal = $row4[$cCol].ToString().Trim()
                        } elseif ($row5 -and $row5.ContainsKey($uCol) -and $row5[$uCol]) {
                            $meterVal = $row5[$uCol].ToString().Trim()
                        }

                        $plantName = switch ($meterVal) {
                            "7030102643" { "TRI007 e TRI007bis" }
                            "7031754431" { "TRI003" }
                            "7030869049" { "TRI008 e TRI008bis" }
                            "7030869065" { "TRI002 e TRI002bis" }
                            "7030869294" { "TRI001 e TRI001bis" }
                            default {
                                switch ($uCol) {
                                    "B" { "TRI007 e TRI007bis" }
                                    "C" { "TRI003" }
                                    "D" { "TRI008 e TRI008bis" }
                                    "E" { "TRI002 e TRI002bis" }
                                    "F" { "TRI001 e TRI001bis" }
                                    default { "USINA " + $usinaId.PadLeft(3, '0') }
                                }
                            }
                        }

                        $revRaw = if ($cCol -and $rDict.ContainsKey($cCol)) { $rDict[$cCol] } else { "0" }
                        $revVal = ToDouble $revRaw

                        $newProduction += [PSCustomObject]@{
                            period = $period
                            id = $usinaId
                            plant = $plantName
                            kwh = [Math]::Round($kwhVal, 2)
                            revenues = [Math]::Round($revVal, 2)
                            client = $clientName
                            meter = $meterVal
                        }
                    }
                }
                $appData.production = $newProduction
                Write-Host "Produzione aggiornata: $($newProduction.Count) record."
            }
        } catch {
            Write-Host "Errore estrazione produzione: $($_.Exception.Message)"
        }
    }

    # 3. Extract exchange rates from TRANSFERTS.xlsx
    $fxData = Get-TransfertsExchangeData -projectDir $projectDir
    if ($appData.psobject.Properties['avgExchangeRate']) {
        $appData.avgExchangeRate = $fxData.avgExchangeRate
    } else {
        $appData | Add-Member -NotePropertyName 'avgExchangeRate' -NotePropertyValue $fxData.avgExchangeRate
    }
    if ($appData.psobject.Properties['currentExchangeRate']) {
        $appData.currentExchangeRate = $fxData.currentExchangeRate
    } else {
        $appData | Add-Member -NotePropertyName 'currentExchangeRate' -NotePropertyValue $fxData.currentExchangeRate
    }
    Write-Host "Tassi di cambio estratti: Avg = $($fxData.avgExchangeRate), Current = $($fxData.currentExchangeRate)"

    # 4. Extract bank transactions from CONTABILITA Green Enerbras One SCSp.xlsx (Foglio Compte Banque)
    $bankTxs = Get-ContabilitaBankTransactions -projectDir $projectDir
    if ($bankTxs -and $bankTxs.Count -gt 0) {
        $appData.transactions = $bankTxs
        $totalCap = 0.0
        foreach ($tx in $bankTxs) {
            if ($tx.category -and ($tx.category -like "*Capital Contribution*" -or $tx.category -like "*Capital*")) {
                $totalCap += $tx.amount
            }
        }
        if ($totalCap -gt 0) {
            $appData.totalCollected = [Math]::Round($totalCap, 2)
        }
        Write-Host "Movimenti Conto Bancario aggiornati da Excel: $($bankTxs.Count) operazioni (Totale Capitale: $($appData.totalCollected) €)."
    } else {
        Write-Host "Movimenti Conto Bancario invariati (nessun nuovo file o dati non disponibili)."
    }

    # 5. Extract COSERN prices and Inflation data from COSERN_Prezzi_Energia_Definitivo.xlsx
    $cosernInfData = Get-CosernInflationData -projectDir $projectDir
    if ($cosernInfData -and $cosernInfData.Count -gt 0) {
        if ($appData.psobject.Properties['cosernInflation']) {
            $appData.cosernInflation = $cosernInfData
        } else {
            $appData | Add-Member -NotePropertyName 'cosernInflation' -NotePropertyValue $cosernInfData
        }
        Write-Host "Dati COSERN e Inflazione aggiornati: $($cosernInfData.Count) mesi."
    }

    # 6. Extract Impianti / Modules data from Impianti Tri Star.xlsx
    $modulesData = Get-ImpiantiModulesData -projectDir $projectDir
    if ($modulesData -and $modulesData.Count -gt 0) {
        if ($appData.psobject.Properties['modules']) {
            $appData.modules = $modulesData
        } else {
            $appData | Add-Member -NotePropertyName 'modules' -NotePropertyValue $modulesData
        }
        Write-Host "Dati Impianti / Moduli aggiornati da Excel: $($modulesData.Count) impianti."
    }

    $appData.lastUpdated = (Get-Date).ToString("dd/MM/yyyy HH:mm")

    # 7. Save data.js with unified color helpers
    $updatedJson = $appData | ConvertTo-Json -Depth 10
    $colorHelpers = @"

window.USINA_COLORS = ['#3b82f6', '#06b6d4', '#10b981', '#14b8a6', '#6366f1', '#0ea5e9', '#2dd4bf', '#2563eb', '#059669', '#4f46e5', '#0891b2', '#15803d'];
window.CLIENT_COLORS = ['#f59e0b', '#ec4899', '#8b5cf6', '#f97316', '#d946ef', '#ef4444', '#e11d48', '#a855f7', '#fb923c', '#f43f5e', '#c026d3', '#ea580c'];

window.getUsinaColor = function(id, index) {
    if (typeof index === 'number' && index >= 0) return window.USINA_COLORS[index % window.USINA_COLORS.length];
    const num = parseInt(id, 10);
    if (!isNaN(num) && num > 0) return window.USINA_COLORS[(num - 1) % window.USINA_COLORS.length];
    return window.USINA_COLORS[0];
};

window.getClientColor = function(client, index, allClientsList) {
    if (typeof index === 'number' && index >= 0) return window.CLIENT_COLORS[index % window.CLIENT_COLORS.length];
    if (allClientsList && Array.isArray(allClientsList)) {
        const foundIdx = allClientsList.indexOf(client);
        if (foundIdx >= 0) return window.CLIENT_COLORS[foundIdx % window.CLIENT_COLORS.length];
    }
    return window.CLIENT_COLORS[0];
};

window.getAvailableYears = function() {
    const dataYears = new Set();
    if (typeof APP_DATA !== 'undefined' && APP_DATA.production) {
        APP_DATA.production.forEach(r => {
            const y = String(r.period).split('/')[1];
            if (y && !isNaN(Number(y)) && Number(y) >= 2026) dataYears.add(Number(y));
        });
    }
    const currYear = new Date().getFullYear();
    const baseYears = [2026, 2027, 2028, Math.max(2026, currYear)];
    const allNums = [...baseYears, ...Array.from(dataYears)].filter(y => y >= 2026);
    const min = 2026;
    const max = Math.max(...allNums);
    const result = [];
    for (let yr = max; yr >= min; yr--) {
        result.push(String(yr));
    }
    return result;
};

window.getAvailableMonths = function() {
    const years = (typeof window.getAvailableYears === 'function') ? window.getAvailableYears() : ['2028', '2027', '2026'];
    const allMonths = [];
    years.forEach(y => {
        const yrNum = Number(y);
        ['12', '11', '10', '09', '08', '07', '06', '05', '04', '03', '02', '01'].forEach(m => {
            const mNum = Number(m);
            if (yrNum > 2026 || (yrNum === 2026 && mNum >= 6)) {
                allMonths.push(m + '/' + y);
            }
        });
    });
    return allMonths;
};
"@
    $newJsContent = "const APP_DATA = " + $updatedJson + ";" + "`r`n" + $colorHelpers
    [System.IO.File]::WriteAllText($dataPath, $newJsContent, [System.Text.Encoding]::UTF8)
    Write-Host "File data.js aggiornato con successo!"
}

function ConvertTo-MediaUrl([string]$relativePath) {
    $segments = $relativePath.Replace('\', '/').Split('/')
    $encoded = $segments | ForEach-Object { [System.Uri]::EscapeDataString($_) }
    return ($encoded -join '/')
}

function Update-GreenMediaData {
    $projectDir = if ($PSScriptRoot) { $PSScriptRoot } else { (Get-Location).Path }
    $mediaRoot = Join-Path $projectDir "uploads\Foto, video e musica"
    $fotoDir = Join-Path $mediaRoot "FOTO"
    $videoDir = Join-Path $mediaRoot "VIDEO"
    $musicaDir = Join-Path $mediaRoot "MUSICA"

    $knownTitles = @{
        "slide1.jpg" = "Parco Solare TriStar - Vista Impianto 1"
        "slide2.jpg" = "Parco Solare TriStar - Moduli Fotovoltaici"
        "slide3.jpg" = "Green Enerbras - Panorama Campi Solari"
    }

    $photos = @()
    $videos = @()
    $audio = @()

    # 1. Scan FOTO
    $photoExts = @('.jpg', '.jpeg', '.png', '.webp', '.gif')
    if (Test-Path $fotoDir) {
        $photoFiles = Get-ChildItem -Path $fotoDir -Recurse -File | Where-Object { $photoExts -contains $_.Extension.ToLower() } | Sort-Object FullName
        $idx = 1
        foreach ($f in $photoFiles) {
            $relFromProject = $f.FullName.Substring($projectDir.Length + 1).Replace('\', '/')
            $relFromFoto = $f.FullName.Substring($fotoDir.Length + 1)
            $parts = $relFromFoto.Split('\')
            $dossier = if ($parts.Count -gt 1) { $parts[0] } else { "Dossier App" }
            $title = if ($knownTitles.ContainsKey($f.Name.ToLower())) { $knownTitles[$f.Name.ToLower()] } else { [System.IO.Path]::GetFileNameWithoutExtension($f.Name) }
            $id = if ($f.Name.ToLower() -match '^slide(\d+)\.') { "ge_photo_" + $Matches[1] } else { "disk_photo_" + $idx }

            $photos += [PSCustomObject]@{
                id = $id
                filename = $f.Name
                title = $title
                path = $relFromProject
                url = (ConvertTo-MediaUrl $relFromProject)
                dossier = $dossier
                villa = $dossier
                size_mb = [Math]::Round($f.Length / 1MB, 2)
            }
            $idx++
        }
    }

    # Fallback to uploads/slide*.jpg if FOTO dir had none
    if ($photos.Count -eq 0) {
        $uploadsDir = Join-Path $projectDir "uploads"
        if (Test-Path $uploadsDir) {
            $fallbackSlides = Get-ChildItem -Path $uploadsDir -File | Where-Object { $_.Name -match '^slide\d+\.(jpg|jpeg|png)$' } | Sort-Object Name
            foreach ($f in $fallbackSlides) {
                $relFromProject = $f.FullName.Substring($projectDir.Length + 1).Replace('\', '/')
                $title = if ($knownTitles.ContainsKey($f.Name.ToLower())) { $knownTitles[$f.Name.ToLower()] } else { [System.IO.Path]::GetFileNameWithoutExtension($f.Name) }
                $id = if ($f.Name.ToLower() -match '^slide(\d+)\.') { "ge_photo_" + $Matches[1] } else { "disk_photo_" + ($photos.Count + 1) }
                $photos += [PSCustomObject]@{
                    id = $id
                    filename = $f.Name
                    title = $title
                    path = $relFromProject
                    url = (ConvertTo-MediaUrl $relFromProject)
                    dossier = "Dossier App"
                    villa = "Dossier App"
                    size_mb = [Math]::Round($f.Length / 1MB, 2)
                }
            }
        }
    }

    # 2. Scan VIDEO
    $videoExts = @('.mp4', '.mov', '.webm', '.m4v')
    if (Test-Path $videoDir) {
        $videoFiles = Get-ChildItem -Path $videoDir -Recurse -File | Where-Object { $videoExts -contains $_.Extension.ToLower() } | Sort-Object FullName
        $idx = 1
        foreach ($f in $videoFiles) {
            $relFromProject = $f.FullName.Substring($projectDir.Length + 1).Replace('\', '/')
            $relFromVideo = $f.FullName.Substring($videoDir.Length + 1)
            $parts = $relFromVideo.Split('\')
            $dossier = if ($parts.Count -gt 1) { $parts[0] } else { "Video Tour" }
            $videos += [PSCustomObject]@{
                id = "video_" + $idx
                filename = $f.Name
                title = [System.IO.Path]::GetFileNameWithoutExtension($f.Name)
                path = $relFromProject
                url = (ConvertTo-MediaUrl $relFromProject)
                dossier = $dossier
                villa = $dossier
                size_mb = [Math]::Round($f.Length / 1MB, 2)
            }
            $idx++
        }
    }

    # 3. Scan MUSICA
    $audioExts = @('.mp3', '.m4a', '.wav')
    if (Test-Path $musicaDir) {
        $audioFiles = Get-ChildItem -Path $musicaDir -Recurse -File | Where-Object { $audioExts -contains $_.Extension.ToLower() } | Sort-Object FullName
        $idx = 1
        foreach ($f in $audioFiles) {
            $relFromProject = $f.FullName.Substring($projectDir.Length + 1).Replace('\', '/')
            $relFromMusica = $f.FullName.Substring($musicaDir.Length + 1)
            $parts = $relFromMusica.Split('\')
            $album = if ($parts.Count -gt 1) { $parts[0] } else { "Musica Diaporama" }
            $audio += [PSCustomObject]@{
                id = "audio_" + $idx
                filename = $f.Name
                title = [System.IO.Path]::GetFileNameWithoutExtension($f.Name)
                album = $album
                path = $relFromProject
                url = (ConvertTo-MediaUrl $relFromProject)
                size_mb = [Math]::Round($f.Length / 1MB, 2)
            }
            $idx++
        }
    }

    $photosJson = if ($photos.Count -eq 1) { "[" + ($photos[0] | ConvertTo-Json -Depth 4) + "]" } elseif ($photos.Count -eq 0) { "[]" } else { ($photos | ConvertTo-Json -Depth 4) }
    $videosJson = if ($videos.Count -eq 1) { "[" + ($videos[0] | ConvertTo-Json -Depth 4) + "]" } elseif ($videos.Count -eq 0) { "[]" } else { ($videos | ConvertTo-Json -Depth 4) }
    $audioJson = if ($audio.Count -eq 1) { "[" + ($audio[0] | ConvertTo-Json -Depth 4) + "]" } elseif ($audio.Count -eq 0) { "[]" } else { ($audio | ConvertTo-Json -Depth 4) }

    $jsContent = @"
/**
 * GREEN_ENERBRAS - Media Data Catalog
 * Auto-generated from uploads/Foto, video e musica/
 */

const GREEN_MEDIA_DATA = {
    photos: $photosJson,
    videos: $videosJson,
    audio: $audioJson
};

if (typeof window !== 'undefined') {
    window.GREEN_MEDIA_DATA = GREEN_MEDIA_DATA;
}
"@

    $utf8NoBom = New-Object System.Text.UTF8Encoding($false)
    $rootMediaPath = Join-Path $projectDir "media_data.js"
    $adminMediaPath = Join-Path $projectDir "admin\media_data.js"
    [System.IO.File]::WriteAllText($rootMediaPath, $jsContent, $utf8NoBom)
    [System.IO.File]::WriteAllText($adminMediaPath, $jsContent, $utf8NoBom)
    Write-Host "Catalogo Media aggiornato: $($photos.Count) foto, $($videos.Count) video, $($audio.Count) brani."
}

Update-GreenEnerbrasData
Update-GreenMediaData