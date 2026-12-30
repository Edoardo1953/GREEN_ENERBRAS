document.addEventListener('DOMContentLoaded', () => {
    if (typeof APP_DATA === 'undefined') {
        console.error("Dati non trovati. Esegui update_data.ps1 per generare data.js");
        return;
    }

    const formatCurrency = (num) => new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR', minimumFractionDigits: 2 }).format(num);
    const formatBRL = (num) => new Intl.NumberFormat('pt-BR', { style: 'currency', currency: 'BRL', minimumFractionDigits: 2 }).format(num);
    
    // Helper to normalize names for matching
    function normalizeName(name) {
        if (!name) return '';
        return name.toLowerCase()
            .replace(/[^a-z0-9]/g, ' ')
            .split(/\s+/)
            .filter(w => w && w !== 'sarl' && w !== 'luxembourg' && w !== 'scp')
            .sort()
            .join(' ');
    }

    // 1. Calculate Bank Balances, Immobilisations & Capital Contributions from Bank Transactions
    let currentBalance = 0;
    let totalExpenses = 0;
    let totalInvestments = 0;
    let totalCapitaleVersato = 0;
    const bankCapByPartner = {};
    
    if (APP_DATA.transactions && APP_DATA.transactions.length > 0) {
        APP_DATA.transactions.forEach(t => {
            currentBalance += t.amount;
            const cat = (t.category || '').toLowerCase();
            const desc = (t.description || '').toLowerCase();

            if (t.amount < 0 && cat.includes('frais')) {
                totalExpenses += Math.abs(t.amount);
            }
            if (cat.includes('immobilisat') || desc.includes('participation')) {
                totalInvestments += Math.abs(t.amount);
            }
            if (cat.includes('capital contribution') || cat.includes('capital')) {
                totalCapitaleVersato += t.amount;
                const pNorm = normalizeName(t.partner);
                if (pNorm) {
                    bankCapByPartner[pNorm] = (bankCapByPartner[pNorm] || 0) + t.amount;
                }
            }
        });
    }

    // 2. Popola KPIs
    const kpiTargetEl = document.getElementById('kpi-target');
    if (kpiTargetEl) kpiTargetEl.textContent = formatCurrency(401000);
    const kpiCollectedEl = document.getElementById('kpi-collected');
    if (kpiCollectedEl) {
        const valCapitale = totalCapitaleVersato > 0 ? totalCapitaleVersato : (APP_DATA.totalCollected || 261000);
        kpiCollectedEl.textContent = formatCurrency(valCapitale);
    }
    
    const kpiInvestmentsEl = document.getElementById('kpi-investments');
    if (kpiInvestmentsEl) {
        const valToDisplay = totalInvestments > 0 ? totalInvestments : 240000;
        kpiInvestmentsEl.textContent = formatCurrency(valToDisplay);
    }
    
    const balanceKpi = document.getElementById('kpi-balance');
    if(balanceKpi) {
        balanceKpi.textContent = formatCurrency(currentBalance);
        if(currentBalance < 0) {
            balanceKpi.classList.remove('text-green');
            balanceKpi.style.color = '#ef4444';
        }
    }
    
    const expensesKpi = document.getElementById('kpi-expenses');
    if(expensesKpi) expensesKpi.textContent = formatCurrency(totalExpenses);

    const lastUpdatedEl = document.getElementById('last-updated');
    if (lastUpdatedEl && APP_DATA.lastUpdated) {
        lastUpdatedEl.textContent = APP_DATA.lastUpdated;
    }

    // 2.1 Exchange Rate & FX Performance
    const avgExchangeRate = (APP_DATA && APP_DATA.avgExchangeRate) ? APP_DATA.avgExchangeRate : 6.0164;
    let currentExchangeRate = (APP_DATA && APP_DATA.currentExchangeRate) ? APP_DATA.currentExchangeRate : 5.8823;

    const elExchangeAvg = document.getElementById('kpi-exchange-avg');
    const elExchangeCurrent = document.getElementById('kpi-exchange-current');
    const elExchangePerf = document.getElementById('kpi-exchange-perf');

    function updateExchangeDisplay(avgRate, currRate) {
        if (elExchangeAvg) {
            elExchangeAvg.textContent = `R$ ${avgRate.toFixed(4).replace('.', ',')}`;
            elExchangeAvg.title = `Cambio medio: ${avgRate.toFixed(4).replace('.', ',')}`;
        }
        if (elExchangeCurrent) {
            elExchangeCurrent.textContent = currRate.toFixed(4).replace('.', ',');
            elExchangeCurrent.title = `Cambio attuale: ${currRate.toFixed(4).replace('.', ',')}`;
        }
        if (elExchangePerf && avgRate > 0 && currRate > 0) {
            const perfPct = ((avgRate / currRate) - 1) * 100;
            const sign = perfPct >= 0 ? '+' : '';
            elExchangePerf.textContent = `${sign}${perfPct.toFixed(2).replace('.', ',')}%`;
            if (perfPct >= 0) {
                elExchangePerf.style.color = '#10b981';
            } else {
                elExchangePerf.style.color = '#ef4444';
            }
        }
    }

    updateExchangeDisplay(avgExchangeRate, currentExchangeRate);

    async function fetchLiveEurBrlRate() {
        // 1. AwesomeAPI (Real-time live quotation from financial markets)
        try {
            const res = await fetch('https://economia.awesomeapi.com.br/last/EUR-BRL');
            if (res.ok) {
                const data = await res.json();
                if (data && data.EURBRL) {
                    const bid = parseFloat(data.EURBRL.bid);
                    const ask = parseFloat(data.EURBRL.ask);
                    const rate = (bid && ask) ? ((bid + ask) / 2) : (bid || ask);
                    if (rate && !isNaN(rate) && rate > 0) return rate;
                }
            }
        } catch (e) {
            console.warn("AwesomeAPI fallback:", e);
        }

        // 2. Frankfurter (European Central Bank reference rates)
        try {
            const res = await fetch('https://api.frankfurter.app/latest?from=EUR&to=BRL');
            if (res.ok) {
                const data = await res.json();
                if (data && data.rates && data.rates.BRL) return parseFloat(data.rates.BRL);
            }
        } catch (e) {
            console.warn("Frankfurter fallback:", e);
        }

        // 3. Open Exchange Rates
        try {
            const res = await fetch('https://open.er-api.com/v6/latest/EUR');
            if (res.ok) {
                const data = await res.json();
                if (data && data.rates && data.rates.BRL) return parseFloat(data.rates.BRL);
            }
        } catch (e) {
            console.warn("Open.er-api fallback:", e);
        }

        return currentExchangeRate;
    }

    fetchLiveEurBrlRate().then(liveRate => {
        if (liveRate && !isNaN(liveRate)) {
            currentExchangeRate = liveRate;
            updateExchangeDisplay(avgExchangeRate, currentExchangeRate);
        }
    });

    // Aggiornamento periodico ogni 60 secondi
    setInterval(() => {
        fetchLiveEurBrlRate().then(liveRate => {
            if (liveRate && !isNaN(liveRate)) {
                currentExchangeRate = liveRate;
                updateExchangeDisplay(avgExchangeRate, currentExchangeRate);
            }
        });
    }, 60000);

    // 3. Sort Partners (GP first, then LPs by detention DESC)
    let validPartners = APP_DATA.partners ? JSON.parse(JSON.stringify(APP_DATA.partners)) : [];
    
    // Sync partner paid amounts directly with bank transactions if recorded
    validPartners.forEach(p => {
        const pNorm = normalizeName(p.name);
        if (pNorm && bankCapByPartner[pNorm] !== undefined) {
            p.paid = bankCapByPartner[pNorm];
        }
    });

    // Esclude partner con quota azzerata o ceduta integralmente (detention 0 o versato 0 con cessione)
    validPartners = validPartners.filter(p => (p.detention > 0 || (p.contribution && p.contribution > 0)) && (p.paid === undefined || p.paid > 0 || p.contribution > 0));

    validPartners.sort((a, b) => {
        if (a.type === 'General Partner' && b.type !== 'General Partner') return -1;
        if (b.type === 'General Partner' && a.type !== 'General Partner') return 1;
        return b.detention - a.detention;
    });

    const baseColors = ['#10b981', '#3b82f6', '#8b5cf6', '#f59e0b', '#ec4899', '#06b6d4', '#14b8a6', '#f43f5e', '#84cc16', '#64748b', '#ef4444', '#a855f7'];

    // Helper escapeHtml
    function escapeHtml(str) {
        if (!str) return '';
        return String(str)
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');
    }

    // Helper per recuperare la residenza fiscale da AML Custom o AML Partners
    function getPartnerFiscalResidence(partnerName) {
        if (!partnerName) return 'Italia';
        
        // 1. Controlla custom storage AML (localStorage)
        try {
            const rawCustom = localStorage.getItem('green_enerbras_aml_custom_partners');
            if (rawCustom) {
                const customPartners = JSON.parse(rawCustom);
                for (const k in customPartners) {
                    if (k.toLowerCase().includes(partnerName.toLowerCase()) || partnerName.toLowerCase().includes(k.toLowerCase())) {
                        if (customPartners[k].country) return customPartners[k].country;
                    }
                }
            }
        } catch (e) {}

        // 2. Controlla registry statico AML (window.GREEN_ENERBRAS_AML_PARTNERS)
        if (typeof window.GREEN_ENERBRAS_AML_PARTNERS !== 'undefined') {
            const defaultReg = window.GREEN_ENERBRAS_AML_PARTNERS;
            for (const k in defaultReg) {
                if (k.toLowerCase().includes(partnerName.toLowerCase()) || partnerName.toLowerCase().includes(k.toLowerCase())) {
                    if (defaultReg[k].country) return defaultReg[k].country;
                }
            }
        }

        // 3. Fallback intelligente per nome
        const pLower = partnerName.toLowerCase();
        if (pLower.includes('enrico tubia') || pLower.includes('tubia enrico')) {
            return 'Hong Kong';
        }
        if (pLower.includes('new life') || pLower.includes('tubia edoardo') || pLower.includes('edoardo tubia')) {
            return 'Luxembourg';
        }
        if (pLower.includes('miguel')) {
            return 'Espagne';
        }
        if (pLower.includes('tri star')) {
            return 'Brésil';
        }
        return 'Italie';
    }

    // Helper per determinare il codice bandiera del paese
    function getCountryFlagCode(countryStr) {
        if (!countryStr) return 'it';
        const c = countryStr.toLowerCase();
        if (c.includes('hong') || c.includes('hk')) return 'hk';
        if (c.includes('lux') || c.includes('lussemb')) return 'lu';
        if (c.includes('ita') || c.includes('italy')) return 'it';
        if (c.includes('esp') || c.includes('spa') || c.includes('spag')) return 'es';
        if (c.includes('br') || c.includes('bra')) return 'br';
        if (c.includes('ch') || c.includes('sviz') || c.includes('swit') || c.includes('suis')) return 'ch';
        if (c.includes('fr') || c.includes('fran')) return 'fr';
        if (c.includes('de') || c.includes('germ') || c.includes('alle')) return 'de';
        if (c.includes('gb') || c.includes('uk') || c.includes('unit')) return 'gb';
        if (c.includes('us') || c.includes('stat') || c.includes('amer')) return 'us';
        return 'it';
    }

    function getCountryFlagHtml(countryStr) {
        const code = getCountryFlagCode(countryStr);
        return `<img src="https://flagcdn.com/w40/${code}.png" alt="${code.toUpperCase()}" style="width: 17px; height: 12px; object-fit: cover; border-radius: 2px; box-shadow: 0 1px 3px rgba(0,0,0,0.3); vertical-align: middle; display: inline-block;">`;
    }

    // 4. Popola Tabella Partner con Colori
    const tableBody = document.getElementById('partners-table-body');
    let sumContribution = 0;
    let sumPaid = 0;
    let sumDetention = 0;

    validPartners.forEach((p, index) => {
        const color = baseColors[index % baseColors.length];
        const tr = document.createElement('tr');
        const badgeClass = p.type === 'General Partner' ? 'badge-gp' : 'badge-lp';
        
        sumContribution += p.contribution;
        sumPaid += p.paid;
        sumDetention += p.detention;

        const indexStr = String(index + 1).padStart(2, '0');
        const residenceRaw = getPartnerFiscalResidence(p.name);
        const localizedResidence = (typeof getLocalizedCountry === 'function') ? getLocalizedCountry(residenceRaw) : residenceRaw;
        const resLabel = (typeof t === 'function') ? t('label_fiscal_residence', 'Residenza Fiscale') : 'Residenza Fiscale';
        const flagHtml = getCountryFlagHtml(residenceRaw);

        tr.innerHTML = `
            <td style="vertical-align: middle;"><div style="width: 16px; height: 16px; border-radius: 4px; background-color: ${color};"></div></td>
            <td>
                <div class="text-bold" style="font-size: 0.95rem;"><span style="color:var(--text-muted); margin-right: 8px;">${indexStr}</span>${escapeHtml(p.name)}</div>
                <div style="font-size: 0.75rem; color: var(--text-muted); margin-top: 0.2rem; padding-left: 1.6rem; display: flex; align-items: center; gap: 0.4rem;">
                    <i class="fa-solid fa-location-dot" style="font-size: 0.72rem; color: #10b981;"></i>
                    <span>${resLabel}: <strong style="color: var(--text-main); font-weight: 600;">${escapeHtml(localizedResidence)}</strong></span>
                    ${flagHtml}
                </div>
            </td>
            <td style="vertical-align: middle;"><span class="badge ${badgeClass}">${p.type}</span></td>
            <td class="text-bold" style="vertical-align: middle;">${p.detention.toFixed(2)}%</td>
            <td style="vertical-align: middle;">${formatCurrency(p.contribution)}</td>
            <td class="text-green" style="vertical-align: middle;">${formatCurrency(p.paid)}</td>
        `;
        tableBody.appendChild(tr);
    });

    // Add Total Row
    const trTotal = document.createElement('tr');
    trTotal.style.backgroundColor = 'rgba(255,255,255,0.05)';
    trTotal.innerHTML = `
        <td></td>
        <td class="text-bold" style="font-size: 1.1rem; color: #f8fafc !important;">TOTALE</td>
        <td></td>
        <td class="text-bold" style="font-size: 1.1rem; color: #f59e0b !important;">${Math.round(sumDetention)}%</td>
        <td class="text-bold" style="font-size: 1.1rem; color: #f8fafc !important;">${formatCurrency(sumContribution)}</td>
        <td class="text-bold text-green" style="font-size: 1.1rem; color: #10b981 !important;">${formatCurrency(sumPaid)}</td>
    `;
    
    const tableFoot = document.getElementById('partners-table-foot');
    if (tableFoot) {
        tableFoot.appendChild(trTotal);
    } else {
        tableBody.appendChild(trTotal);
    }

    // 5. Crea Grafico (Chart.js - Torta)
    let detentionChartInstance = null;
    const ctx = document.getElementById('detentionChart');

    function renderChart() {
        if (!ctx || validPartners.length === 0) return;
        
        if (detentionChartInstance) {
            detentionChartInstance.destroy();
        }

        const chartLabels = validPartners.map(p => p.name);
        const chartData = validPartners.map(p => p.detention);

        let options = {
            responsive: true,
            plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: function(context) { return ` ${context.label || ''}: ${context.raw.toFixed(2)}%`; } } },
                datalabels: {
                    color: '#fff',
                    font: { weight: 'bold' },
                    formatter: function(value, context) {
                        if (value >= 5) {
                            const num = String(context.dataIndex + 1).padStart(2, '0');
                            const name = context.chart.data.labels[context.dataIndex];
                            return `${num} - ${name}`;
                        }
                        return "";
                    }
                }
            }
        };

        detentionChartInstance = new Chart(ctx.getContext('2d'), {
            type: 'pie',
            plugins: [ChartDataLabels],
            data: {
                labels: chartLabels,
                datasets: [{
                    label: 'Detention %',
                    data: chartData,
                    backgroundColor: baseColors.slice(0, validPartners.length),
                    borderWidth: 0,
                    hoverOffset: 4
                }]
            },
            options: options
        });
    }

    if (ctx) {
        renderChart();
    }

    // Gestione Modifica ROI (In corso e A regime)
    const defaultROI = "12.5%";
    const roiConfig = (typeof window !== 'undefined' && window.ROI_CONFIG) ? window.ROI_CONFIG : null;
    const roiConfigVersion = (roiConfig && roiConfig.version) ? String(roiConfig.version) : '';
    const roiKpiCurrent = document.getElementById('kpi-roi-current');
    const roiKpiFuture = document.getElementById('kpi-roi-future');
    const editRoiCurrentBtn = document.getElementById('edit-roi-current-btn');
    const editRoiFutureBtn = document.getElementById('edit-roi-future-btn');

    function readWindowNameRoiOverrides() {
        try {
            if (window.name && window.name.startsWith('{')) {
                const nameObj = JSON.parse(window.name);
                if (nameObj && typeof nameObj === 'object' && nameObj.roiOverrides && typeof nameObj.roiOverrides === 'object') {
                    return nameObj.roiOverrides;
                }
            }
        } catch (e) {}
        return {};
    }

    function writeWindowNameRoiOverride(key, value, isOverride) {
        try {
            let nameObj = {};
            if (window.name && window.name.startsWith('{')) {
                try {
                    const parsed = JSON.parse(window.name);
                    if (parsed && typeof parsed === 'object') nameObj = parsed;
                } catch (e) {}
            }
            if (!nameObj.roiOverrides || typeof nameObj.roiOverrides !== 'object') {
                nameObj.roiOverrides = {};
            }
            nameObj.roiOverrides[key] = { value: value, override: Boolean(isOverride), version: roiConfigVersion };
            window.name = JSON.stringify(nameObj);
        } catch (e) {}
    }

    function getLocalRoiOverride(key) {
        try {
            if (localStorage.getItem(key + '_local_override') === '1' &&
                (localStorage.getItem(key + '_override_version') || '') === roiConfigVersion) {
                const val = localStorage.getItem(key);
                if (val) return val;
            }
        } catch (e) {}
        const overrides = readWindowNameRoiOverrides();
        if (overrides[key] && overrides[key].override === true &&
            (overrides[key].version || '') === roiConfigVersion && overrides[key].value) {
            return overrides[key].value;
        }
        return null;
    }

    function setLocalRoiOverride(key, value, isOverride) {
        try {
            localStorage.setItem(key, value);
            if (isOverride) {
                localStorage.setItem(key + '_local_override', '1');
                localStorage.setItem(key + '_override_version', roiConfigVersion);
            } else {
                localStorage.removeItem(key + '_local_override');
                localStorage.removeItem(key + '_override_version');
            }
        } catch (e) {}
        writeWindowNameRoiOverride(key, value, isOverride);
    }

    const roiRemoteState = {
        project_roi_current: { val: null, meta: null },
        project_roi_future: { val: null, meta: null }
    };

    function resolveRoiValue(key) {
        const localOverride = getLocalRoiOverride(key);
        if (localOverride) return localOverride;
        const remote = roiRemoteState[key] || { val: null, meta: null };
        if (remote.meta && remote.meta.value &&
            String(remote.meta.baseConfigVersion || '') === roiConfigVersion) {
            return String(remote.meta.value);
        }
        if (roiConfig && roiConfig[key]) return roiConfig[key];
        if (remote.val) return remote.val;
        let storedVal = null;
        try {
            storedVal = localStorage.getItem(key);
        } catch (e) {}
        return storedVal || defaultROI;
    }

    function renderRoiDisplay(key) {
        const el = key === 'project_roi_current' ? roiKpiCurrent : roiKpiFuture;
        if (el) el.textContent = resolveRoiValue(key);
    }

    function formatRoiValue(raw) {
        if (raw === null || raw === undefined) return null;
        const cleaned = String(raw).trim().replace(/,/g, '.').replace(/\s+/g, '');
        if (!cleaned) return null;
        const numericPart = cleaned.endsWith('%') ? cleaned.slice(0, -1) : cleaned;
        if (!/^-?\d+(\.\d+)?$/.test(numericPart)) return null;
        return `${numericPart}%`;
    }

    function showRoiToast(message, variant) {
        let toast = document.getElementById('ge-roi-toast');
        if (!toast) {
            toast = document.createElement('div');
            toast.id = 'ge-roi-toast';
            toast.style.position = 'fixed';
            toast.style.top = '30px';
            toast.style.right = '30px';
            toast.style.padding = '12px 18px';
            toast.style.borderRadius = '10px';
            toast.style.color = '#fff';
            toast.style.fontWeight = '600';
            toast.style.fontSize = '0.92rem';
            toast.style.zIndex = '999999';
            toast.style.boxShadow = '0 12px 30px rgba(0,0,0,0.45)';
            toast.style.transition = 'opacity 0.25s ease, transform 0.25s ease';
            toast.style.maxWidth = '380px';
            toast.style.lineHeight = '1.35';
            toast.style.pointerEvents = 'none';
            document.body.appendChild(toast);
        }
        if (variant === 'success') {
            toast.style.background = '#059669';
            toast.style.border = '1px solid #34d399';
        } else if (variant === 'warning') {
            toast.style.background = '#d97706';
            toast.style.border = '1px solid #fbbf24';
        } else {
            toast.style.background = '#dc2626';
            toast.style.border = '1px solid #f87171';
        }
        toast.textContent = message;
        toast.style.opacity = '1';
        toast.style.transform = 'translateY(0)';
        clearTimeout(window._geRoiToastTimeout);
        window._geRoiToastTimeout = setTimeout(() => {
            toast.style.opacity = '0';
            toast.style.transform = 'translateY(-12px)';
        }, 3500);
    }

    // Popolamento iniziale immediato
    renderRoiDisplay('project_roi_current');
    renderRoiDisplay('project_roi_future');

    if (typeof db !== 'undefined' && db) {
        ['project_roi_current', 'project_roi_future'].forEach(key => {
            db.ref('settings/' + key).on('value', snap => {
                roiRemoteState[key].val = snap.val();
                renderRoiDisplay(key);
            }, err => {
                console.warn(`Firebase ROI (${key}) read error:`, err);
            });
            db.ref('settings/project_roi_meta/' + key).on('value', snap => {
                roiRemoteState[key].meta = snap.val();
                renderRoiDisplay(key);
            }, err => {
                console.warn(`Firebase ROI meta (${key}) read error:`, err);
            });
        });
    }

    function attachInlineRoiEditor(btn, valueEl, storageKey) {
        if (!btn || !valueEl) return;
        btn.addEventListener('click', (e) => {
            e.preventDefault();
            e.stopPropagation();
            const container = btn.parentElement;
            if (!container) return;

            const existingEditor = container.querySelector('.roi-inline-editor');
            if (existingEditor) {
                const existingInput = existingEditor.querySelector('.roi-inline-input');
                if (existingInput) existingInput.focus();
                return;
            }

            const currentVal = valueEl.textContent.replace('%', '').trim();
            valueEl.style.display = 'none';
            btn.style.display = 'none';

            const editor = document.createElement('div');
            editor.className = 'roi-inline-editor';

            const input = document.createElement('input');
            input.type = 'text';
            input.className = 'roi-inline-input';
            input.setAttribute('inputmode', 'decimal');
            input.value = currentVal;

            const saveBtn = document.createElement('button');
            saveBtn.type = 'button';
            saveBtn.className = 'roi-inline-save';
            saveBtn.title = 'Salva';
            saveBtn.innerHTML = '<i class="fa-solid fa-check"></i>';

            const cancelBtn = document.createElement('button');
            cancelBtn.type = 'button';
            cancelBtn.className = 'roi-inline-cancel';
            cancelBtn.title = 'Annulla';
            cancelBtn.innerHTML = '<i class="fa-solid fa-xmark"></i>';

            editor.appendChild(input);
            editor.appendChild(saveBtn);
            editor.appendChild(cancelBtn);
            container.appendChild(editor);

            input.focus();
            input.select();

            const closeEditor = () => {
                if (editor.parentNode) editor.parentNode.removeChild(editor);
                valueEl.style.display = '';
                btn.style.display = '';
            };

            const commitEdit = () => {
                const formattedVal = formatRoiValue(input.value);
                if (!formattedVal) {
                    input.style.borderColor = '#ef4444';
                    showRoiToast("Inserisci un valore numerico valido (es. 8.5)", "error");
                    input.focus();
                    return;
                }

                setLocalRoiOverride(storageKey, formattedVal, true);
                valueEl.textContent = formattedVal;
                closeEditor();

                if (typeof db !== 'undefined' && db) {
                    const metaPayload = {
                        value: formattedVal,
                        baseConfigVersion: roiConfigVersion,
                        updatedAt: Date.now()
                    };
                    Promise.all([
                        db.ref('settings/' + storageKey).set(formattedVal),
                        db.ref('settings/project_roi_meta/' + storageKey).set(metaPayload)
                    ])
                        .then(() => {
                            roiRemoteState[storageKey].val = formattedVal;
                            roiRemoteState[storageKey].meta = metaPayload;
                            setLocalRoiOverride(storageKey, formattedVal, false);
                            renderRoiDisplay(storageKey);
                            showRoiToast("Target ROI aggiornato e sincronizzato per tutti gli utenti!", "success");
                        })
                        .catch(err => {
                            console.warn("Salvataggio ROI su Firebase non consentito, salvato localmente:", err);
                            if (valueEl) valueEl.textContent = formattedVal;
                            showRoiToast("Target ROI salvato localmente (cloud Firebase in sola lettura).", "warning");
                        });
                } else {
                    showRoiToast("Target ROI salvato localmente.", "success");
                }
            };

            saveBtn.addEventListener('click', (ev) => {
                ev.preventDefault();
                ev.stopPropagation();
                commitEdit();
            });

            cancelBtn.addEventListener('click', (ev) => {
                ev.preventDefault();
                ev.stopPropagation();
                closeEditor();
            });

            input.addEventListener('keydown', (ev) => {
                if (ev.key === 'Enter') {
                    ev.preventDefault();
                    commitEdit();
                } else if (ev.key === 'Escape') {
                    ev.preventDefault();
                    ev.stopPropagation();
                    closeEditor();
                }
            });
        });
    }

    attachInlineRoiEditor(editRoiCurrentBtn, roiKpiCurrent, 'project_roi_current');
    attachInlineRoiEditor(editRoiFutureBtn, roiKpiFuture, 'project_roi_future');
});

// ==========================================
// Schema Societario Modal Functions
// ==========================================
window.openSchemaSocietarioModal = function() {
    const modal = document.getElementById('schemaSocietarioModal');
    const iframe = document.getElementById('schema-societario-iframe');
    const newTabLink = document.getElementById('schema-societario-newtab');
    if (!modal || !iframe) return;

    // Solo l'amministratore reale autenticato (e non in User View) visualizza lo Schema completo con i dettagli;
    // tutti gli altri utenti (Partner, Visitatori, Ospiti o sessioni non admin) visualizzano lo Schema ANONIMO.
    const isRealAdmin = (typeof Auth !== 'undefined' && Auth.currentUser && Auth.currentUser.role === 'admin' && (typeof Auth.isUserView !== 'function' || !Auth.isUserView()));

    const pdfFilename = isRealAdmin ? 'Schema societario GE - Tri Star.pdf' : 'Schema societario GE - Tri Star anonimo.pdf';
    const pdfUrl = `../uploads/${encodeURI(pdfFilename)}?v=${Date.now()}`;

    iframe.src = pdfUrl;
    if (newTabLink) newTabLink.href = pdfUrl;
    modal.style.display = 'flex';
};

window.closeSchemaSocietarioModal = function() {
    const modal = document.getElementById('schemaSocietarioModal');
    const iframe = document.getElementById('schema-societario-iframe');
    if (iframe) iframe.src = '';
    if (modal) modal.style.display = 'none';
};

document.addEventListener('DOMContentLoaded', () => {
    const modal = document.getElementById('schemaSocietarioModal');
    if (modal) {
        modal.addEventListener('click', (e) => {
            if (e.target === modal) closeSchemaSocietarioModal();
        });
    }
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') closeSchemaSocietarioModal();
    });
});

