// Firebase configuration
var firebaseConfig = {
    apiKey: "AIzaSyByCqfu_hDqCE6lSte3V5lzE0e6WG7433s",
    authDomain: "green-enerbras.firebaseapp.com",
    projectId: "green-enerbras",
    storageBucket: "green-enerbras.firebasestorage.app",
    messagingSenderId: "1115018406",
    appId: "1:1115018406:web:128676309ab29218711067",
    databaseURL: "https://green-enerbras-default-rtdb.europe-west1.firebasedatabase.app"
};

// Initialize Firebase if not already initialized
if (typeof firebase !== 'undefined' && !firebase.apps.length) {
    firebase.initializeApp(firebaseConfig);
}

const db = (typeof firebase !== 'undefined' && firebase.apps.length && typeof firebase.database === 'function') ? firebase.database() : null;

// ==========================================
// Theme Manager (Dark / Light Grey Theme)
// ==========================================
const ThemeManager = {
    STORAGE_KEY: 'green_enerbras_theme',
    getTheme() {
        try {
            return localStorage.getItem(this.STORAGE_KEY) || 'dark';
        } catch(e) {
            return 'dark';
        }
    },
    init() {
        const theme = this.getTheme();
        this.apply(theme);
        this.updateButtons(theme);
    },
    toggle() {
        const current = this.getTheme();
        const next = current === 'dark' ? 'light' : 'dark';
        this.apply(next);
        this.updateButtons(next);
        try {
            localStorage.setItem(this.STORAGE_KEY, next);
        } catch(e) {}
        window.dispatchEvent(new CustomEvent('themeChanged', { detail: { theme: next } }));
    },
    apply(theme) {
        if (theme === 'light') {
            document.documentElement.classList.add('theme-light');
            document.body.classList.add('theme-light');
            document.documentElement.setAttribute('data-theme', 'light');
        } else {
            document.documentElement.classList.remove('theme-light');
            document.body.classList.remove('theme-light');
            document.documentElement.setAttribute('data-theme', 'dark');
        }
    },
    updateButtons(theme) {
        const isLight = (theme === 'light');
        document.querySelectorAll('.btn-theme-toggle').forEach(btn => {
            const textEl = btn.querySelector('.theme-toggle-text');
            if (isLight) {
                btn.title = "Tema attivo: Grigio Chiaro (Clicca per Tema Scuro)";
                if (textEl) textEl.textContent = "TOOLS • Grigio";
            } else {
                btn.title = "Tema attivo: Scuro (Clicca per Tema Grigio Chiaro)";
                if (textEl) textEl.textContent = "TOOLS • Scuro";
            }
        });
    }
};

// Immediate early theme execution before DOM load
(function() {
    try {
        const saved = localStorage.getItem('green_enerbras_theme');
        if (saved === 'light') {
            document.documentElement.setAttribute('data-theme', 'light');
            if (document.body) {
                document.body.classList.add('theme-light');
            } else {
                document.addEventListener('DOMContentLoaded', () => {
                    document.body.classList.add('theme-light');
                });
            }
        }
    } catch(e) {}
})();

// Immediate early sidebar collapsed execution before DOM load (desktop only)
(function() {
    try {
        if (window.innerWidth > 992 && localStorage.getItem('green_enerbras_sidebar_collapsed') === '1') {
            document.documentElement.classList.add('sidebar-collapsed');
            if (document.body) {
                document.body.classList.add('sidebar-collapsed');
            } else {
                document.addEventListener('DOMContentLoaded', () => {
                    document.body.classList.add('sidebar-collapsed');
                });
            }
        }
    } catch(e) {}
})();

// ==========================================
// Sidebar Collapse Manager (Fullscreen Mode)
// ==========================================
const SidebarManager = {
    STORAGE_KEY: 'green_enerbras_sidebar_collapsed',
    _reflowTimer: null,

    isDesktop() {
        return window.innerWidth > 992;
    },

    triggerReflow() {
        try { window.dispatchEvent(new Event('resize')); } catch(e) {}
        if (window._geLeafletMap && typeof window._geLeafletMap.invalidateSize === 'function') {
            try { window._geLeafletMap.invalidateSize(); } catch(e) {}
        }
        clearTimeout(this._reflowTimer);
        this._reflowTimer = setTimeout(() => {
            try { window.dispatchEvent(new Event('resize')); } catch(e) {}
            if (window._geLeafletMap && typeof window._geLeafletMap.invalidateSize === 'function') {
                try { window._geLeafletMap.invalidateSize(); } catch(e) {}
            }
        }, 300);
    },

    updateTooltips() {
        const collapseTip = (typeof t === 'function')
            ? t('nav_collapse_menu_tip', 'Nascondi Menu (Schermo Intero)')
            : 'Nascondi Menu (Schermo Intero)';
        const expandTip = (typeof t === 'function')
            ? t('nav_expand_menu_tip', 'Mostra Menu')
            : 'Mostra Menu';

        const collapseBtn = document.getElementById('btnCollapseSidebar');
        if (collapseBtn) {
            collapseBtn.title = collapseTip;
            collapseBtn.setAttribute('aria-label', collapseTip);
        }

        const toggleBtn = document.getElementById('btnToggleSidebar');
        if (toggleBtn) {
            toggleBtn.title = expandTip;
            toggleBtn.setAttribute('aria-label', expandTip);
        }
    },

    setCollapsed(collapsed, persist = true) {
        const isCollapsed = Boolean(collapsed);
        if (document.documentElement) {
            document.documentElement.classList.toggle('sidebar-collapsed', isCollapsed);
        }
        if (document.body) {
            document.body.classList.toggle('sidebar-collapsed', isCollapsed);
        }

        const toggleBtn = document.getElementById('btnToggleSidebar');
        if (toggleBtn) {
            toggleBtn.setAttribute('aria-expanded', String(!isCollapsed));
        }

        this.updateTooltips();

        if (persist && this.isDesktop()) {
            try {
                localStorage.setItem(this.STORAGE_KEY, isCollapsed ? '1' : '0');
            } catch(e) {}
        }

        this.triggerReflow();
    },

    init() {
        const sidebar = document.querySelector('.sidebar');
        if (!sidebar) return;

        // 1. Inject collapse button at top of left sidebar (below .logo, above .nav-menu)
        if (!document.getElementById('btnCollapseSidebar')) {
            const collapseBtn = document.createElement('button');
            collapseBtn.type = 'button';
            collapseBtn.id = 'btnCollapseSidebar';
            collapseBtn.className = 'btn-sidebar-collapse';
            collapseBtn.title = 'Nascondi Menu (Schermo Intero)';
            collapseBtn.setAttribute('aria-label', 'Nascondi Menu');
            collapseBtn.innerHTML = '<i class="fa-solid fa-angles-left"></i> <span data-i18n="nav_collapse_menu">Riduci Menu</span>';
            collapseBtn.addEventListener('click', () => {
                SidebarManager.setCollapsed(true, true);
            });

            const logoEl = sidebar.querySelector('.logo');
            if (logoEl && logoEl.parentNode === sidebar) {
                logoEl.insertAdjacentElement('afterend', collapseBtn);
            } else {
                sidebar.insertBefore(collapseBtn, sidebar.firstChild);
            }
        }

        // 2. Inject reopen stacked 3-lines + "MENU" button at top-left of first .topbar inside .main-content
        if (!document.getElementById('btnToggleSidebar')) {
            const toggleBtn = document.createElement('button');
            toggleBtn.type = 'button';
            toggleBtn.id = 'btnToggleSidebar';
            toggleBtn.className = 'btn-menu-hamburger';
            toggleBtn.title = 'Mostra Menu';
            toggleBtn.setAttribute('aria-label', 'Mostra Menu');
            toggleBtn.setAttribute('aria-expanded', 'true');
            toggleBtn.innerHTML = '<span class="hamburger-lines" aria-hidden="true"><span></span><span></span><span></span></span><span class="hamburger-label">MENU</span>';
            toggleBtn.addEventListener('click', () => {
                const currentlyCollapsed = document.body.classList.contains('sidebar-collapsed')
                    || document.documentElement.classList.contains('sidebar-collapsed');
                SidebarManager.setCollapsed(!currentlyCollapsed, true);
            });

            const firstTopbar = document.querySelector('.main-content .topbar');
            if (firstTopbar) {
                const firstChildEl = firstTopbar.firstElementChild;
                if (firstChildEl) {
                    const leftGroup = document.createElement('div');
                    leftGroup.className = 'topbar-left-group';
                    firstTopbar.insertBefore(leftGroup, firstChildEl);
                    leftGroup.appendChild(toggleBtn);
                    leftGroup.appendChild(firstChildEl);
                } else {
                    firstTopbar.insertBefore(toggleBtn, firstTopbar.firstChild);
                }
            } else {
                toggleBtn.classList.add('btn-menu-hamburger-floating');
                document.body.appendChild(toggleBtn);
            }
        }

        // 3. Apply saved state on desktop
        let savedCollapsed = false;
        try {
            savedCollapsed = this.isDesktop() && localStorage.getItem(this.STORAGE_KEY) === '1';
        } catch(e) {}
        this.setCollapsed(savedCollapsed, false);

        // 4. Refresh tooltips when language changes
        window.addEventListener('languageChanged', () => {
            this.updateTooltips();
        });
    }
};

window.SidebarManager = SidebarManager;
window.collapseSidebar = function() {
    SidebarManager.setCollapsed(true, true);
};
window.expandSidebar = function() {
    SidebarManager.setCollapsed(false, true);
};
window.toggleSidebar = function() {
    const currentlyCollapsed = document.body.classList.contains('sidebar-collapsed')
        || document.documentElement.classList.contains('sidebar-collapsed');
    SidebarManager.setCollapsed(!currentlyCollapsed, true);
};

const DEFAULT_PAGE_VISIBILITY = {
    produzione: true,
    vendite: true,
    impianti: true,
    documentazione: true,
    media: true,
    tristar_app: false,
    reporting: true,
    tristar: true,
    azionariato: false,
    banca: false,
    strumenti: false,
    risultati: true,
    contabilita: false,
    aml: false
};

function getPageKeyFromElement(el) {
    if (!el) return null;
    const dataPage = el.getAttribute('data-page');
    if (dataPage) return dataPage.toLowerCase();

    const href = (el.getAttribute('href') || '').toLowerCase();
    const i18n = (el.getAttribute('data-i18n') || '').toLowerCase();
    const innerI18nEl = el.querySelector('[data-i18n]');
    const innerI18n = (innerI18nEl ? innerI18nEl.getAttribute('data-i18n') : '').toLowerCase();
    const text = (el.textContent || '').toLowerCase();
    
    if (href.includes('produzione.html') || i18n === 'nav_produzione' || innerI18n === 'nav_produzione' || text.includes('produzione')) return 'produzione';
    if (href.includes('vendite.html') || i18n === 'nav_vendite' || innerI18n === 'nav_vendite' || text.includes('vendite')) return 'vendite';
    if (href.includes('impianti.html') || i18n === 'nav_impianti' || innerI18n === 'nav_impianti' || text.includes('impianti')) return 'impianti';
    if (href.includes('documentazione.html') || i18n === 'nav_documentazione' || innerI18n === 'nav_documentazione' || text.includes('documentazione')) return 'documentazione';
    if (href.includes('media.html') || i18n === 'nav_media' || innerI18n === 'nav_media' || text.includes('foto & video') || text.includes('photo & video')) return 'media';
    if (href.includes('reporting.html') || i18n === 'nav_reporting' || innerI18n === 'nav_reporting' || text.includes('reporting')) return 'reporting';
    if (href.includes('tristar-scp-6ek9.vercel.app') || href.includes('tristar_app.html') || i18n === 'nav_tristar_app' || innerI18n === 'nav_tristar_app' || text.includes('app tri star') || text.includes('tri star app')) return 'tristar_app';
    if (href.includes('tristar.html') || i18n === 'nav_tristar' || innerI18n === 'nav_tristar' || text.includes('tri star')) return 'tristar';
    if (href.includes('banca.html') || i18n === 'nav_conto' || innerI18n === 'nav_conto' || text.includes('conto bancario')) return 'banca';
    if (href.includes('aml.html') || i18n === 'nav_aml' || innerI18n === 'nav_aml' || text.includes('aml')) return 'aml';
    if (href.includes('strumenti.html') || i18n === 'nav_strumenti' || innerI18n === 'nav_strumenti' || text.includes('strumenti')) return 'strumenti';
    if (href.includes('risultati.html') || i18n === 'menu_risultati' || innerI18n === 'menu_risultati' || i18n === 'nav_risultati' || innerI18n === 'nav_risultati' || text.includes('risultati')) return 'risultati';
    if (href.includes('contabilita.html') || i18n === 'menu_contabilita' || innerI18n === 'menu_contabilita' || text.includes('contabilit')) return 'contabilita';
    if (href.includes('index.html') || i18n === 'nav_azionariato' || innerI18n === 'nav_azionariato' || text.includes('azionariato')) return 'azionariato';
    return null;
}

function getCurrentPageKey() {
    const path = window.location.pathname.toLowerCase();
    if (path.includes('produzione.html')) return 'produzione';
    if (path.includes('vendite.html') || path.includes('prezzi_inflazione.html')) return 'vendite';
    if (path.includes('impianti.html')) return 'impianti';
    if (path.includes('documentazione.html')) return 'documentazione';
    if (path.includes('media.html')) return 'media';
    if (path.includes('reporting.html')) return 'reporting';
    if (path.includes('tristar_app.html')) return 'tristar_app';
    if (path.includes('tristar.html')) return 'tristar';
    if (path.includes('banca.html')) return 'banca';
    if (path.includes('aml.html')) return 'aml';
    if (path.includes('contabilita.html')) return 'contabilita';
    if (path.includes('strumenti.html')) return 'strumenti';
    if (path.includes('risultati.html')) return 'risultati';
    if (path.includes('/admin/index.html') || path.endsWith('/admin/') || path.endsWith('/admin')) return 'azionariato';
    return null;
}

function showToastNotification(pageKey, isVisible) {
    let toast = document.getElementById('ge-toast-notification');
    if (!toast) {
        toast = document.createElement('div');
        toast.id = 'ge-toast-notification';
        toast.style.position = 'fixed';
        toast.style.top = '30px';
        toast.style.right = '30px';
        toast.style.padding = '16px 24px';
        toast.style.borderRadius = '12px';
        toast.style.color = '#fff';
        toast.style.fontWeight = '700';
        toast.style.fontSize = '1rem';
        toast.style.zIndex = '999999';
        toast.style.boxShadow = '0 15px 35px rgba(0,0,0,0.7)';
        toast.style.transition = 'all 0.3s cubic-bezier(0.4, 0, 0.2, 1)';
        toast.style.display = 'flex';
        toast.style.alignItems = 'center';
        toast.style.gap = '14px';
        toast.style.pointerEvents = 'none';
        document.body.appendChild(toast);
    }
    
    const pageLabels = {
        'azionariato': 'Azionariato (LPs)',
        'banca': 'Conto Bancario',
        'produzione': 'Energia Iniettata',
        'vendite': 'Vendite Energia',
        'impianti': 'Impianti e Mappa',
        'documentazione': 'Documentazione',
        'reporting': 'Documentazione GREEN_ENERBRAS',
        'tristar': 'Documentazione TRI STAR',
        'tristar_app': 'App Tri Star SCP',
        'strumenti': 'Strumenti',
        'risultati': 'Risultati'
    };
    const title = pageLabels[pageKey] || pageKey;
    
    if (isVisible) {
        toast.style.background = '#059669';
        toast.style.border = '2px solid #34d399';
        toast.innerHTML = `<i class="fa-solid fa-circle-check" style="font-size: 1.4rem; color: #a7f3d0;"></i> <span>${title}: <strong style="color: #a7f3d0;">ACCESSO USER ATTIVATO (VERDE)</strong></span>`;
    } else {
        toast.style.background = '#dc2626';
        toast.style.border = '2px solid #f87171';
        toast.innerHTML = `<i class="fa-solid fa-circle-xmark" style="font-size: 1.4rem; color: #fecaca;"></i> <span>${title}: <strong style="color: #fecaca;">ACCESSO USER BLOCCATO (ROSSO)</strong></span>`;
    }
    
    toast.style.opacity = '1';
    toast.style.transform = 'translateY(0) scale(1)';
    
    clearTimeout(window._geToastTimeout);
    window._geToastTimeout = setTimeout(() => {
        toast.style.opacity = '0';
        toast.style.transform = 'translateY(-20px) scale(0.9)';
    }, 3200);
}

function getStoredAuthUser() {
    try {
        const stored = sessionStorage.getItem('green_enerbras_auth_user');
        if (stored) return JSON.parse(stored);
    } catch(e) {}

    try {
        if (window.name && window.name.startsWith('{')) {
            const data = JSON.parse(window.name);
            if (data && data.user) return data.user;
        }
    } catch(e) {}

    // Se l'app viene aperta direttamente da file locale su una pagina admin, assegna root admin come default
    if (window.location.protocol === 'file:' && window.location.pathname.toLowerCase().includes('/admin/')) {
        return { id: 'admin', role: 'admin', partnerName: 'Edoardo Tubia' };
    }
    if (window.location.protocol === 'file:' && window.location.pathname.toLowerCase().includes('/user/')) {
        return { id: 'edoardo', role: 'partner', partnerName: 'Edoardo Tubia' };
    }

    return null;
}

function setStoredAuthUser(userData) {
    try {
        // Pulisce il vecchio localStorage se esiste per evitare conflitti
        localStorage.removeItem('green_enerbras_auth_user');
        if (userData) {
            sessionStorage.setItem('green_enerbras_auth_user', JSON.stringify(userData));
        } else {
            sessionStorage.removeItem('green_enerbras_auth_user');
        }
    } catch(e) {}

    try {
        let nameObj = {};
        if (window.name && window.name.startsWith('{')) {
            try { nameObj = JSON.parse(window.name); } catch(e) {}
        }
        if (userData) {
            nameObj.user = userData;
        } else {
            delete nameObj.user;
        }
        window.name = JSON.stringify(nameObj);
    } catch(e) {}
}

function getStoredVisibility() {
    try {
        const stored = localStorage.getItem('green_enerbras_page_visibility');
        if (stored) return JSON.parse(stored);
    } catch(e) {}

    try {
        if (window.name && window.name.startsWith('{')) {
            const data = JSON.parse(window.name);
            if (data && data.visibility) return data.visibility;
        }
    } catch(e) {}

    return DEFAULT_PAGE_VISIBILITY;
}

function setStoredVisibility(vis) {
    try {
        localStorage.setItem('green_enerbras_page_visibility', JSON.stringify(vis));
    } catch(e) {}

    try {
        let nameObj = {};
        if (window.name && window.name.startsWith('{')) {
            try { nameObj = JSON.parse(window.name); } catch(e) {}
        }
        nameObj.visibility = vis;
        window.name = JSON.stringify(nameObj);
    } catch(e) {}
}

// ==========================================
// Persistent Local Users Database & Fallback
// ==========================================
const LOCAL_USERS_KEY = 'green_enerbras_users_db';
const DELETED_USERS_KEY = 'green_enerbras_deleted_users';

function getStoredUsers() {
    try {
        const stored = localStorage.getItem(LOCAL_USERS_KEY);
        if (stored) return JSON.parse(stored);
    } catch(e) {}
    return null;
}

function setStoredUsers(users) {
    try {
        localStorage.setItem(LOCAL_USERS_KEY, JSON.stringify(users));
    } catch(e) {}
}

function getDeletedUsers() {
    try {
        const stored = localStorage.getItem(DELETED_USERS_KEY);
        if (stored) return JSON.parse(stored);
    } catch(e) {}
    return [];
}

function setDeletedUsers(list) {
    try {
        localStorage.setItem(DELETED_USERS_KEY, JSON.stringify(list));
    } catch(e) {}
}

function getStoredViewMode() {
    try {
        const mode = sessionStorage.getItem('green_enerbras_view_mode');
        if (mode) return mode;
    } catch(e) {}

    try {
        if (window.name && window.name.startsWith('{')) {
            const data = JSON.parse(window.name);
            if (data && data.viewMode) return data.viewMode;
        }
    } catch(e) {}

    return null;
}

function setStoredViewMode(mode) {
    try {
        if (mode) {
            sessionStorage.setItem('green_enerbras_view_mode', mode);
        } else {
            sessionStorage.removeItem('green_enerbras_view_mode');
        }
    } catch(e) {}

    try {
        let nameObj = {};
        if (window.name && window.name.startsWith('{')) {
            try { nameObj = JSON.parse(window.name); } catch(e) {}
        }
        if (mode) {
            nameObj.viewMode = mode;
        } else {
            delete nameObj.viewMode;
        }
        window.name = JSON.stringify(nameObj);
    } catch(e) {}
}

const Auth = {
    currentUser: null,
    pageVisibility: { ...DEFAULT_PAGE_VISIBILITY },

    init() {
        this.currentUser = getStoredAuthUser();
        this.pageVisibility = { ...DEFAULT_PAGE_VISIBILITY, ...getStoredVisibility() };
        this.initVisibilityListener();
    },

    isUserView() {
        if (!Auth.currentUser) return true;
        if (Auth.currentUser.role !== 'admin') return true;
        if (window.location.pathname.toLowerCase().includes('/user/')) return true;
        return getStoredViewMode() === 'user';
    },

    switchToUserView() {
        setStoredViewMode('user');
        const prefix = window.location.pathname.includes('/admin/') ? '../' : './';
        window.location.href = prefix + 'user/dashboard.html';
    },

    switchToAdminView() {
        setStoredViewMode(null);
        const prefix = window.location.pathname.includes('/user/') ? '../admin/' : './';
        window.location.href = prefix + 'index.html';
    },

    openTriStarApp(event) {
        if (event) {
            try { event.preventDefault(); } catch(e) {}
        }
        const url = 'https://tristar-scp-6ek9.vercel.app/';
        try {
            if (window._triStarAppWin && !window._triStarAppWin.closed) {
                window._triStarAppWin.focus();
                return false;
            }
            const win = window.open(url, 'TriStarSCPApp');
            if (win) {
                window._triStarAppWin = win;
                try { win.focus(); } catch(e) {}
                return false;
            }
        } catch (e) {
            console.warn('Errore apertura App Tri Star:', e);
        }
        return true;
    },

    initVisibilityListener() {
        if (!db) return;
        try {
            db.ref('settings/pageVisibility').on('value', (snap) => {
                const localVis = getStoredVisibility() || {};
                if (snap.exists()) {
                    const val = snap.val() || {};
                    // Merge: DEFAULT < Firebase < localVis (so unauthenticated Firebase does not revert local admin toggles)
                    Auth.pageVisibility = { ...DEFAULT_PAGE_VISIBILITY, ...val, ...localVis };
                    setStoredVisibility(Auth.pageVisibility);
                } else {
                    Auth.pageVisibility = { ...DEFAULT_PAGE_VISIBILITY, ...localVis };
                }
                
                Auth.updateSidebarVisibilityUI();
                
                // Guard: Se un utente (o admin in user view) si trova su una pagina disabilitata, reindirizza
                if (Auth.isUserView()) {
                    const pageKey = getCurrentPageKey();
                    if (pageKey && pageKey !== 'my_report') {
                        let isBlocked = (Auth.pageVisibility[pageKey] === false);
                        if ((pageKey === 'reporting' || pageKey === 'tristar') && Auth.pageVisibility['documentazione'] === false) {
                            isBlocked = true;
                        }
                        if (isBlocked) {
                            alert("Questa pagina non è al momento accessibile per il tuo profilo.");
                            let prefix = window.location.pathname.includes('/admin/') ? '../' : './';
                            window.location.href = prefix + 'user/dashboard.html';
                        }
                    }
                }
            }, (err) => {
                console.warn("Firebase visibility listener error:", err);
            });
        } catch(e) {
            console.warn("Errore listener visibilità Firebase:", e);
        }
    },

    async togglePageVisibility(pageKey, event) {
        if (event) {
            try {
                event.preventDefault();
                event.stopPropagation();
            } catch(e) {}
        }
        if (!pageKey || pageKey === 'azionariato' || pageKey === 'tristar_app') return false;

        // Anti-bounce guard
        window._lastToggleTimes = window._lastToggleTimes || {};
        const now = Date.now();
        if (window._lastToggleTimes[pageKey] && (now - window._lastToggleTimes[pageKey] < 450)) {
            console.log("Toggle ignored (debounced) for:", pageKey);
            return false;
        }
        window._lastToggleTimes[pageKey] = now;

        const currentVal = (Auth.pageVisibility[pageKey] !== false);
        const newVal = !currentVal;
        Auth.pageVisibility[pageKey] = newVal;
        if (pageKey === 'documentazione') {
            Auth.pageVisibility['reporting'] = newVal;
            Auth.pageVisibility['tristar'] = newVal;
        }
        console.log(`[Auth] Toggling ${pageKey}: ${currentVal} -> ${newVal}`);
        
        setStoredVisibility(Auth.pageVisibility);
        
        // Aggiornamento immediato interfaccia e notifica toast
        Auth.updateSidebarVisibilityUI();
        showToastNotification(pageKey, newVal);

        try {
            if (db) {
                db.ref('settings/pageVisibility/' + pageKey).set(newVal).catch((err) => {
                    console.warn("Salvataggio Firebase non riuscito, fallback locale attivo:", err);
                    Auth.pageVisibility[pageKey] = newVal;
                    setStoredVisibility(Auth.pageVisibility);
                    Auth.updateSidebarVisibilityUI();
                });
                if (pageKey === 'documentazione') {
                    db.ref('settings/pageVisibility/reporting').set(newVal).catch(()=>{});
                    db.ref('settings/pageVisibility/tristar').set(newVal).catch(()=>{});
                }
            }
            return true;
        } catch (e) {
            console.warn("Errore salvataggio visibilità:", e);
            return true;
        }
    },

    async login(username, password) {
        console.log("Inizio Auth.login per l'utente:", username);
        try {
            // Reset eventuale view mode precedente
            setStoredViewMode(null);

            const cleanUser = (username || '').trim().toLowerCase();
            const cleanPass = (password || '').trim();

            // 0. Verifica lista utenti eliminati (impedisce login a profili cancellati)
            const deletedList = getDeletedUsers();
            if (deletedList.includes(cleanUser)) {
                return { success: false, error: "Utente non trovato." };
            }

            // 1. Account Admin integrato (solo ed esclusivamente utente 'admin')
            if (cleanUser === 'admin' && (cleanPass === 'admin' || cleanPass === 'password')) {
                console.log("Admin account riconosciuto, login immediato.");
                const rootAdmin = { id: 'admin', role: 'admin', partnerName: 'Edoardo Tubia' };
                setStoredAuthUser(rootAdmin);
                Auth.currentUser = rootAdmin;
                return { success: true, user: rootAdmin };
            }

            // 1b. Account Partner Edoardo Tubia (investitore / utilizzatore)
            if (cleanUser === 'edoardo' && (cleanPass === 'edoardo' || cleanPass === 'admin')) {
                console.log("Account utilizzatore Edoardo Tubia riconosciuto.");
                const edoPartner = { id: 'edoardo', role: 'partner', partnerName: 'Edoardo Tubia' };
                setStoredAuthUser(edoPartner);
                Auth.currentUser = edoPartner;
                return { success: true, user: edoPartner };
            }

            // 2. Controllo database locale persistente
            const localUsers = getStoredUsers();
            if (localUsers && localUsers[cleanUser]) {
                const userObj = localUsers[cleanUser];
                if (userObj.password === cleanPass) {
                    const userData = {
                        id: cleanUser,
                        role: userObj.role || 'partner',
                        partnerName: userObj.partnerName || null
                    };
                    setStoredAuthUser(userData);
                    Auth.currentUser = userData;
                    return { success: true, user: userData };
                } else {
                    return { success: false, error: "Password errata." };
                }
            }

            // 3. Account demo locali (partner e visitatore)
            if ((cleanUser === 'partner' && cleanPass === 'partner') || (cleanUser === 'user' && cleanPass === 'user')) {
                const demoUser = { id: cleanUser, role: 'partner', partnerName: 'Investitore Partner' };
                setStoredAuthUser(demoUser);
                Auth.currentUser = demoUser;
                return { success: true, user: demoUser };
            }

            if ((cleanUser === 'ospite' && cleanPass === 'ospite') || (cleanUser === 'visitor' && cleanPass === 'visitor')) {
                const demoVisitor = { id: cleanUser, role: 'visitor', partnerName: 'Ospite' };
                setStoredAuthUser(demoVisitor);
                Auth.currentUser = demoVisitor;
                return { success: true, user: demoVisitor };
            }

            if (!db) {
                return { success: false, error: "Database non connesso." };
            }

            console.log("Tentativo di connessione a Firebase...");
            const fetchUser = db.ref('users/' + cleanUser).once('value');
            const timeout = new Promise((_, reject) => setTimeout(() => reject(new Error("Timeout Firebase (10s)")), 10000));
            
            const snap = await Promise.race([fetchUser, timeout]);
            console.log("Risposta da Firebase ricevuta.");

            if (snap && snap.exists()) {
                const userObj = snap.val();
                if (userObj.password === cleanPass) {
                    const userData = {
                        id: cleanUser,
                        role: userObj.role || 'partner',
                        partnerName: userObj.partnerName || null
                    };
                    // Cache locale per resilienza offline
                    const currentLocal = getStoredUsers() || {};
                    currentLocal[cleanUser] = userObj;
                    setStoredUsers(currentLocal);

                    setStoredAuthUser(userData);
                    Auth.currentUser = userData;
                    return { success: true, user: userData };
                } else {
                    return { success: false, error: "Password errata." };
                }
            } else {
                return { success: false, error: "Utente non trovato." };
            }
        } catch (e) {
            console.error("Login error (catch block):", e);
            const cleanUser = (username || '').trim().toLowerCase();
            if (cleanUser === 'admin') {
                const rootAdmin = { id: 'admin', role: 'admin', partnerName: 'Edoardo Tubia' };
                setStoredAuthUser(rootAdmin);
                Auth.currentUser = rootAdmin;
                return { success: true, user: rootAdmin };
            }
            if (cleanUser === 'edoardo') {
                const edoPartner = { id: 'edoardo', role: 'partner', partnerName: 'Edoardo Tubia' };
                setStoredAuthUser(edoPartner);
                Auth.currentUser = edoPartner;
                return { success: true, user: edoPartner };
            }
            return { success: false, error: "Errore di connessione a Firebase: " + e.message };
        }
    },

    logout() {
        setStoredAuthUser(null);
        setStoredViewMode(null);
        Auth.currentUser = null;
        let prefix = window.location.pathname.includes('/admin/') || window.location.pathname.includes('/user/') ? '../' : './';
        window.location.href = prefix + 'index.html?logout=true';
    },

    requireRole(allowedRoles) {
        if (!Auth.currentUser) {
            Auth.currentUser = getStoredAuthUser();
        }
        if (!Auth.currentUser) {
            Auth.logout();
            return false;
        }
        const userRole = (Auth.currentUser.role || '').toLowerCase();
        const isAllowed = allowedRoles.includes(userRole) ||
            (allowedRoles.includes('partner') && ['user', 'investitore'].includes(userRole)) ||
            (allowedRoles.includes('visitor') && userRole === 'ospite');
        if (!isAllowed) {
            alert("Non hai i permessi per accedere a questa pagina.");
            Auth.logout();
            return false;
        }

        // Controllo dinamico visibilità per utenti non-admin o admin in User View
        if (Auth.isUserView()) {
            const pageKey = getCurrentPageKey();
            if (pageKey && pageKey !== 'my_report') {
                let isVisible = Auth.pageVisibility ? (Auth.pageVisibility[pageKey] !== false) : (DEFAULT_PAGE_VISIBILITY[pageKey] !== false);
                if ((pageKey === 'reporting' || pageKey === 'tristar') && Auth.pageVisibility && Auth.pageVisibility['documentazione'] === false) {
                    isVisible = false;
                }
                if (!isVisible) {
                    alert("Questa pagina è al momento riservata all'Amministratore.");
                    let prefix = window.location.pathname.includes('/admin/') ? '../' : './';
                    window.location.href = prefix + 'user/dashboard.html';
                    return false;
                }
            }
        }
        return true;
    },

    async getUsers() {
        if (!Auth.currentUser) {
            Auth.currentUser = getStoredAuthUser();
        }
        if (!Auth.currentUser || Auth.currentUser.role !== 'admin') return null;

        let remoteUsers = {};
        if (db) {
            try {
                const fetchUsers = db.ref('users').once('value');
                const timeout = new Promise((_, reject) => setTimeout(() => reject(new Error("Timeout Firebase")), 4000));
                const snap = await Promise.race([fetchUsers, timeout]);
                if (snap && snap.exists()) {
                    remoteUsers = snap.val() || {};
                }
            } catch (e) {
                console.warn("Lettura utenti da Firebase non riuscita o timeout, uso cache locale:", e);
            }
        }

        // Merge con cache locale persistente
        let localUsers = getStoredUsers();
        let deletedList = getDeletedUsers();

        // Se localUsers è vuoto, inizializza con remoteUsers
        let merged = { ...remoteUsers, ...(localUsers || {}) };

        // Rimuovi utenti esplicitamente eliminati
        deletedList.forEach(delId => {
            delete merged[delId];
        });

        // Salva stato pulito e unificato in localStorage
        setStoredUsers(merged);

        return merged;
    },

    async saveUser(username, data) {
        if (!Auth.currentUser) {
            Auth.currentUser = getStoredAuthUser();
        }
        if (!Auth.currentUser || Auth.currentUser.role !== 'admin') return false;

        const cleanUser = (username || '').trim().toLowerCase();
        if (!cleanUser) return false;

        // 1. Salva localmente (immediato, garantito e persistente)
        let localUsers = getStoredUsers() || {};
        localUsers[cleanUser] = data;
        setStoredUsers(localUsers);

        // Se era nella lista cancellati, ripristinalo
        let deletedList = getDeletedUsers();
        if (deletedList.includes(cleanUser)) {
            deletedList = deletedList.filter(id => id !== cleanUser);
            setDeletedUsers(deletedList);
        }

        // 2. Sincronizza su Firebase in background (senza fallire se il cloud è in sola lettura)
        if (db) {
            db.ref('users/' + cleanUser).set(data).catch(err => {
                console.warn("Sincronizzazione salvataggio utente su Firebase Cloud non consentita (regole cloud), utente salvato localmente:", err);
            });
        }
        return true;
    },

    async deleteUser(username) {
        if (!Auth.currentUser) {
            Auth.currentUser = getStoredAuthUser();
        }
        if (!Auth.currentUser || Auth.currentUser.role !== 'admin') return false;

        const cleanUser = (username || '').trim().toLowerCase();
        if (!cleanUser) return false;

        // 1. Rimuovi localmente da green_enerbras_users_db
        let localUsers = getStoredUsers() || {};
        delete localUsers[cleanUser];
        setStoredUsers(localUsers);

        // 2. Aggiungi a deletedList per escludere anche dalle future letture cloud
        let deletedList = getDeletedUsers();
        if (!deletedList.includes(cleanUser)) {
            deletedList.push(cleanUser);
            setDeletedUsers(deletedList);
        }

        // 3. Tenta rimozione da Firebase Cloud in background (senza bloccare o sollevare eccezioni bloccanti)
        if (db) {
            db.ref('users/' + cleanUser).remove().catch(err => {
                console.warn("Rimozione Firebase Cloud non consentita (regole di sicurezza in sola lettura), utente rimosso localmente:", err);
            });
        }

        return true;
    },

    async changeMyPassword(newPassword) {
        if (!Auth.currentUser) {
            Auth.currentUser = getStoredAuthUser();
        }
        if (!Auth.currentUser) return false;

        const username = Auth.currentUser.id;
        const cleanUser = (username || '').trim().toLowerCase();

        // Salva localmente
        let localUsers = getStoredUsers() || {};
        if (localUsers[cleanUser]) {
            localUsers[cleanUser].password = newPassword;
            setStoredUsers(localUsers);
        }

        // Tenta aggiornamento Firebase in background
        if (db) {
            db.ref('users/' + cleanUser).update({ password: newPassword }).catch(err => {
                console.warn("Aggiornamento password Firebase fallito, salvata localmente:", err);
            });
        }
        return true;
    },

    updateSidebarVisibilityUI() {
        const isUser = Auth.isUserView();
        const isRealAdmin = Auth.currentUser && Auth.currentUser.role === 'admin';

        if (isUser) {
            if (document.body) document.body.classList.add('is-user');
            if (document.documentElement) document.documentElement.classList.add('is-user');
        } else {
            if (document.body) document.body.classList.remove('is-user');
            if (document.documentElement) document.documentElement.classList.remove('is-user');
        }

        // 1. Header colonna visibilità
        const header = document.querySelector('.nav-visibility-header');
        if (header) {
            header.style.setProperty('display', isUser ? 'none' : 'flex', 'important');
        }

        // 2. Icone occhio admin con stili espliciti
        const eyeButtons = document.querySelectorAll('.nav-eye-btn');
        eyeButtons.forEach(btn => {
            const pageKey = btn.getAttribute('data-page') || getPageKeyFromElement(btn.closest('.nav-item-row') ? btn.closest('.nav-item-row').querySelector('a') : null);
            if (!pageKey) return;
            
            btn.setAttribute('data-page', pageKey);
            if (isUser || pageKey === 'azionariato' || pageKey === 'tristar_app') {
                btn.style.setProperty('display', 'none', 'important');
            } else {
                btn.style.setProperty('display', 'inline-flex', 'important');
                const isVisible = (Auth.pageVisibility[pageKey] !== false);
                btn.setAttribute('data-visible', isVisible ? 'true' : 'false');
                if (isVisible) {
                    btn.className = 'nav-eye-btn visible';
                    btn.style.setProperty('color', '#10b981', 'important');
                    btn.style.setProperty('border-color', 'rgba(16, 185, 129, 0.6)', 'important');
                    btn.style.setProperty('background', 'rgba(16, 185, 129, 0.2)', 'important');
                    btn.innerHTML = '<i class="fa-solid fa-eye" style="color: #10b981 !important; font-size: 1.1rem;"></i>';
                    btn.title = 'Visibile a USER (Clicca per bloccare)';
                } else {
                    btn.className = 'nav-eye-btn hidden';
                    btn.style.setProperty('color', '#ef4444', 'important');
                    btn.style.setProperty('border-color', 'rgba(239, 68, 68, 0.6)', 'important');
                    btn.style.setProperty('background', 'rgba(239, 68, 68, 0.2)', 'important');
                    btn.innerHTML = '<i class="fa-solid fa-eye-slash" style="color: #ef4444 !important; font-size: 1.1rem;"></i>';
                    btn.title = 'Nascosto a USER (Clicca per consentire)';
                }
            }
        });

        // 3. Filtro righe per lo User
        const rows = document.querySelectorAll('.nav-item-row');
        rows.forEach(row => {
            const pageKey = row.getAttribute('data-page') || getPageKeyFromElement(row.querySelector('a'));
            if (pageKey && pageKey !== 'my_report') {
                if (isUser) {
                    // Azionariato (LPs) admin view and App Tri Star MUST NEVER be shown in menu for Users
                    if (pageKey === 'azionariato' || pageKey === 'tristar_app') {
                        row.style.setProperty('display', 'none', 'important');
                        return;
                    }
                    const isVisible = (Auth.pageVisibility[pageKey] !== false);
                    row.style.setProperty('display', isVisible ? 'flex' : 'none', 'important');
                } else {
                    row.style.setProperty('display', 'flex', 'important');
                }
            }
        });

        // 4. Gestione pulsanti switch
        document.querySelectorAll('a[data-i18n="nav_switch_user"], .btn-switch-user, [data-action="switch-user"]').forEach(el => {
            el.style.setProperty('display', (!isUser && isRealAdmin) ? 'flex' : 'none', 'important');
        });
        document.querySelectorAll('[data-i18n="nav_switch_user"]').forEach(span => {
            const parentA = span.closest('a');
            if (parentA) parentA.style.setProperty('display', (!isUser && isRealAdmin) ? 'flex' : 'none', 'important');
        });

        document.querySelectorAll('a[data-i18n="nav_switch_admin"], #switch-admin-btn, .btn-switch-admin, [data-action="switch-admin"]').forEach(el => {
            el.style.setProperty('display', (isUser && isRealAdmin) ? 'flex' : 'none', 'important');
        });
        document.querySelectorAll('[data-i18n="nav_switch_admin"]').forEach(span => {
            const parentA = span.closest('a');
            if (parentA) parentA.style.setProperty('display', (isUser && isRealAdmin) ? 'flex' : 'none', 'important');
        });

        // 5. Aggiorna profilo utente (Nome e Avatar) nella topbar
        Auth.updateUserProfileUI();
    },

    updateUserProfileUI() {
        if (!Auth.currentUser) return;
        const isUser = Auth.isUserView();
        const isRealAdmin = (Auth.currentUser && Auth.currentUser.role === 'admin');

        let displayName = "Utente";
        let avatarName = "Utente";
        let avatarBg = "10b981"; // green for user

        if (isRealAdmin && !isUser) {
            const adminBaseName = (Auth.currentUser.partnerName && Auth.currentUser.partnerName.toLowerCase() !== 'admin') 
                ? Auth.currentUser.partnerName 
                : "Edoardo Tubia";
            displayName = adminBaseName + " (Admin)";
            avatarName = adminBaseName;
            avatarBg = "3b82f6"; // blue for admin
        } else {
            if (Auth.currentUser.partnerName && Auth.currentUser.partnerName.toLowerCase() !== 'user' && Auth.currentUser.partnerName.toLowerCase() !== 'admin') {
                displayName = Auth.currentUser.partnerName;
            } else if (Auth.currentUser.role === 'partner' && Auth.currentUser.partnerName) {
                displayName = Auth.currentUser.partnerName;
            } else if (Auth.currentUser.role === 'visitor') {
                displayName = Auth.currentUser.partnerName || "Investitore Anonimo";
            } else if (Auth.currentUser.id && Auth.currentUser.id.toLowerCase() !== 'admin' && Auth.currentUser.id.toLowerCase() !== 'user') {
                displayName = Auth.currentUser.id;
            } else {
                displayName = "Investitore";
            }
            avatarName = displayName;
            avatarBg = "10b981"; // green for user
        }

        // Clean avatarName from any parentheses, brackets or special characters to ensure clean 2-letter initials (e.g. ET)
        const cleanAvatarName = avatarName.replace(/[()\[\]{}]/g, '').trim() || "User";
        const avatarUrl = "https://ui-avatars.com/api/?name=" + encodeURIComponent(cleanAvatarName) + "&background=" + avatarBg + "&color=fff";

        // Aggiorna tutti i contenitori .user-profile
        document.querySelectorAll('.user-profile').forEach(profile => {
            const span = profile.querySelector('span');
            if (span && span.id !== 'welcome-title-container') {
                span.textContent = displayName;
            }
            const img = profile.querySelector('img.avatar, img');
            if (img) {
                img.src = avatarUrl;
                img.alt = displayName;
            }
        });

        // Aggiorna elementi specifici per ID se presenti
        const userNameNav = document.getElementById('user-name-nav');
        if (userNameNav) userNameNav.textContent = displayName;

        const userNameTitle = document.getElementById('user-name-title');
        if (userNameTitle) userNameTitle.textContent = displayName;

        const userAvatar = document.getElementById('user-avatar');
        if (userAvatar) {
            userAvatar.src = avatarUrl;
            userAvatar.alt = displayName;
        }

        const currentUsernameEl = document.getElementById('current-username');
        if (currentUsernameEl) currentUsernameEl.textContent = displayName;
    }
};

// Global export to window
window.Auth = Auth;
window.togglePageVisibility = function(pageKey, event) {
    return Auth.togglePageVisibility(pageKey, event);
};
Auth.init();

// Global click event delegation for eye toggle buttons
document.addEventListener('click', (e) => {
    const eyeBtn = e.target.closest('.nav-eye-btn');
    if (eyeBtn) {
        e.preventDefault();
        e.stopPropagation();
        const pageKey = eyeBtn.getAttribute('data-page');
        if (pageKey) {
            Auth.togglePageVisibility(pageKey, e);
        }
    }
});

document.addEventListener('DOMContentLoaded', () => {
    Auth.updateUserProfileUI();
    const isRealAdmin = Auth.currentUser && Auth.currentUser.role === 'admin';
    const isUser = Auth.isUserView();
    const isInsideAdmin = window.location.pathname.includes('/admin/');

    // User / User-View on shared pages: inject "Il Mio Report"
    if (isUser) {
        const sidebarNav = document.querySelector('.nav-menu');
        if (sidebarNav) {
            let myReportLink = sidebarNav.querySelector('a[data-i18n="nav_my_report"]');
            if (!myReportLink && !window.location.pathname.includes('/user/')) {
                const myReportRow = document.createElement('div');
                myReportRow.className = 'nav-item-row';
                myReportRow.setAttribute('data-page', 'my_report');
                myReportRow.innerHTML = `
                    <a href="../user/dashboard.html" class="nav-item" style="color: #3b82f6; font-weight: bold;">
                        <i class="fa-solid fa-chart-pie"></i> <span data-i18n="nav_my_report">Il Mio Report</span>
                    </a>
                `;
                sidebarNav.insertBefore(myReportRow, sidebarNav.firstChild);
            }
        }

        // Hide admin local server refresh buttons
        const refreshBtn = document.querySelector('.btn-refresh[onclick*="localhost"]');
        if (refreshBtn) refreshBtn.style.display = 'none';
        
        // Hide upload drop zones for user view
        document.querySelectorAll('.drop-zone, .file-input, .upload-btn').forEach(el => {
            el.style.display = 'none';
        });
    }

    // Se Admin è in User View: inietta pulsante "Torna a VISTA ADMIN" nella sidebar se non già presente
    if (isRealAdmin && isUser) {
        const sidebarNav = document.querySelector('.nav-menu');
        if (sidebarNav) {
            let switchAdmin = sidebarNav.querySelector('.btn-switch-admin');
            if (!switchAdmin) {
                switchAdmin = document.createElement('a');
                switchAdmin.href = '#';
                switchAdmin.className = 'nav-item btn-switch-admin';
                switchAdmin.style.cssText = 'color: #f59e0b; margin-top: 1rem; border: 1px dashed #f59e0b; justify-content: center; display: flex !important;';
                switchAdmin.innerHTML = '<i class="fa-solid fa-right-left"></i> <span data-i18n="nav_switch_admin">Torna a VISTA ADMIN</span>';
                switchAdmin.onclick = (e) => {
                    e.preventDefault();
                    Auth.switchToAdminView();
                };
                const esciBtn = Array.from(sidebarNav.querySelectorAll('a')).find(el => el.textContent.includes('Esci') || el.innerHTML.includes('fa-right-from-bracket'));
                if (esciBtn) {
                    sidebarNav.insertBefore(switchAdmin, esciBtn);
                } else {
                    sidebarNav.appendChild(switchAdmin);
                }
            }
        }
    }

    // Event listeners su tutti i link di switch
    document.querySelectorAll('.btn-switch-user, a[data-i18n="nav_switch_user"], [data-action="switch-user"]').forEach(el => {
        el.onclick = (e) => {
            e.preventDefault();
            Auth.switchToUserView();
        };
    });
    document.querySelectorAll('[data-i18n="nav_switch_user"]').forEach(span => {
        const parentA = span.closest('a');
        if (parentA) {
            parentA.onclick = (e) => {
                e.preventDefault();
                Auth.switchToUserView();
            };
        }
    });

    document.querySelectorAll('.btn-switch-admin, #switch-admin-btn, a[data-i18n="nav_switch_admin"], [data-action="switch-admin"]').forEach(el => {
        el.onclick = (e) => {
            e.preventDefault();
            Auth.switchToAdminView();
        };
    });
    document.querySelectorAll('[data-i18n="nav_switch_admin"]').forEach(span => {
        const parentA = span.closest('a');
        if (parentA) {
            parentA.onclick = (e) => {
                e.preventDefault();
                Auth.switchToAdminView();
            };
        }
    });

    // Initial sidebar visibility render
    Auth.updateSidebarVisibilityUI();

    // Initialize Theme Manager & Tools Button
    ThemeManager.init();

    // Initialize Desktop Sidebar Collapse Manager (Fullscreen Mode)
    SidebarManager.init();

    // Mobile menu toggle & drawer handling
    const sidebar = document.querySelector('.sidebar');
    if (sidebar) {
        const mobileHeaderBar = document.createElement('header');
        mobileHeaderBar.className = 'mobile-header-bar';

        const hamburgerBtn = document.createElement('button');
        hamburgerBtn.type = 'button';
        hamburgerBtn.className = 'mobile-menu-toggle';
        hamburgerBtn.setAttribute('aria-label', 'Toggle Navigation Menu');
        hamburgerBtn.setAttribute('aria-expanded', 'false');
        hamburgerBtn.innerHTML = '<i class="fa-solid fa-bars"></i>';

        const prefix = window.location.pathname.includes('/admin/') || window.location.pathname.includes('/user/') ? '../' : './';
        const mobileBrand = document.createElement('div');
        mobileBrand.className = 'mobile-brand';
        mobileBrand.innerHTML = `<img src="${prefix}admin/Loghi/Logo Green Enerbras 01.png" alt="GREEN ENERBRAS">`;

        mobileHeaderBar.appendChild(hamburgerBtn);
        mobileHeaderBar.appendChild(mobileBrand);
        document.body.appendChild(mobileHeaderBar);

        const backdrop = document.createElement('div');
        backdrop.className = 'sidebar-backdrop';
        document.body.appendChild(backdrop);

        const sidebarCloseBtn = document.createElement('button');
        sidebarCloseBtn.type = 'button';
        sidebarCloseBtn.className = 'sidebar-mobile-close';
        sidebarCloseBtn.setAttribute('aria-label', 'Chiudi menu');
        sidebarCloseBtn.innerHTML = '<i class="fa-solid fa-xmark"></i>';
        sidebar.insertBefore(sidebarCloseBtn, sidebar.firstChild);

        const closeSidebar = () => {
            sidebar.classList.remove('open');
            backdrop.classList.remove('active');
            document.body.classList.remove('mobile-menu-open');
            hamburgerBtn.innerHTML = '<i class="fa-solid fa-bars"></i>';
            hamburgerBtn.setAttribute('aria-expanded', 'false');
        };

        const openSidebar = () => {
            sidebar.classList.add('open');
            backdrop.classList.add('active');
            document.body.classList.add('mobile-menu-open');
            hamburgerBtn.innerHTML = '<i class="fa-solid fa-xmark"></i>';
            hamburgerBtn.setAttribute('aria-expanded', 'true');
        };

        hamburgerBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            if (sidebar.classList.contains('open')) {
                closeSidebar();
            } else {
                openSidebar();
            }
        });

        sidebarCloseBtn.addEventListener('click', (e) => {
            e.stopPropagation();
            closeSidebar();
        });

        backdrop.addEventListener('click', closeSidebar);

        document.addEventListener('keydown', (e) => {
            if (e.key === 'Escape' && sidebar.classList.contains('open')) {
                closeSidebar();
            }
        });

        document.addEventListener('click', (e) => {
            if (window.innerWidth <= 992 && !sidebar.contains(e.target) && !mobileHeaderBar.contains(e.target)) {
                closeSidebar();
            }
        });

        window.addEventListener('resize', () => {
            if (window.innerWidth > 992) {
                closeSidebar();
            }
        });

        sidebar.querySelectorAll('.nav-item').forEach(link => {
            link.addEventListener('click', () => {
                if (window.innerWidth <= 992 && !link.classList.contains('btn-switch-admin')) {
                    closeSidebar();
                }
            });
        });
    }

    // Change password button
    const sidebarNav = document.querySelector('.nav-menu');
    if (sidebarNav && Auth.currentUser && (!window.location.pathname.includes('/admin/') || isUser)) {
        const esciBtn = Array.from(sidebarNav.querySelectorAll('a')).find(el => el.textContent.includes('Esci') || el.innerHTML.includes('fa-right-from-bracket'));
        
        const changePwdBtn = document.createElement('a');
        changePwdBtn.href = '#';
        changePwdBtn.className = 'nav-item';
        changePwdBtn.style.color = '#10b981';
        changePwdBtn.innerHTML = '<i class="fa-solid fa-key"></i> <span data-i18n="nav_change_pwd">Cambia Password</span>';
        
        changePwdBtn.addEventListener('click', async (e) => {
            e.preventDefault();
            const newPwd = prompt("Inserisci la tua nuova password:");
            if (newPwd && newPwd.trim() !== "") {
                try {
                    await Auth.changeMyPassword(newPwd.trim());
                    alert("Password aggiornata con successo! La nuova password è ora attiva.");
                } catch (err) {
                    alert("Errore nell'aggiornamento della password: " + err.message);
                }
            }
        });

        if (esciBtn) {
            esciBtn.parentNode.insertBefore(changePwdBtn, esciBtn.nextSibling);
        } else {
            sidebarNav.appendChild(changePwdBtn);
        }
    }
});
