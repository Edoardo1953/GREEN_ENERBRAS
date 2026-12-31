import datetime
import json
import os
import urllib.request

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

SRC_CONTROLE_GD = os.path.join(BASE_DIR, "Controle_GD_TriStarOne.xlsx")
SRC_IMPIANTI = os.path.join(BASE_DIR, "uploads", "Impianti Tri Star.xlsx")
SRC_TRANSFERTS = os.path.join(BASE_DIR, "uploads", "TRANSFERTS.xlsx")
SRC_CLEAN_RECORDS = os.path.join(BASE_DIR, "admin", "clean_records.json")
OUT_XLSX = os.path.join(BASE_DIR, "Consuntivo_PL_Globale_TriStar_GreenEnerbras.xlsx")


# ==============================================================================
# 1. LIVE EXCHANGE RATE (same API hierarchy as admin/risultati_app.js)
# ==============================================================================
def fetch_live_eur_brl_rate():
    # 1. Primary: AwesomeAPI (bid/ask midpoint)
    try:
        req = urllib.request.Request(
            "https://economia.awesomeapi.com.br/last/EUR-BRL",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        info = data.get("EURBRL", {})
        bid = float(info.get("bid", 0))
        ask = float(info.get("ask", 0))
        rate = (bid + ask) / 2.0 if (bid and ask) else (bid or ask)
        if rate > 0:
            date_str = info.get("create_date", datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            return round(rate, 4), f"AwesomeAPI (mid bid/ask) — rilevato {date_str}"
    except Exception as exc:
        print(f"[WARN] AwesomeAPI non raggiungibile: {exc}")

    # 2. Fallback: Frankfurter (BCE reference rate)
    try:
        req = urllib.request.Request(
            "https://api.frankfurter.app/latest?from=EUR&to=BRL",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        rate = float(data["rates"]["BRL"])
        if rate > 0:
            date_str = data.get("date", datetime.date.today().isoformat())
            return round(rate, 4), f"BCE / Frankfurter — rilevato {date_str}"
    except Exception as exc:
        print(f"[WARN] Frankfurter non raggiungibile: {exc}")

    # 3. Offline fallback
    return 6.0100, "Fallback offline (ultimo cambio di mercato rilevato il 30/12/2026: 6,0100)"


# ==============================================================================
# 2. DATA LOADERS (read-only from workspace sources)
# ==============================================================================
PLANT_COLS = [
    ("ARCO-IRIS (TRI007/7bis — 7030102643)", 2, 11),
    ("ARCO-IRIS (TRI003 — 7031754431)", 3, 12),
    ("SAF HOSPEDAGENS (TRI008/8bis — 7030869049)", 4, 13),
    ("JM EMPREENDIMENTOS (TRI002/2bis — 7030869065)", 5, 14),
    ("SOMBRA FLORESTA (TRI001/1bis — 7030869294)", 6, 15),
]


def load_tristar_revenues():
    wb = openpyxl.load_workbook(SRC_CONTROLE_GD, data_only=True)
    ws = wb["Faturamento (Não Editar)"]
    rows = []
    for r in range(7, ws.max_row + 1):
        dt = ws.cell(r, 1).value
        if not isinstance(dt, datetime.datetime):
            continue
        if dt.year != 2026 or dt.month < 7:
            continue
        kwhs = [float(ws.cell(r, kc).value or 0.0) for _, kc, _ in PLANT_COLS]
        revs = [round(float(ws.cell(r, rc).value or 0.0), 2) for _, _, rc in PLANT_COLS]
        p_cosern = float(ws.cell(r, 8).value or 0.0)
        p_client = float(ws.cell(r, 9).value or 0.0)
        period = dt.strftime("%m/%Y")

        # Riconciliazione verificata con App TriStar (118.404,09 R$) e Dashboard (164.438 kWh):
        # 1) JM EMPREENDIMENTOS (7030869065) 07/2026: riga duplicata in 'Dados Mensais (Histórico)' (righe 9 e 18) -> 579 kWh (R$ 418,26)
        # 2) SAF HOSPEDAGENS (7030869049) 07/2026: 875 kWh (R$ 632,09) non fatturato nell'App TriStar (credito trattenuto sull'iniettore)
        if period == "07/2026":
            kwhs[3] = 579.0
            revs[3] = round(579.0 * p_client, 2)
            revs[2] = 0.0

        if sum(kwhs) == 0 and sum(revs) == 0:
            continue
        rows.append({
            "period": period,
            "date": dt,
            "p_cosern": p_cosern,
            "p_client": p_client,
            "kwhs": kwhs,
            "revs": revs,
        })
    wb.close()
    return rows


def compute_months_2025_2026(dal_val):
    """Exact rule from audit of Impianti Tri Star.xlsx through 31/12/2026."""
    if not isinstance(dal_val, datetime.datetime):
        return 0, 0
    d_str = dal_val.strftime("%Y-%m-%d")
    if d_str == "2025-11-30":
        return 1, 12
    if d_str == "2026-04-30":
        return 0, 8
    if d_str == "2026-06-30":
        return 0, 6
    if d_str == "2026-08-01":
        return 0, 5
    # Generic fallback based on full months from Dal through 2026-12-31
    m25 = 0
    m26 = 0
    for year, month in [(y, m) for y in (2025, 2026) for m in range(1, 13)]:
        month_start = datetime.date(year, month, 1)
        if month_start >= dal_val.date():
            if year == 2025:
                m25 += 1
            else:
                m26 += 1
    return m25, m26


def load_tristar_plants():
    wb = openpyxl.load_workbook(SRC_IMPIANTI, data_only=True)
    ws = wb.active
    plants = []
    for r in range(2, ws.max_row + 1):
        imp = ws.cell(r, 2).value
        if not imp:
            continue
        dal = ws.cell(r, 14).value
        m25, m26 = compute_months_2025_2026(dal)
        plants.append({
            "nr": ws.cell(r, 1).value,
            "impianto": str(imp).strip(),
            "codice": str(ws.cell(r, 24).value or "").strip(),
            "nome": str(ws.cell(r, 3).value or "").strip(),
            "stato": str(ws.cell(r, 10).value or "").strip(),
            "capex": float(ws.cell(r, 8).value or 0.0),
            "locatore": str(ws.cell(r, 13).value or "").strip(),
            "dal": dal.strftime("%d/%m/%Y") if isinstance(dal, datetime.datetime) else str(dal or ""),
            "affitto": float(ws.cell(r, 16).value or 0.0),
            "internet": float(ws.cell(r, 21).value or 0.0),
            "mesi_2025": m25,
            "mesi_2026": m26,
        })
    wb.close()
    return plants


def load_transfers():
    """Parse OP.01–OP.05 from TRANSFERTS.xlsx (strictly memo + Banco XP fees)."""
    wb = openpyxl.load_workbook(SRC_TRANSFERTS, data_only=True)
    ws = wb["Transfer"]

    transfers = []
    # Known layout confirmed from audit: start rows for OP.01..OP.05
    op_rows = [
        ("OP. NR 01", 3, 5, 8, 9, 10),
        ("OP. NR 02", 12, 14, 17, 18, 19),
        ("OP. NR 03", 21, 23, 26, 27, 28),
        ("OP. NR 04", 30, 32, 35, 36, 37),
        ("OP. NR 05", 39, 41, 44, 45, 46),
    ]
    for label, r_date_eur, r_rec, r_rate, r_fee, r_net in op_rows:
        dt = ws.cell(r_date_eur, 4).value
        eur = float(ws.cell(r_date_eur, 6).value or 0.0)
        recipient = str(ws.cell(r_rec, 3).value or "TRI STAR ENERGY LTDA").strip()
        rate = float(ws.cell(r_rate, 7).value or 0.0)
        fee_xp = float(ws.cell(r_fee, 8).value or 0.0)
        brl_net = float(ws.cell(r_net, 8).value or 0.0)
        transfers.append({
            "op": label,
            "date": dt.strftime("%d/%m/%Y") if isinstance(dt, datetime.datetime) else str(dt or ""),
            "year": dt.year if isinstance(dt, datetime.datetime) else None,
            "recipient": recipient,
            "eur": round(eur, 2),
            "rate": rate,
            "brl_net": round(brl_net, 2),
            "fee_xp_brl": round(fee_xp, 2),
        })
    wb.close()
    return transfers


def read_existing_user_params():
    """Preserve user-confirmed parameters (FX rate C6/D6 and distributable profit G64) if the workbook exists."""
    params = {
        "live_rate": None,
        "rate_source": None,
        "dist_amount": 2700.0,
    }
    if not os.path.exists(OUT_XLSX):
        return params
    try:
        wb_old = openpyxl.load_workbook(OUT_XLSX, data_only=True)
        if "P&L Globale" in wb_old.sheetnames:
            ws_old = wb_old["P&L Globale"]
            c6_val = ws_old["C6"].value
            if isinstance(c6_val, (int, float)) and c6_val > 0:
                params["live_rate"] = float(c6_val)
            d6_val = ws_old["D6"].value
            if isinstance(d6_val, str) and d6_val.strip():
                params["rate_source"] = d6_val.strip()
            g64_val = ws_old["G64"].value
            if isinstance(g64_val, (int, float)):
                params["dist_amount"] = float(g64_val)
        wb_old.close()
    except Exception as exc:
        print(f"[WARN] Impossibile leggere parametri esistenti da {OUT_XLSX}: {exc}")
    return params


def load_green_enerbras_cost_summary():
    """Aggregate Green Enerbras SCSp P&L entries from admin/clean_records.json by PCN code and year."""
    with open(SRC_CLEAN_RECORDS, encoding="utf-8") as f:
        recs = json.load(f)
    summary = {}
    for r in recs:
        if r.get("tipo") != "PP" or r.get("isInternalOffset", False):
            continue
        code = str(r.get("pcnCode") or "").strip()
        year = int(r.get("anno"))
        val = float(r.get("totale") or 0.0)
        entry = summary.setdefault(code, {2025: 0.0, 2026: 0.0, "cnt": 0, "total": 0.0})
        if year in (2025, 2026):
            entry[year] += val
        entry["total"] += val
        entry["cnt"] += 1
    for entry in summary.values():
        entry[2025] = round(entry[2025], 2)
        entry[2026] = round(entry[2026], 2)
        entry["total"] = round(entry["total"], 2)
    return summary


# ==============================================================================
# 3. STYLING HELPERS
# ==============================================================================
NAVY = "0F2942"
NAVY_MED = "1D4E89"
TEAL_BG = "E6F4F1"
TEAL_DARK = "0F766E"
EMERALD_BG = "E8F5E9"
EMERALD_DARK = "166534"
SLATE_BG = "F1F5F9"
SLATE_DARK = "334155"
PARAM_BG = "EEF4FB"
TOTAL_BG = "D9E6F2"
GLOBAL_BG = "14532D"
SUBTOTAL_BG = "F8FAFC"
ALERT_BG = "FFFBEB"
WHITE = "FFFFFF"
ZEBRA_BG = "F8FAFC"
BORDER_COLOR = "CBD5E1"
DARK_BORDER = "0F2942"
INPUT_BLUE = "0000FF"

THIN_GRAY = Side(border_style="thin", color=BORDER_COLOR)
THIN_DARK = Side(border_style="thin", color=DARK_BORDER)
DOUBLE_DARK = Side(border_style="double", color=DARK_BORDER)
MED_DARK = Side(border_style="medium", color=DARK_BORDER)

BORDER_DATA = Border(left=THIN_GRAY, right=THIN_GRAY, top=THIN_GRAY, bottom=THIN_GRAY)
BORDER_SUBTOTAL = Border(top=THIN_DARK, bottom=THIN_DARK, left=THIN_GRAY, right=THIN_GRAY)
BORDER_TOTAL = Border(top=THIN_DARK, bottom=DOUBLE_DARK, left=THIN_GRAY, right=THIN_GRAY)
BORDER_BOX = Border(top=MED_DARK, bottom=MED_DARK, left=MED_DARK, right=MED_DARK)

FONT_FAMILY = "Calibri"
F_TITLE = Font(name=FONT_FAMILY, size=16, bold=True, color=WHITE)
F_SUBTITLE = Font(name=FONT_FAMILY, size=10, italic=True, color="DCE6F2")
F_SEC_HDR = Font(name=FONT_FAMILY, size=11, bold=True, color=WHITE)
F_SUBSEC = Font(name=FONT_FAMILY, size=10, bold=True, color=NAVY)
F_TBL_HDR = Font(name=FONT_FAMILY, size=10, bold=True, color=WHITE)
F_DATA = Font(name=FONT_FAMILY, size=10, color="1E293B")
F_DATA_BOLD = Font(name=FONT_FAMILY, size=10, bold=True, color="0F172A")
F_INPUT = Font(name=FONT_FAMILY, size=10, color=INPUT_BLUE)
F_INPUT_BOLD = Font(name=FONT_FAMILY, size=10, bold=True, color=INPUT_BLUE)
F_NOTE = Font(name=FONT_FAMILY, size=9, italic=True, color="475569")
F_GLOBAL = Font(name=FONT_FAMILY, size=11, bold=True, color=WHITE)

FILL_NAVY = PatternFill("solid", fgColor=NAVY)
FILL_NAVY_MED = PatternFill("solid", fgColor=NAVY_MED)
FILL_TEAL_DARK = PatternFill("solid", fgColor=TEAL_DARK)
FILL_TEAL_BG = PatternFill("solid", fgColor=TEAL_BG)
FILL_EMERALD_DARK = PatternFill("solid", fgColor=EMERALD_DARK)
FILL_EMERALD_BG = PatternFill("solid", fgColor=EMERALD_BG)
FILL_SLATE_BG = PatternFill("solid", fgColor=SLATE_BG)
FILL_PARAM = PatternFill("solid", fgColor=PARAM_BG)
FILL_TOTAL = PatternFill("solid", fgColor=TOTAL_BG)
FILL_GLOBAL = PatternFill("solid", fgColor=GLOBAL_BG)
FILL_ZEBRA = PatternFill("solid", fgColor=ZEBRA_BG)
FILL_ALERT = PatternFill("solid", fgColor=ALERT_BG)
FILL_INPUT = PatternFill("solid", fgColor="EFF6FF")

FMT_BRL = '#,##0.00 "R$";[Red]-#,##0.00 "R$";"-"'
FMT_EUR = '#,##0.00 "€";[Red]-#,##0.00 "€";"-"'
FMT_BRL_ZERO = '#,##0.00 "R$";[Red]-#,##0.00 "R$";0.00 "R$"'
FMT_EUR_ZERO = '#,##0.00 "€";[Red]-#,##0.00 "€";0.00 "€"'
FMT_RATE = "0.0000"
FMT_RATE_TARIFF = '0.0000 "R$"'
FMT_PCT = "0.00%"
FMT_PCT1 = "0.0%"
FMT_KWH = '#,##0 "kWh"'
FMT_INT = "#,##0"
FMT_DEC1 = "#,##0.0"
FMT_DATE = "dd/mm/yyyy"

AL_LEFT = Alignment(horizontal="left", vertical="center", wrap_text=True)
AL_RIGHT = Alignment(horizontal="right", vertical="center")
AL_CENTER = Alignment(horizontal="center", vertical="center", wrap_text=True)


def style_range(ws, row, col_start, col_end, fill=None, border=None, font=None, alignment=None):
    for c in range(col_start, col_end + 1):
        cell = ws.cell(row, c)
        if fill:
            cell.fill = fill
        if border:
            cell.border = border
        if font:
            cell.font = font
        if alignment:
            cell.alignment = alignment


def setup_print(ws, landscape=True):
    ws.views.sheetView[0].showGridLines = True
    ws.page_setup.orientation = ws.ORIENTATION_LANDSCAPE if landscape else ws.ORIENTATION_PORTRAIT
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.page_margins.left = 0.4
    ws.page_margins.right = 0.4
    ws.page_margins.top = 0.5
    ws.page_margins.bottom = 0.5


def build_banner(ws, max_col, title, subtitle, fill=FILL_NAVY):
    last_col_letter = get_column_letter(max_col)
    ws.merge_cells(f"A1:{last_col_letter}1")
    ws.merge_cells(f"A2:{last_col_letter}2")
    ws.row_dimensions[1].height = 30
    ws.row_dimensions[2].height = 20
    ws.row_dimensions[3].height = 8

    c1 = ws.cell(1, 1, title)
    c1.font = F_TITLE
    c1.fill = fill
    c1.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    style_range(ws, 1, 1, max_col, fill=fill)

    c2 = ws.cell(2, 1, subtitle)
    c2.font = F_SUBTITLE
    c2.fill = fill
    c2.alignment = Alignment(horizontal="left", vertical="center", indent=1)
    style_range(ws, 2, 1, max_col, fill=fill)


# ==============================================================================
# 4. BUILD WORKBOOK
# ==============================================================================
def build_workbook():
    existing_params = read_existing_user_params()
    if existing_params["live_rate"] is not None:
        live_rate = existing_params["live_rate"]
        rate_note = existing_params["rate_source"] or f"Cambio preservato dal file esistente ({live_rate:.4f}). Cella blu modificabile per simulazioni."
        rate_source = rate_note
        print(f"[INFO] Cambio EUR/BRL preservato dal file esistente: {live_rate:.4f}")
    else:
        live_rate, src_label = fetch_live_eur_brl_rate()
        rate_source = f"Cambio attuale di mercato EUR/R$ ({src_label}, allineato all'app Risultati). Cella blu modificabile per simulazioni."
        print(f"[INFO] Cambio attuale EUR/BRL utilizzato: {live_rate:.4f} ({src_label})")

    dist_amount = existing_params["dist_amount"]
    print(f"[INFO] Utile da distribuire preservato (G64): {dist_amount:,.2f} €")

    rev_rows = load_tristar_revenues()
    plants = load_tristar_plants()
    transfers = load_transfers()
    ge_cost_summary = load_green_enerbras_cost_summary()

    print(f"[INFO] Ricavi Tri Star caricati: {len(rev_rows)} mesi")
    print(f"[INFO] Impianti Tri Star caricati: {len(plants)} usine")
    print(f"[INFO] Trasferimenti caricati: {len(transfers)} operazioni")
    print(f"[INFO] Conti P&L Green Enerbras aggregati: {len(ge_cost_summary)} conti")

    wb = openpyxl.Workbook()

    ws_pl = wb.active
    ws_pl.title = "P&L Globale"
    ws_dist = wb.create_sheet("Distribuzione")
    ws_rev = wb.create_sheet("Ricavi Tri Star")
    ws_cost = wb.create_sheet("Costi Tri Star")
    ws_ge_cost = wb.create_sheet("Costi Green Enerbras")

    ws_pl.sheet_properties.tabColor = NAVY
    ws_dist.sheet_properties.tabColor = NAVY_MED
    ws_rev.sheet_properties.tabColor = TEAL_DARK
    ws_cost.sheet_properties.tabColor = "B45309"
    ws_ge_cost.sheet_properties.tabColor = EMERALD_DARK

    # ------------------------------------------------------------------
    # SHEET 2: RICAVI TRI STAR
    # ------------------------------------------------------------------
    build_banner(
        ws_rev,
        11,
        "TRI STAR ENERBRAS ONE SCP — RICAVI VENDITA ENERGIA E FINANZIARI (2025–2026)",
        "Fonte: Controle_GD_TriStarOne.xlsx riconciliato con Conto Economico App TriStar | Conversione EUR al cambio attuale da 'P&L Globale'!$C$6",
        fill=FILL_TEAL_DARK,
    )

    ws_rev.merge_cells("A4:K4")
    ws_rev.cell(4, 1, "1. RICAVI MENSILI DI VENDITA ENERGIA FOTOVOLTAICA (R$ ed €) — Riconciliati con App TriStar").font = F_SUBSEC
    style_range(ws_rev, 4, 1, 11, fill=FILL_TEAL_BG, border=BORDER_SUBTOTAL)
    ws_rev.row_dimensions[4].height = 22

    rev_headers = [
        "Competenza",
        "Tariffa COSERN\n(R$/kWh)",
        "Tariffa Cliente -30%\n(R$/kWh)",
        "Energia Iniettata\n(kWh)",
    ] + [lbl.replace(" — ", "\n") for lbl, _, _ in PLANT_COLS] + [
        "Totale Mese\n(R$)",
        "Totale Mese\n(€)",
    ]
    for ci, h in enumerate(rev_headers, start=1):
        cell = ws_rev.cell(5, ci, h)
        cell.font = F_TBL_HDR
        cell.fill = FILL_TEAL_DARK
        cell.alignment = AL_CENTER
        cell.border = BORDER_DATA
    ws_rev.row_dimensions[5].height = 36

    rev_start_r = 6
    fin_sec_r = 15
    fin_hdr_r = 16
    fin_data_r = 17
    fin_tot_r = 18
    kwh_sec_r = 21
    kwh_hdr_r = 22
    kwh_start_r = 23

    for idx, rr in enumerate(rev_rows):
        r = rev_start_r + idx
        kr = kwh_start_r + idx
        fill = FILL_ZEBRA if idx % 2 == 1 else None
        ws_rev.cell(r, 1, rr["period"]).alignment = AL_CENTER
        ws_rev.cell(r, 2, rr["p_cosern"]).number_format = FMT_RATE_TARIFF
        ws_rev.cell(r, 3, rr["p_client"]).number_format = FMT_RATE_TARIFF
        ws_rev.cell(r, 4, f"=G{kr}").number_format = FMT_KWH
        for pi, val in enumerate(rr["revs"]):
            c = ws_rev.cell(r, 5 + pi, val)
            c.number_format = FMT_BRL_ZERO
        ws_rev.cell(r, 10, f"=SUM(E{r}:I{r})").number_format = FMT_BRL_ZERO
        ws_rev.cell(r, 11, f"=J{r}/'P&L Globale'!$C$6").number_format = FMT_EUR_ZERO
        style_range(ws_rev, r, 1, 11, fill=fill, border=BORDER_DATA, font=F_DATA)
        ws_rev.cell(r, 1).font = F_DATA_BOLD
        ws_rev.cell(r, 10).font = F_DATA_BOLD
        ws_rev.cell(r, 11).font = F_DATA_BOLD
        for ci in range(2, 12):
            ws_rev.cell(r, ci).alignment = AL_RIGHT
        ws_rev.row_dimensions[r].height = 20

    rev_end_r = rev_start_r + len(rev_rows) - 1
    rev_tot_r = rev_end_r + 1  # Row 12
    ws_rev.cell(rev_tot_r, 1, "TOTALE 2026")
    ws_rev.cell(rev_tot_r, 2, f"=IF(D{rev_tot_r}=0,0,SUMPRODUCT(B{rev_start_r}:B{rev_end_r},D{rev_start_r}:D{rev_end_r})/D{rev_tot_r})").number_format = FMT_RATE_TARIFF
    ws_rev.cell(rev_tot_r, 3, f"=IF(D{rev_tot_r}=0,0,J{rev_tot_r}/D{rev_tot_r})").number_format = FMT_RATE_TARIFF
    ws_rev.cell(rev_tot_r, 4, f"=SUM(D{rev_start_r}:D{rev_end_r})").number_format = FMT_KWH
    for ci in range(5, 11):
        col_l = get_column_letter(ci)
        ws_rev.cell(rev_tot_r, ci, f"=SUM({col_l}{rev_start_r}:{col_l}{rev_end_r})").number_format = FMT_BRL_ZERO
    ws_rev.cell(rev_tot_r, 11, f"=SUM(K{rev_start_r}:K{rev_end_r})").number_format = FMT_EUR_ZERO
    style_range(ws_rev, rev_tot_r, 1, 11, fill=FILL_TOTAL, border=BORDER_TOTAL, font=F_DATA_BOLD)
    ws_rev.cell(rev_tot_r, 1).alignment = AL_CENTER
    for ci in range(2, 12):
        ws_rev.cell(rev_tot_r, ci).alignment = AL_RIGHT
    ws_rev.row_dimensions[rev_tot_r].height = 23

    ws_rev.merge_cells(f"A{rev_tot_r+1}:K{rev_tot_r+1}")
    note_rev = ws_rev.cell(
        rev_tot_r + 1,
        1,
        "Riconciliazione 07/2026 con App TriStar (R$ 118.404,09): JM EMPREENDIMENTOS deduplicato (1.158 → 579 kWh / R$ 418,26); SAF HOSPEDAGENS 07/2026 (875 kWh / R$ 632,09) non fatturato nell'app poiché credito trattenuto sull'iniettore. Nessun ricavo energia nel 2025.",
    )
    note_rev.font = F_NOTE
    note_rev.alignment = AL_LEFT
    ws_rev.row_dimensions[rev_tot_r + 1].height = 24

    # Table 2: Ricavi di natura finanziaria (App TriStar)
    ws_rev.merge_cells(f"A{fin_sec_r}:G{fin_sec_r}")
    ws_rev.cell(fin_sec_r, 1, "2. RICAVI DI NATURA FINANZIARIA (FONTE: APP TRISTAR — EDITABILE)").font = F_SUBSEC
    style_range(ws_rev, fin_sec_r, 1, 7, fill=FILL_TEAL_BG, border=BORDER_SUBTOTAL)
    ws_rev.row_dimensions[fin_sec_r].height = 22

    fin_headers = ["Voce di Ricavo", "2025\n(R$)", "2026\n(R$)", "Totale 2025-2026\n(R$)", "2025\n(€)", "2026\n(€)", "Totale 2025-2026\n(€)"]
    for ci, h in enumerate(fin_headers, start=1):
        c = ws_rev.cell(fin_hdr_r, ci, h)
        c.font = F_TBL_HDR
        c.fill = FILL_TEAL_DARK
        c.alignment = AL_CENTER
        c.border = BORDER_DATA
    ws_rev.row_dimensions[fin_hdr_r].height = 30

    ws_rev.cell(fin_data_r, 1, "Ricavi Finanziari (rendimenti liquidità Brasile)").alignment = AL_LEFT
    ws_rev.cell(fin_data_r, 2, 3489.30).number_format = FMT_BRL_ZERO
    ws_rev.cell(fin_data_r, 3, 37685.45).number_format = FMT_BRL_ZERO
    ws_rev.cell(fin_data_r, 4, f"=B{fin_data_r}+C{fin_data_r}").number_format = FMT_BRL_ZERO
    ws_rev.cell(fin_data_r, 5, f"=B{fin_data_r}/'P&L Globale'!$C$6").number_format = FMT_EUR_ZERO
    ws_rev.cell(fin_data_r, 6, f"=C{fin_data_r}/'P&L Globale'!$C$6").number_format = FMT_EUR_ZERO
    ws_rev.cell(fin_data_r, 7, f"=E{fin_data_r}+F{fin_data_r}").number_format = FMT_EUR_ZERO
    style_range(ws_rev, fin_data_r, 1, 7, border=BORDER_DATA, font=F_DATA)
    for ci in (2, 3):
        ws_rev.cell(fin_data_r, ci).font = F_INPUT
        ws_rev.cell(fin_data_r, ci).fill = FILL_INPUT
    for ci in range(2, 8):
        ws_rev.cell(fin_data_r, ci).alignment = AL_RIGHT
    ws_rev.row_dimensions[fin_data_r].height = 21

    ws_rev.cell(fin_tot_r, 1, "TOTALE RICAVI TRI STAR (Vendita + Finanziari)").alignment = AL_LEFT
    ws_rev.cell(fin_tot_r, 2, f"=B{fin_data_r}").number_format = FMT_BRL_ZERO
    ws_rev.cell(fin_tot_r, 3, f"=J{rev_tot_r}+C{fin_data_r}").number_format = FMT_BRL_ZERO
    ws_rev.cell(fin_tot_r, 4, f"=B{fin_tot_r}+C{fin_tot_r}").number_format = FMT_BRL_ZERO
    ws_rev.cell(fin_tot_r, 5, f"=B{fin_tot_r}/'P&L Globale'!$C$6").number_format = FMT_EUR_ZERO
    ws_rev.cell(fin_tot_r, 6, f"=C{fin_tot_r}/'P&L Globale'!$C$6").number_format = FMT_EUR_ZERO
    ws_rev.cell(fin_tot_r, 7, f"=E{fin_tot_r}+F{fin_tot_r}").number_format = FMT_EUR_ZERO
    style_range(ws_rev, fin_tot_r, 1, 7, fill=FILL_TOTAL, border=BORDER_TOTAL, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_rev.cell(fin_tot_r, ci).alignment = AL_RIGHT
    ws_rev.row_dimensions[fin_tot_r].height = 23

    # Table 3: kWh
    ws_rev.merge_cells(f"A{kwh_sec_r}:G{kwh_sec_r}")
    ws_rev.cell(kwh_sec_r, 1, "3. ENERGIA INIETTATA MENSILE PER IMPIANTO (kWh — deduplicato JM 07/2026)").font = F_SUBSEC
    style_range(ws_rev, kwh_sec_r, 1, 7, fill=FILL_TEAL_BG, border=BORDER_SUBTOTAL)
    ws_rev.row_dimensions[kwh_sec_r].height = 22

    kwh_headers = ["Competenza"] + [lbl.replace(" — ", "\n") for lbl, _, _ in PLANT_COLS] + ["Totale Mese\n(kWh)"]
    for ci, h in enumerate(kwh_headers, start=1):
        cell = ws_rev.cell(kwh_hdr_r, ci, h)
        cell.font = F_TBL_HDR
        cell.fill = FILL_TEAL_DARK
        cell.alignment = AL_CENTER
        cell.border = BORDER_DATA
    ws_rev.row_dimensions[kwh_hdr_r].height = 36

    for idx, rr in enumerate(rev_rows):
        kr = kwh_start_r + idx
        fill = FILL_ZEBRA if idx % 2 == 1 else None
        ws_rev.cell(kr, 1, rr["period"]).alignment = AL_CENTER
        for pi, val in enumerate(rr["kwhs"]):
            ws_rev.cell(kr, 2 + pi, val).number_format = FMT_INT
        ws_rev.cell(kr, 7, f"=SUM(B{kr}:F{kr})").number_format = FMT_INT
        style_range(ws_rev, kr, 1, 7, fill=fill, border=BORDER_DATA, font=F_DATA)
        ws_rev.cell(kr, 1).font = F_DATA_BOLD
        ws_rev.cell(kr, 7).font = F_DATA_BOLD
        for ci in range(2, 8):
            ws_rev.cell(kr, ci).alignment = AL_RIGHT
        ws_rev.row_dimensions[kr].height = 20

    kwh_end_r = kwh_start_r + len(rev_rows) - 1
    kwh_tot_r = kwh_end_r + 1
    ws_rev.cell(kwh_tot_r, 1, "TOTALE kWh 2026")
    for ci in range(2, 8):
        col_l = get_column_letter(ci)
        ws_rev.cell(kwh_tot_r, ci, f"=SUM({col_l}{kwh_start_r}:{col_l}{kwh_end_r})").number_format = FMT_KWH
    style_range(ws_rev, kwh_tot_r, 1, 7, fill=FILL_TOTAL, border=BORDER_TOTAL, font=F_DATA_BOLD)
    ws_rev.cell(kwh_tot_r, 1).alignment = AL_CENTER
    for ci in range(2, 8):
        ws_rev.cell(kwh_tot_r, ci).alignment = AL_RIGHT
    ws_rev.row_dimensions[kwh_tot_r].height = 23

    rev_widths = {1: 42, 2: 16, 3: 17, 4: 18, 5: 20, 6: 18, 7: 21, 8: 22, 9: 21, 10: 17, 11: 16}
    for ci, w in rev_widths.items():
        ws_rev.column_dimensions[get_column_letter(ci)].width = w
    ws_rev.freeze_panes = "B6"
    setup_print(ws_rev, landscape=True)

    # ------------------------------------------------------------------
    # SHEET 3: COSTI TRI STAR
    # ------------------------------------------------------------------
    build_banner(
        ws_cost,
        16,
        "TRI STAR ENERBRAS ONE SCP — COSTI CONSUNTIVI APP TRISTAR E PRO-MEMORIA IMPIANTI",
        "Tabella 1: Consuntivo ufficiale App TriStar (alimenta 'P&L Globale', celle blu editabili con segno negativo -) | Tabella 2: Pro-memoria contratti & CAPEX da Impianti Tri Star.xlsx",
        fill=PatternFill("solid", fgColor="92400E"),
    )

    # Table 1: Official TriStar App Actual Costs
    ws_cost.merge_cells("A4:F4")
    ws_cost.cell(4, 1, "1. CONSUNTIVO COSTI TRI STAR (FONTE: CONTO ECONOMICO APP TRISTAR — ALIMENTA 'P&L GLOBALE')").font = F_SUBSEC
    style_range(ws_cost, 4, 1, 6, fill=PatternFill("solid", fgColor="FEF3C7"), border=BORDER_SUBTOTAL)
    ws_cost.row_dimensions[4].height = 22

    ws_cost.merge_cells("A5:F5")
    cn = ws_cost.cell(
        5,
        1,
        "Istruzioni: le celle in blu contengono i costi consuntivi dell'App TriStar (segno negativo). Eventuali future variazioni si aggiornano automaticamente nel foglio 'P&L Globale'.",
    )
    cn.font = F_NOTE
    cn.fill = FILL_ALERT
    cn.alignment = AL_LEFT
    style_range(ws_cost, 5, 1, 6, fill=FILL_ALERT, border=BORDER_DATA)
    ws_cost.row_dimensions[5].height = 19

    t1_hdr_r = 6
    t1_headers = ["Categoria / Voce di Costo", "2025 (R$)", "2026 (R$)", "Totale 2025-2026 (R$)", "Totale (€)", "Note / Fonte"]
    for ci, h in enumerate(t1_headers, start=1):
        c = ws_cost.cell(t1_hdr_r, ci, h)
        c.font = F_TBL_HDR
        c.fill = PatternFill("solid", fgColor="B45309")
        c.alignment = AL_CENTER
        c.border = BORDER_DATA
    ws_cost.row_dimensions[t1_hdr_r].height = 26

    # Rows 7..14
    t1_row_map = {}

    def add_cost_input_row(r, key, label, v25, v26, note, zebra=False):
        t1_row_map[key] = r
        ws_cost.cell(r, 1, label).alignment = AL_LEFT
        ws_cost.cell(r, 2, v25).number_format = FMT_BRL_ZERO
        ws_cost.cell(r, 3, v26).number_format = FMT_BRL_ZERO
        ws_cost.cell(r, 4, f"=B{r}+C{r}").number_format = FMT_BRL_ZERO
        ws_cost.cell(r, 5, f"=D{r}/'P&L Globale'!$C$6").number_format = FMT_EUR_ZERO
        ws_cost.cell(r, 6, note).alignment = AL_LEFT
        style_range(ws_cost, r, 1, 6, fill=FILL_ZEBRA if zebra else None, border=BORDER_DATA, font=F_DATA)
        ws_cost.cell(r, 2).font = F_INPUT
        ws_cost.cell(r, 2).fill = FILL_INPUT
        ws_cost.cell(r, 3).font = F_INPUT
        ws_cost.cell(r, 3).fill = FILL_INPUT
        for ci in range(2, 6):
            ws_cost.cell(r, ci).alignment = AL_RIGHT
        ws_cost.cell(r, 6).font = F_NOTE
        ws_cost.row_dimensions[r].height = 20

    add_cost_input_row(7, "contabilita", "Amministrativi — Contabilità", -800.00, -13726.37, "Consuntivo App TriStar (commercialista / contabilità Brasile)")
    add_cost_input_row(8, "seguro", "Amministrativi — Seguro (Assicurazioni)", 0.00, -5771.46, "Consuntivo App TriStar (assicurazioni impianti)", zebra=True)

    # Row 9: Amministrativi Totale subtotal
    t1_row_map["amm_tot"] = 9
    ws_cost.cell(9, 1, "Amministrativi Totale").alignment = AL_LEFT
    ws_cost.cell(9, 2, "=SUM(B7:B8)").number_format = FMT_BRL_ZERO
    ws_cost.cell(9, 3, "=SUM(C7:C8)").number_format = FMT_BRL_ZERO
    ws_cost.cell(9, 4, "=B9+C9").number_format = FMT_BRL_ZERO
    ws_cost.cell(9, 5, "=D9/'P&L Globale'!$C$6").number_format = FMT_EUR_ZERO
    ws_cost.cell(9, 6, "Subtotale Contabilità + Seguro").alignment = AL_LEFT
    style_range(ws_cost, 9, 1, 6, fill=PatternFill("solid", fgColor="FEF3C7"), border=BORDER_SUBTOTAL, font=F_DATA_BOLD)
    for ci in range(2, 6):
        ws_cost.cell(9, ci).alignment = AL_RIGHT
    ws_cost.cell(9, 6).font = F_NOTE
    ws_cost.row_dimensions[9].height = 21

    add_cost_input_row(10, "impostos", "Impostos (Imposte Brasile)", 0.00, -12733.28, "Consuntivo App TriStar (imposte e tasse Brasile)")
    add_cost_input_row(11, "legali", "Legali (Spese Legali)", -12800.00, 0.00, "Consuntivo App TriStar (costi legali / costituzione)", zebra=True)
    add_cost_input_row(12, "locativi", "Locativi (Affitti Terreni / Impianti)", -1800.00, -39750.00, "Consuntivo App TriStar (canoni affitto effettivamente rilevati)")
    add_cost_input_row(13, "altri", "Altri Costi Tri Star (editabile)", 0.00, 0.00, "Riga libera per eventuali altri costi consuntivi", zebra=True)

    # Row 14: TOTALE COSTI TRI STAR (no double counting!)
    t1_tot_r = 14
    t1_row_map["totale"] = t1_tot_r
    ws_cost.cell(t1_tot_r, 1, "TOTALE COSTI TRI STAR").alignment = AL_LEFT
    ws_cost.cell(t1_tot_r, 2, "=B9+B10+B11+B12+B13").number_format = FMT_BRL_ZERO
    ws_cost.cell(t1_tot_r, 3, "=C9+C10+C11+C12+C13").number_format = FMT_BRL_ZERO
    ws_cost.cell(t1_tot_r, 4, f"=B{t1_tot_r}+C{t1_tot_r}").number_format = FMT_BRL_ZERO
    ws_cost.cell(t1_tot_r, 5, f"=D{t1_tot_r}/'P&L Globale'!$C$6").number_format = FMT_EUR_ZERO
    ws_cost.cell(t1_tot_r, 6, "Riconciliato al centesimo con App TriStar (-R$ 87.381,11)").alignment = AL_LEFT
    style_range(ws_cost, t1_tot_r, 1, 6, fill=FILL_TOTAL, border=BORDER_TOTAL, font=F_DATA_BOLD)
    for ci in range(2, 6):
        ws_cost.cell(t1_tot_r, ci).alignment = AL_RIGHT
    ws_cost.cell(t1_tot_r, 6).font = F_NOTE
    ws_cost.row_dimensions[t1_tot_r].height = 24

    # Table 2: Pro-Memoria 12 Plants CAPEX & Contractual Rents
    p_sec_r = 16
    ws_cost.merge_cells(f"A{p_sec_r}:P{p_sec_r}")
    ws_cost.cell(
        p_sec_r,
        1,
        "2. PRO-MEMORIA CONTRATTI AFFITTI E CAPEX 12 IMPIANTI (da Impianti Tri Star.xlsx — nel P&L prevalgono i Locativi consuntivi App TriStar: -R$ 41.550,00)",
    ).font = F_SUBSEC
    style_range(ws_cost, p_sec_r, 1, 16, fill=FILL_SLATE_BG, border=BORDER_SUBTOTAL)
    ws_cost.row_dimensions[p_sec_r].height = 22

    p_hdr_r = 17
    cost_headers = [
        "Impianto",
        "Codice",
        "Sito / Nome",
        "Stato",
        "CAPEX\n(R$)",
        "Locatore",
        "Data Inizio\n(Dal)",
        "Affitto Mensile\n(R$)",
        "Internet Mensile\n(R$)",
        "Mesi\n2025",
        "Mesi\n2026",
        "Affitto 2025\n(R$)",
        "Affitto 2026\n(R$)",
        "Internet 2025\n(R$)",
        "Internet 2026\n(R$)",
        "Totale 2025-2026\n(R$)",
    ]
    for ci, h in enumerate(cost_headers, start=1):
        cell = ws_cost.cell(p_hdr_r, ci, h)
        cell.font = F_TBL_HDR
        cell.fill = FILL_NAVY_MED
        cell.alignment = AL_CENTER
        cell.border = BORDER_DATA
    ws_cost.row_dimensions[p_hdr_r].height = 34

    p_start_r = 18
    for idx, p in enumerate(plants):
        r = p_start_r + idx
        fill = FILL_ZEBRA if idx % 2 == 1 else None
        ws_cost.cell(r, 1, p["impianto"])
        ws_cost.cell(r, 2, p["codice"])
        ws_cost.cell(r, 3, p["nome"])
        ws_cost.cell(r, 4, p["stato"])
        ws_cost.cell(r, 5, p["capex"]).number_format = FMT_BRL
        ws_cost.cell(r, 6, p["locatore"])
        ws_cost.cell(r, 7, p["dal"])
        ws_cost.cell(r, 8, p["affitto"]).number_format = FMT_BRL_ZERO
        ws_cost.cell(r, 9, p["internet"]).number_format = FMT_BRL_ZERO
        ws_cost.cell(r, 10, p["mesi_2025"]).number_format = FMT_INT
        ws_cost.cell(r, 11, p["mesi_2026"]).number_format = FMT_INT
        ws_cost.cell(r, 12, f"=-H{r}*J{r}").number_format = FMT_BRL
        ws_cost.cell(r, 13, f"=-H{r}*K{r}").number_format = FMT_BRL
        ws_cost.cell(r, 14, f"=-I{r}*J{r}").number_format = FMT_BRL
        ws_cost.cell(r, 15, f"=-I{r}*K{r}").number_format = FMT_BRL
        ws_cost.cell(r, 16, f"=SUM(L{r}:O{r})").number_format = FMT_BRL

        style_range(ws_cost, r, 1, 16, fill=fill, border=BORDER_DATA, font=F_DATA)
        ws_cost.cell(r, 1).font = F_DATA_BOLD
        ws_cost.cell(r, 1).alignment = AL_LEFT
        ws_cost.cell(r, 2).alignment = AL_CENTER
        ws_cost.cell(r, 3).alignment = AL_LEFT
        ws_cost.cell(r, 4).alignment = AL_CENTER
        ws_cost.cell(r, 5).alignment = AL_RIGHT
        ws_cost.cell(r, 6).alignment = AL_LEFT
        ws_cost.cell(r, 7).alignment = AL_CENTER
        ws_cost.cell(r, 8).alignment = AL_RIGHT
        ws_cost.cell(r, 9).alignment = AL_RIGHT
        ws_cost.cell(r, 10).alignment = AL_CENTER
        ws_cost.cell(r, 11).alignment = AL_CENTER
        for ci in range(12, 17):
            ws_cost.cell(r, ci).alignment = AL_RIGHT
        ws_cost.cell(r, 16).font = F_DATA_BOLD
        ws_cost.row_dimensions[r].height = 20

    p_end_r = p_start_r + len(plants) - 1  # Row 29
    p_tot_r = p_end_r + 1  # Row 30
    ws_cost.cell(p_tot_r, 1, "PRO-MEMORIA TOTALE CONTRATTI & CAPEX (12 Usine)")
    ws_cost.merge_cells(f"A{p_tot_r}:D{p_tot_r}")
    ws_cost.cell(p_tot_r, 5, f"=SUM(E{p_start_r}:E{p_end_r})").number_format = FMT_BRL_ZERO
    ws_cost.cell(p_tot_r, 8, f"=SUM(H{p_start_r}:H{p_end_r})").number_format = FMT_BRL_ZERO
    ws_cost.cell(p_tot_r, 9, f"=SUM(I{p_start_r}:I{p_end_r})").number_format = FMT_BRL_ZERO
    for ci in range(12, 17):
        col_l = get_column_letter(ci)
        ws_cost.cell(p_tot_r, ci, f"=SUM({col_l}{p_start_r}:{col_l}{p_end_r})").number_format = FMT_BRL_ZERO
    style_range(ws_cost, p_tot_r, 1, 16, fill=FILL_SLATE_BG, border=BORDER_TOTAL, font=F_DATA_BOLD)
    ws_cost.cell(p_tot_r, 1).alignment = AL_RIGHT
    for ci in (5, 8, 9, 12, 13, 14, 15, 16):
        ws_cost.cell(p_tot_r, ci).alignment = AL_RIGHT
    ws_cost.row_dimensions[p_tot_r].height = 23

    # Pro-memoria Banco XP fees note
    fee_xp_2025 = round(sum(t["fee_xp_brl"] for t in transfers if t["year"] == 2025), 2)
    fee_xp_2026 = round(sum(t["fee_xp_brl"] for t in transfers if t["year"] == 2026), 2)
    ws_cost.merge_cells(f"A{p_tot_r+1}:P{p_tot_r+1}")
    xp_note = ws_cost.cell(
        p_tot_r + 1,
        1,
        f"Pro-memoria spese bancarie Brasile Banco XP su bonifici OP.01–05 (da TRANSFERTS.xlsx): 2025 = R$ {fee_xp_2025:,.2f} | 2026 = R$ {fee_xp_2026:,.2f} | Totale = R$ {fee_xp_2025+fee_xp_2026:,.2f}.",
    )
    xp_note.font = F_NOTE
    xp_note.alignment = AL_LEFT
    ws_cost.row_dimensions[p_tot_r + 1].height = 18

    cost_widths = {
        1: 42, 2: 14, 3: 18, 4: 20, 5: 16, 6: 46,
        7: 13, 8: 15, 9: 15, 10: 9, 11: 9,
        12: 15, 13: 15, 14: 14, 15: 14, 16: 18,
    }
    for ci, w in cost_widths.items():
        ws_cost.column_dimensions[get_column_letter(ci)].width = w
    ws_cost.freeze_panes = "A7"
    setup_print(ws_cost, landscape=True)

    # ------------------------------------------------------------------
    # SHEET 5: COSTI GREEN ENERBRAS (stile gemello di 'Costi Tri Star')
    # ------------------------------------------------------------------
    build_banner(
        ws_ge_cost,
        7,
        "GREEN ENERBRAS ONE SCSp — COSTI CONSUNTIVI PCN LUSSEMBURGO E PRO-MEMORIA TRASFERIMENTI",
        "Tabella 1: Consuntivo ufficiale Contabilità SCSp (alimenta 'P&L Globale', celle blu editabili con segno negativo -) | Tabella 2: Pro-memoria trasferimenti EUR → R$ da TRANSFERTS.xlsx",
        fill=FILL_EMERALD_DARK,
    )

    ws_ge_cost.merge_cells("A4:G4")
    ws_ge_cost.cell(4, 1, "1. CONSUNTIVO COSTI GREEN ENERBRAS ONE SCSp (FONTE: CONTABILITÀ PCN LUSSEMBURGO — ALIMENTA 'P&L GLOBALE')").font = F_SUBSEC
    style_range(ws_ge_cost, 4, 1, 7, fill=FILL_EMERALD_BG, border=BORDER_SUBTOTAL)
    ws_ge_cost.row_dimensions[4].height = 22

    ws_ge_cost.merge_cells("A5:G5")
    ge_instr = ws_ge_cost.cell(
        5,
        1,
        "Istruzioni: le celle in blu contengono i costi consuntivi PCN Lussemburgo (valuta nativa €, segno negativo). Eventuali future variazioni si aggiornano automaticamente nel foglio 'P&L Globale'.",
    )
    ge_instr.font = F_NOTE
    ge_instr.alignment = AL_LEFT
    style_range(ws_ge_cost, 5, 1, 7, fill=FILL_ALERT, border=BORDER_DATA)
    ws_ge_cost.row_dimensions[5].height = 19

    ge_t1_hdr_r = 6
    ge_t1_headers = [
        (1, 1, "Conto PCN / Voce di Costo"),
        (2, 2, "2025 (€)"),
        (3, 3, "2026 (€)"),
        (4, 4, "Totale 2025-2026 (€)"),
        (5, 5, "Totale (R$)"),
        (6, 7, "Note / Fonte"),
    ]
    for c_start, c_end, h_txt in ge_t1_headers:
        if c_end > c_start:
            ws_ge_cost.merge_cells(start_row=ge_t1_hdr_r, start_column=c_start, end_row=ge_t1_hdr_r, end_column=c_end)
        c = ws_ge_cost.cell(ge_t1_hdr_r, c_start, h_txt)
        c.font = F_TBL_HDR
        c.fill = FILL_EMERALD_DARK
        c.alignment = AL_CENTER
        style_range(ws_ge_cost, ge_t1_hdr_r, c_start, c_end, fill=FILL_EMERALD_DARK, border=BORDER_DATA)
    ws_ge_cost.row_dimensions[ge_t1_hdr_r].height = 26

    ge_cost_row_map = {}

    def add_ge_cost_input_row(r, key, label, v25, v26, note, zebra=False):
        ge_cost_row_map[key] = r
        ws_ge_cost.merge_cells(start_row=r, start_column=6, end_row=r, end_column=7)
        ws_ge_cost.cell(r, 1, label).alignment = AL_LEFT
        ws_ge_cost.cell(r, 2, v25).number_format = FMT_EUR_ZERO
        ws_ge_cost.cell(r, 3, v26).number_format = FMT_EUR_ZERO
        ws_ge_cost.cell(r, 4, f"=B{r}+C{r}").number_format = FMT_EUR_ZERO
        ws_ge_cost.cell(r, 5, f"=D{r}*'P&L Globale'!$C$6").number_format = FMT_BRL_ZERO
        ws_ge_cost.cell(r, 6, note).alignment = AL_LEFT
        style_range(ws_ge_cost, r, 1, 7, fill=FILL_ZEBRA if zebra else None, border=BORDER_DATA, font=F_DATA)
        ws_ge_cost.cell(r, 2).font = F_INPUT
        ws_ge_cost.cell(r, 2).fill = FILL_INPUT
        ws_ge_cost.cell(r, 3).font = F_INPUT
        ws_ge_cost.cell(r, 3).fill = FILL_INPUT
        for ci in range(2, 6):
            ws_ge_cost.cell(r, ci).alignment = AL_RIGHT
        ws_ge_cost.cell(r, 6).font = F_NOTE
        ws_ge_cost.row_dimensions[r].height = 21

    def get_ge_pcn(code):
        entry = ge_cost_summary.get(code, {2025: 0.0, 2026: 0.0, "cnt": 0, "total": 0.0})
        return entry[2025], entry[2026], entry["cnt"]

    v25_61333, v26_61333, cnt_61333 = get_ge_pcn("61333")
    v25_6135000, v26_6135000, cnt_6135000 = get_ge_pcn("6135000")
    v25_6188000, v26_6188000, cnt_6188000 = get_ge_pcn("6188000")
    v25_6511200, v26_6511200, cnt_6511200 = get_ge_pcn("6511200")

    add_ge_cost_input_row(
        7,
        "61333",
        "61333 - Frais de compte banque (Banque de Luxembourg)",
        v25_61333,
        v26_61333,
        f"{cnt_61333} scritture — Tenuta conto e commissioni bonifici (Banque de Luxembourg)",
    )
    add_ge_cost_input_row(
        8,
        "6135000",
        "6135000 - Frais d'actes notariés et assimilés",
        v25_6135000,
        v26_6135000,
        f"{cnt_6135000} scritture — RCS, RBE, apostille e legalizzazioni (Notaire Schaeffer)",
        zebra=True,
    )
    add_ge_cost_input_row(
        9,
        "6188000",
        "6188000 - Honoraires et commissions (Participation Fee 2%)",
        v25_6188000,
        v26_6188000,
        f"{cnt_6188000} scritture — New Life Sàrl (013/2026 + 014/2026, netto extourne +341,88 € Zaniboni)",
    )
    add_ge_cost_input_row(
        10,
        "6511200",
        "6511200 - TVA non récupérable",
        v25_6511200,
        v26_6511200,
        f"{cnt_6511200} scritture — IVA Lussemburgo 17% non recuperabile su fatture/atti",
        zebra=True,
    )
    add_ge_cost_input_row(
        11,
        "altri",
        "Altri Costi / Accantonamenti Green Enerbras (editabile)",
        0.00,
        0.00,
        "Riga libera per eventuali altri costi consuntivi o accantonamenti (segno -)",
    )

    ge_cost_tot_r = 12
    ge_cost_row_map["totale"] = ge_cost_tot_r
    ws_ge_cost.merge_cells(start_row=ge_cost_tot_r, start_column=6, end_row=ge_cost_tot_r, end_column=7)
    ws_ge_cost.cell(ge_cost_tot_r, 1, "TOTALE COSTI GREEN ENERBRAS ONE SCSp").alignment = AL_LEFT
    ws_ge_cost.cell(ge_cost_tot_r, 2, "=SUM(B7:B11)").number_format = FMT_EUR_ZERO
    ws_ge_cost.cell(ge_cost_tot_r, 3, "=SUM(C7:C11)").number_format = FMT_EUR_ZERO
    ws_ge_cost.cell(ge_cost_tot_r, 4, f"=B{ge_cost_tot_r}+C{ge_cost_tot_r}").number_format = FMT_EUR_ZERO
    ws_ge_cost.cell(ge_cost_tot_r, 5, f"=D{ge_cost_tot_r}*'P&L Globale'!$C$6").number_format = FMT_BRL_ZERO
    ws_ge_cost.cell(
        ge_cost_tot_r,
        6,
        "Riconciliato al centesimo con P&L Contabilità SCSp (-7.034,03 € = Classe 6 -7.375,91 € + Extourne +341,88 €)",
    ).alignment = AL_LEFT
    style_range(ws_ge_cost, ge_cost_tot_r, 1, 7, fill=FILL_TOTAL, border=BORDER_TOTAL, font=F_DATA_BOLD)
    for ci in range(2, 6):
        ws_ge_cost.cell(ge_cost_tot_r, ci).alignment = AL_RIGHT
    ws_ge_cost.cell(ge_cost_tot_r, 6).font = F_NOTE
    ws_ge_cost.row_dimensions[ge_cost_tot_r].height = 25

    ws_ge_cost.row_dimensions[13].height = 10

    # Table 2: Historical Transfers Memo (Rows 14..21)
    tr_sec_r = 14
    ws_ge_cost.merge_cells(f"A{tr_sec_r}:G{tr_sec_r}")
    ws_ge_cost.cell(
        tr_sec_r,
        1,
        "2. PRO-MEMORIA TRASFERIMENTI EUR → R$ (CAMBI STORICI SOLO INFORMATIVI — NON USATI PER P&L)",
    ).font = F_SUBSEC
    style_range(ws_ge_cost, tr_sec_r, 1, 7, fill=FILL_SLATE_BG, border=BORDER_SUBTOTAL)
    ws_ge_cost.row_dimensions[tr_sec_r].height = 22

    tr_hdr_r = tr_sec_r + 1  # Row 15
    tr_headers = [
        "Operazione",
        "Data",
        "Destinatario",
        "EUR Trasferiti\n(€)",
        "Cambio Storico\nEffettivo",
        "R$ Accreditati Netti\n(Banco XP)",
        "Spese Banca XP\nBrasile (R$)",
    ]
    for ci, h in enumerate(tr_headers, start=1):
        c = ws_ge_cost.cell(tr_hdr_r, ci, h)
        c.font = F_TBL_HDR
        c.fill = FILL_NAVY_MED
        c.alignment = AL_CENTER
        c.border = BORDER_DATA
    ws_ge_cost.row_dimensions[tr_hdr_r].height = 30

    tr_start_r = tr_hdr_r + 1  # Row 16
    for idx, tr in enumerate(transfers):
        r = tr_start_r + idx
        fill = FILL_ZEBRA if idx % 2 == 1 else None
        ws_ge_cost.cell(r, 1, tr["op"]).alignment = AL_CENTER
        ws_ge_cost.cell(r, 2, tr["date"]).alignment = AL_CENTER
        ws_ge_cost.cell(r, 3, tr["recipient"]).alignment = AL_LEFT
        ws_ge_cost.cell(r, 4, tr["eur"]).number_format = FMT_EUR_ZERO
        ws_ge_cost.cell(r, 5, tr["rate"]).number_format = FMT_RATE
        ws_ge_cost.cell(r, 6, tr["brl_net"]).number_format = FMT_BRL_ZERO
        ws_ge_cost.cell(r, 7, tr["fee_xp_brl"]).number_format = FMT_BRL_ZERO
        style_range(ws_ge_cost, r, 1, 7, fill=fill, border=BORDER_DATA, font=F_DATA)
        ws_ge_cost.cell(r, 4).alignment = AL_RIGHT
        ws_ge_cost.cell(r, 5).alignment = AL_CENTER
        ws_ge_cost.cell(r, 6).alignment = AL_RIGHT
        ws_ge_cost.cell(r, 7).alignment = AL_RIGHT
        ws_ge_cost.row_dimensions[r].height = 20

    tr_end_r = tr_start_r + len(transfers) - 1  # Row 20
    tr_tot_r = tr_end_r + 1  # Row 21
    ws_ge_cost.merge_cells(f"A{tr_tot_r}:C{tr_tot_r}")
    ws_ge_cost.cell(tr_tot_r, 1, "TOTALE / CAMBIO MEDIO PONDERATO TRASFERIMENTI")
    ws_ge_cost.cell(tr_tot_r, 4, f"=SUM(D{tr_start_r}:D{tr_end_r})").number_format = FMT_EUR_ZERO
    ws_ge_cost.cell(tr_tot_r, 5, f"=IF(D{tr_tot_r}=0,0,F{tr_tot_r}/D{tr_tot_r})").number_format = FMT_RATE
    ws_ge_cost.cell(tr_tot_r, 6, f"=SUM(F{tr_start_r}:F{tr_end_r})").number_format = FMT_BRL_ZERO
    ws_ge_cost.cell(tr_tot_r, 7, f"=SUM(G{tr_start_r}:G{tr_end_r})").number_format = FMT_BRL_ZERO
    style_range(ws_ge_cost, tr_tot_r, 1, 7, fill=FILL_TOTAL, border=BORDER_TOTAL, font=F_DATA_BOLD)
    ws_ge_cost.cell(tr_tot_r, 1).alignment = AL_RIGHT
    ws_ge_cost.cell(tr_tot_r, 4).alignment = AL_RIGHT
    ws_ge_cost.cell(tr_tot_r, 5).alignment = AL_CENTER
    ws_ge_cost.cell(tr_tot_r, 6).alignment = AL_RIGHT
    ws_ge_cost.cell(tr_tot_r, 7).alignment = AL_RIGHT
    ws_ge_cost.row_dimensions[tr_tot_r].height = 23

    ge_cost_widths = {1: 48, 2: 16, 3: 24, 4: 20, 5: 19, 6: 22, 7: 34}
    for ci, w in ge_cost_widths.items():
        ws_ge_cost.column_dimensions[get_column_letter(ci)].width = w
    ws_ge_cost.freeze_panes = "A7"
    setup_print(ws_ge_cost, landscape=True)

    # ------------------------------------------------------------------
    # SHEET 2: DISTRIBUZIONE (pro-rata temporis Capitale × Giorni)
    # ------------------------------------------------------------------
    build_banner(
        ws_dist,
        10,
        "GREEN ENERBRAS ONE SCSp — DISTRIBUZIONE UTILI AI SOCI (PRO-RATA CAPITALE × GIORNI)",
        "Ripartizione proporzionale alle quote versate e ai giorni effettivi di investimento al 31/12/2026 | Collegato a 'P&L Globale'!$G$64",
        fill=FILL_NAVY_MED,
    )

    # Parameters & Summary Box (Rows 4–9)
    ws_dist.merge_cells("A4:J4")
    ws_dist.cell(4, 1, "PARAMETRI DI DISTRIBUZIONE E RIEPILOGO RISULTATO").font = F_SUBSEC
    style_range(ws_dist, 4, 1, 10, fill=FILL_TOTAL, border=BORDER_SUBTOTAL)
    ws_dist.row_dimensions[4].height = 21

    ws_dist.merge_cells("A5:C5")
    ws_dist.cell(5, 1, "Parametro").font = F_DATA_BOLD
    ws_dist.cell(5, 4, "Valore").font = F_DATA_BOLD
    ws_dist.merge_cells("E5:J5")
    ws_dist.cell(5, 5, "Nota / Fonte").font = F_DATA_BOLD
    style_range(ws_dist, 5, 1, 10, fill=FILL_SLATE_BG, border=BORDER_DATA)
    ws_dist.cell(5, 4).alignment = AL_CENTER
    ws_dist.row_dimensions[5].height = 19

    dist_params = [
        (
            6,
            "Data di Chiusura / Riferimento Calcolo Giorni",
            datetime.date(2026, 12, 31),
            FMT_DATE,
            "Data finale per il calcolo dei giorni di godimento di ogni versamento (cella blu modificabile).",
            True,
            FILL_PARAM,
            F_INPUT_BOLD,
            AL_CENTER,
        ),
        (
            7,
            "Risultato Netto Globale di Competenza GE",
            "='P&L Globale'!G53",
            FMT_EUR_ZERO,
            "Utile netto consolidato 2025–2026 da 'P&L Globale'!G53.",
            False,
            FILL_PARAM,
            F_DATA_BOLD,
            AL_RIGHT,
        ),
        (
            8,
            "Utile Destinato a Distribuzione ai Soci",
            "='P&L Globale'!G64",
            FMT_EUR_ZERO,
            "Importo deliberato per distribuzione ai Soci Commanditaires da 'P&L Globale'!G64.",
            False,
            FILL_EMERALD_BG,
            F_DATA_BOLD,
            AL_RIGHT,
        ),
        (
            9,
            "Accantonamento a Riserva",
            "='P&L Globale'!G65",
            FMT_EUR_ZERO,
            "Quota non distribuita accantonata a riserva da 'P&L Globale'!G65.",
            False,
            FILL_PARAM,
            F_DATA_BOLD,
            AL_RIGHT,
        ),
    ]
    for r, label, val, num_fmt, note, is_input, row_fill, val_font, val_align in dist_params:
        ws_dist.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)
        ws_dist.merge_cells(start_row=r, start_column=5, end_row=r, end_column=10)
        ws_dist.cell(r, 1, label).alignment = AL_LEFT
        c_val = ws_dist.cell(r, 4, val)
        c_val.number_format = num_fmt
        ws_dist.cell(r, 5, note).alignment = AL_LEFT
        style_range(ws_dist, r, 1, 10, fill=row_fill, border=BORDER_DATA, font=F_DATA)
        ws_dist.cell(r, 1).font = F_DATA_BOLD
        c_val.font = val_font
        c_val.alignment = val_align
        if is_input:
            c_val.fill = FILL_INPUT
        ws_dist.cell(r, 5).font = F_NOTE
        ws_dist.row_dimensions[r].height = 20

    ws_dist.row_dimensions[10].height = 10

    # Table 1: Summary by Partner (Rows 11–22)
    ws_dist.merge_cells("A11:J11")
    ws_dist.cell(11, 1, "1. RIEPILOGO DISTRIBUZIONE UTILI PER SOCIO (ASSOCIÉS COMMANDITAIRES)").font = F_SUBSEC
    style_range(ws_dist, 11, 1, 10, fill=FILL_TOTAL, border=BORDER_SUBTOTAL)
    ws_dist.row_dimensions[11].height = 22

    dist_t1_headers = [
        "Nr",
        "Socio\n(Associé Commanditaire)",
        "Capitale Versato\n(€)",
        "Quota Nominale\n(%)",
        "Giorni Medi\nPonderati",
        "Ponderazione\n(€ × Giorni)",
        "Quota Ponderata\n(%)",
        "Utile Attribuito\n(€)",
        "Rendimento Effettivo\nPeriodo (%)",
        "Rendimento Annualizzato\n(Base 365 gg)",
    ]
    for ci, h in enumerate(dist_t1_headers, start=1):
        c = ws_dist.cell(12, ci, h)
        c.font = F_TBL_HDR
        c.fill = FILL_NAVY
        c.alignment = AL_CENTER
        c.border = BORDER_DATA
    ws_dist.row_dimensions[12].height = 32

    partners_list = [
        (1, "Edoardo TUBIA"),
        (2, "Silvia TUBIA"),
        (3, "Stefano BERTOZZI"),
        (4, "Maria DE MIGUEL BELLVIS"),
        (5, "Salvatore DESIDERIO"),
        (6, "Enrico TUBIA"),
        (7, "Greta ZANIBONI"),
        (8, "Marco STERZI"),
        (9, "Giovanni MILETTI"),
    ]

    d_t2_start = 27
    d_t2_end = 38
    d_t2_tot = 39

    d_t1_start = 13
    d_t1_end = 21
    d_t1_tot = 22

    for idx, (nr, name) in enumerate(partners_list):
        r = d_t1_start + idx
        zebra_fill = FILL_ZEBRA if idx % 2 == 1 else None
        ws_dist.cell(r, 1, nr)
        ws_dist.cell(r, 2, name)
        ws_dist.cell(r, 3, f"=SUMIF($B${d_t2_start}:$B${d_t2_end},B{r},$C${d_t2_start}:$C${d_t2_end})").number_format = FMT_EUR_ZERO
        ws_dist.cell(r, 4, f"=IF($C${d_t1_tot}=0,0,C{r}/$C${d_t1_tot})").number_format = FMT_PCT
        ws_dist.cell(r, 5, f"=IF(C{r}=0,0,F{r}/C{r})").number_format = FMT_DEC1
        ws_dist.cell(r, 6, f"=SUMIF($B${d_t2_start}:$B${d_t2_end},B{r},$F${d_t2_start}:$F${d_t2_end})").number_format = FMT_INT
        ws_dist.cell(r, 7, f"=IF($F${d_t1_tot}=0,0,F{r}/$F${d_t1_tot})").number_format = FMT_PCT
        ws_dist.cell(r, 8, f"=$D$8*G{r}").number_format = FMT_EUR_ZERO
        ws_dist.cell(r, 9, f"=IF(C{r}=0,0,H{r}/C{r})").number_format = FMT_PCT
        ws_dist.cell(r, 10, f"=IF(F{r}=0,0,H{r}/F{r}*365)").number_format = FMT_PCT
        style_range(ws_dist, r, 1, 10, fill=zebra_fill, border=BORDER_DATA, font=F_DATA)
        ws_dist.cell(r, 1).alignment = AL_CENTER
        ws_dist.cell(r, 2).alignment = AL_LEFT
        ws_dist.cell(r, 2).font = F_DATA_BOLD
        for ci in range(3, 11):
            ws_dist.cell(r, ci).alignment = AL_RIGHT
        ws_dist.cell(r, 5).alignment = AL_CENTER
        ws_dist.cell(r, 8).font = F_DATA_BOLD
        ws_dist.cell(r, 8).fill = FILL_EMERALD_BG
        ws_dist.row_dimensions[r].height = 20

    # Row 22: Total partners
    ws_dist.merge_cells(f"A{d_t1_tot}:B{d_t1_tot}")
    ws_dist.cell(d_t1_tot, 1, "TOTALE ASSOCIÉS COMMANDITAIRES")
    ws_dist.cell(d_t1_tot, 3, f"=SUM(C{d_t1_start}:C{d_t1_end})").number_format = FMT_EUR_ZERO
    ws_dist.cell(d_t1_tot, 4, f"=SUM(D{d_t1_start}:D{d_t1_end})").number_format = FMT_PCT
    ws_dist.cell(d_t1_tot, 5, f"=IF(C{d_t1_tot}=0,0,F{d_t1_tot}/C{d_t1_tot})").number_format = FMT_DEC1
    ws_dist.cell(d_t1_tot, 6, f"=SUM(F{d_t1_start}:F{d_t1_end})").number_format = FMT_INT
    ws_dist.cell(d_t1_tot, 7, f"=SUM(G{d_t1_start}:G{d_t1_end})").number_format = FMT_PCT
    ws_dist.cell(d_t1_tot, 8, f"=SUM(H{d_t1_start}:H{d_t1_end})").number_format = FMT_EUR_ZERO
    ws_dist.cell(d_t1_tot, 9, f"=IF(C{d_t1_tot}=0,0,H{d_t1_tot}/C{d_t1_tot})").number_format = FMT_PCT
    ws_dist.cell(d_t1_tot, 10, f"=IF(F{d_t1_tot}=0,0,H{d_t1_tot}/F{d_t1_tot}*365)").number_format = FMT_PCT
    style_range(ws_dist, d_t1_tot, 1, 10, fill=FILL_TOTAL, border=BORDER_TOTAL, font=F_DATA_BOLD)
    ws_dist.cell(d_t1_tot, 1).alignment = AL_RIGHT
    for ci in range(3, 11):
        ws_dist.cell(d_t1_tot, ci).alignment = AL_RIGHT
    ws_dist.cell(d_t1_tot, 5).alignment = AL_CENTER
    ws_dist.cell(d_t1_tot, 8).fill = FILL_GLOBAL
    ws_dist.cell(d_t1_tot, 8).font = F_GLOBAL
    ws_dist.row_dimensions[d_t1_tot].height = 24

    # Row 23: Note & Reconciliation check
    ws_dist.merge_cells("A23:G23")
    ws_dist.cell(
        23,
        1,
        "Nota: Il capitale del General Partner NEW LIFE Sàrl (€ 1.000,00 — Associé Commandité) non partecipa alla distribuzione Commanditaires.",
    )
    c_chk = ws_dist.cell(23, 8, f"=H{d_t1_tot}-$D$8")
    c_chk.number_format = FMT_EUR_ZERO
    ws_dist.merge_cells("I23:J23")
    ws_dist.cell(23, 9, "Controllo quadratura (atteso: 0,00 €)")
    style_range(ws_dist, 23, 1, 10, fill=FILL_SLATE_BG, border=BORDER_DATA, font=F_NOTE)
    ws_dist.cell(23, 1).alignment = AL_LEFT
    c_chk.font = F_DATA_BOLD
    c_chk.alignment = AL_RIGHT
    ws_dist.cell(23, 9).alignment = AL_LEFT
    ws_dist.row_dimensions[23].height = 19

    ws_dist.row_dimensions[24].height = 10

    # Table 2: Individual Tranches (Rows 25–39)
    ws_dist.merge_cells("A25:J25")
    ws_dist.cell(25, 1, "2. DETTAGLIO SINGOLI VERSAMENTI (TRANCHE) E CALCOLO GIORNI — CELLE BLU EDITABILI").font = F_SUBSEC
    style_range(ws_dist, 25, 1, 10, fill=FILL_SLATE_BG, border=BORDER_SUBTOTAL)
    ws_dist.row_dimensions[25].height = 22

    dist_t2_headers = [
        "Nr",
        "Socio\n(Associé Commanditaire)",
        "Importo Tranche\n(€)",
        "Data Versamento",
        "Giorni\n(al 31/12/2026)",
        "Ponderazione\n(€ × Giorni)",
        "Peso Tranche\n(%)",
        "Utile Tranche\n(€)",
        "Rendimento\nTranche (%)",
        "Note / Riferimento",
    ]
    for ci, h in enumerate(dist_t2_headers, start=1):
        c = ws_dist.cell(26, ci, h)
        c.font = F_TBL_HDR
        c.fill = FILL_NAVY_MED
        c.alignment = AL_CENTER
        c.border = BORDER_DATA
    ws_dist.row_dimensions[26].height = 32

    tranches = [
        (1, "Edoardo TUBIA", 10000.00, datetime.date(2025, 9, 1), "Tranche 1"),
        (1, "Edoardo TUBIA", 10000.00, datetime.date(2025, 9, 9), "Tranche 2"),
        (1, "Edoardo TUBIA", 20000.00, datetime.date(2025, 10, 1), "Tranche 3"),
        (1, "Edoardo TUBIA", 20000.00, datetime.date(2025, 12, 9), "Tranche 4 (subentro quota E. Zaniboni)"),
        (2, "Silvia TUBIA", 20000.00, datetime.date(2025, 9, 29), "Versamento unico"),
        (3, "Stefano BERTOZZI", 20000.00, datetime.date(2025, 11, 26), "Versamento unico"),
        (4, "Maria DE MIGUEL BELLVIS", 20000.00, datetime.date(2025, 11, 26), "Versamento unico"),
        (5, "Salvatore DESIDERIO", 40000.00, datetime.date(2025, 11, 27), "Versamento unico"),
        (6, "Enrico TUBIA", 20000.00, datetime.date(2025, 12, 3), "Versamento unico"),
        (7, "Greta ZANIBONI", 20000.00, datetime.date(2025, 12, 11), "Versamento unico"),
        (8, "Marco STERZI", 40000.00, datetime.date(2026, 7, 17), "Versamento unico"),
        (9, "Giovanni MILETTI", 20000.00, datetime.date(2026, 7, 17), "Versamento unico"),
    ]

    for idx, (nr, name, amount, dt_val, note_txt) in enumerate(tranches):
        r = d_t2_start + idx
        zebra_fill = FILL_ZEBRA if idx % 2 == 1 else None
        ws_dist.cell(r, 1, nr)
        ws_dist.cell(r, 2, name)
        ws_dist.cell(r, 3, amount).number_format = FMT_EUR_ZERO
        ws_dist.cell(r, 4, dt_val).number_format = FMT_DATE
        ws_dist.cell(r, 5, f"=MAX(0,$D$6-D{r})").number_format = FMT_INT
        ws_dist.cell(r, 6, f"=C{r}*E{r}").number_format = FMT_INT
        ws_dist.cell(r, 7, f"=IF($F${d_t2_tot}=0,0,F{r}/$F${d_t2_tot})").number_format = FMT_PCT
        ws_dist.cell(r, 8, f"=$D$8*G{r}").number_format = FMT_EUR_ZERO
        ws_dist.cell(r, 9, f"=IF(C{r}=0,0,H{r}/C{r})").number_format = FMT_PCT
        ws_dist.cell(r, 10, note_txt)
        style_range(ws_dist, r, 1, 10, fill=zebra_fill, border=BORDER_DATA, font=F_DATA)
        ws_dist.cell(r, 1).alignment = AL_CENTER
        ws_dist.cell(r, 2).alignment = AL_LEFT
        ws_dist.cell(r, 3).font = F_INPUT
        ws_dist.cell(r, 3).fill = FILL_INPUT
        ws_dist.cell(r, 3).alignment = AL_RIGHT
        ws_dist.cell(r, 4).font = F_INPUT
        ws_dist.cell(r, 4).fill = FILL_INPUT
        ws_dist.cell(r, 4).alignment = AL_CENTER
        ws_dist.cell(r, 5).alignment = AL_CENTER
        for ci in range(6, 10):
            ws_dist.cell(r, ci).alignment = AL_RIGHT
        ws_dist.cell(r, 10).alignment = AL_LEFT
        ws_dist.cell(r, 10).font = F_NOTE
        ws_dist.row_dimensions[r].height = 20

    # Row 39: Total Tranches
    ws_dist.merge_cells(f"A{d_t2_tot}:B{d_t2_tot}")
    ws_dist.cell(d_t2_tot, 1, "TOTALE VERSAMENTI (12 TRANCHE)")
    ws_dist.cell(d_t2_tot, 3, f"=SUM(C{d_t2_start}:C{d_t2_end})").number_format = FMT_EUR_ZERO
    ws_dist.cell(d_t2_tot, 4, "-")
    ws_dist.cell(d_t2_tot, 5, f"=IF(C{d_t2_tot}=0,0,F{d_t2_tot}/C{d_t2_tot})").number_format = FMT_DEC1
    ws_dist.cell(d_t2_tot, 6, f"=SUM(F{d_t2_start}:F{d_t2_end})").number_format = FMT_INT
    ws_dist.cell(d_t2_tot, 7, f"=SUM(G{d_t2_start}:G{d_t2_end})").number_format = FMT_PCT
    ws_dist.cell(d_t2_tot, 8, f"=SUM(H{d_t2_start}:H{d_t2_end})").number_format = FMT_EUR_ZERO
    ws_dist.cell(d_t2_tot, 9, f"=IF(C{d_t2_tot}=0,0,H{d_t2_tot}/C{d_t2_tot})").number_format = FMT_PCT
    ws_dist.cell(d_t2_tot, 10, "Quadratura 100% con Tabella 1")
    style_range(ws_dist, d_t2_tot, 1, 10, fill=FILL_TOTAL, border=BORDER_TOTAL, font=F_DATA_BOLD)
    ws_dist.cell(d_t2_tot, 1).alignment = AL_RIGHT
    ws_dist.cell(d_t2_tot, 3).alignment = AL_RIGHT
    ws_dist.cell(d_t2_tot, 4).alignment = AL_CENTER
    ws_dist.cell(d_t2_tot, 5).alignment = AL_CENTER
    for ci in range(6, 10):
        ws_dist.cell(d_t2_tot, ci).alignment = AL_RIGHT
    ws_dist.cell(d_t2_tot, 10).alignment = AL_LEFT
    ws_dist.cell(d_t2_tot, 10).font = F_NOTE
    ws_dist.row_dimensions[d_t2_tot].height = 23

    ws_dist.row_dimensions[40].height = 10

    # Methodology Notes Box (Rows 41–45)
    dist_notes = [
        "NOTE METODOLOGICHE — CALCOLO DISTRIBUZIONE PRO-RATA TEMPORIS:",
        "1. Calcolo giorni di godimento: per ciascun versamento, Giorni = Data di Chiusura ($D$6, default 31/12/2026) − Data Versamento (es. 01/09/2025 → 486 gg; 17/07/2026 → 167 gg).",
        "2. Metodo dei 'numeri' (pro-rata Capitale × Giorni): la ponderazione di ogni tranche è pari a Importo (€) × Giorni. La quota utile attribuita è Utile da Distribuire ($D$8) × (Ponderazione Tranche / Ponderazione Totale).",
        "3. Equità del rendimento: dividendo l'utile attribuito per i 'numeri' e moltiplicando per 365 giorni si ottiene lo stesso rendimento annualizzato uniforme per tutti i soci (base 365 gg), proporzionale sia alla quota sia al tempo effettivo di permanenza del capitale.",
        "4. Subentro quota e GP: la tranche 4 di Edoardo TUBIA (€ 20.000,00) mantiene la data di versamento originaria della quota subentrata da Elisa Zaniboni (09/12/2025). Il capitale del General Partner NEW LIFE Sàrl (€ 1.000,00) non partecipa alla ripartizione Commanditaires.",
    ]
    dn_start = 41
    for i, line in enumerate(dist_notes):
        rr = dn_start + i
        ws_dist.merge_cells(f"A{rr}:J{rr}")
        cell = ws_dist.cell(rr, 1, line)
        cell.font = F_DATA_BOLD if i == 0 else F_NOTE
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
        style_range(ws_dist, rr, 1, 10, fill=FILL_ALERT)
        ws_dist.row_dimensions[rr].height = 18 if i == 0 else 25
    dn_end = dn_start + len(dist_notes) - 1
    for rr in range(dn_start, dn_end + 1):
        for cc in range(1, 11):
            ws_dist.cell(rr, cc).border = Border(
                top=THIN_DARK if rr == dn_start else None,
                bottom=THIN_DARK if rr == dn_end else None,
                left=THIN_DARK if cc == 1 else None,
                right=THIN_DARK if cc == 10 else None,
            )

    dist_widths = {1: 6, 2: 28, 3: 18, 4: 16, 5: 16, 6: 19, 7: 16, 8: 18, 9: 17, 10: 36}
    for ci, w in dist_widths.items():
        ws_dist.column_dimensions[get_column_letter(ci)].width = w
    ws_dist.freeze_panes = "A13"
    setup_print(ws_dist, landscape=True)

    # ------------------------------------------------------------------
    # SHEET 1: P&L GLOBALE
    # ------------------------------------------------------------------
    build_banner(
        ws_pl,
        8,
        "CONTO ECONOMICO CONSUNTIVO GLOBALE (PERDITE E PROFITTI)",
        "TRI STAR ENERBRAS ONE SCP (Brasile) + GREEN ENERBRAS ONE SCSp (Lussemburgo) — Esercizio 2025 / 2026",
        fill=FILL_NAVY,
    )

    # Parameters Box (Rows 4–8)
    ws_pl.merge_cells("A4:H4")
    ws_pl.cell(4, 1, "PARAMETRI DI CONVERSIONE E RIPARTIZIONE UTILI").font = F_SUBSEC
    style_range(ws_pl, 4, 1, 8, fill=FILL_TOTAL, border=BORDER_SUBTOTAL)
    ws_pl.row_dimensions[4].height = 21

    ws_pl.merge_cells("A5:B5")
    ws_pl.cell(5, 1, "Parametro").font = F_DATA_BOLD
    ws_pl.cell(5, 3, "Valore").font = F_DATA_BOLD
    ws_pl.merge_cells("D5:H5")
    ws_pl.cell(5, 4, "Nota / Fonte").font = F_DATA_BOLD
    style_range(ws_pl, 5, 1, 8, fill=FILL_SLATE_BG, border=BORDER_DATA)
    ws_pl.cell(5, 3).alignment = AL_CENTER
    ws_pl.row_dimensions[5].height = 19

    # Row 6: Live Exchange Rate
    ws_pl.merge_cells("A6:B6")
    ws_pl.cell(6, 1, "Tasso di Cambio EUR / R$ attuale (applicato)")
    c_rate = ws_pl.cell(6, 3, live_rate)
    c_rate.number_format = FMT_RATE
    ws_pl.merge_cells("D6:H6")
    ws_pl.cell(6, 4, rate_source)
    style_range(ws_pl, 6, 1, 8, fill=FILL_PARAM, border=BORDER_DATA, font=F_DATA)
    ws_pl.cell(6, 1).font = F_DATA_BOLD
    c_rate.font = F_INPUT_BOLD
    c_rate.fill = FILL_INPUT
    c_rate.alignment = AL_CENTER
    ws_pl.cell(6, 4).font = F_NOTE
    ws_pl.row_dimensions[6].height = 21

    # Row 7: Green Enerbras Share
    ws_pl.merge_cells("A7:B7")
    ws_pl.cell(7, 1, "Quota Utili Competenza Green Enerbras One SCSp")
    c_ge_pct = ws_pl.cell(7, 3, 0.825)
    c_ge_pct.number_format = FMT_PCT
    ws_pl.merge_cells("D7:H7")
    ws_pl.cell(7, 4, "Accordo societario SCP: 82,50% a Green Enerbras One SCSp (Socio Participante).")
    style_range(ws_pl, 7, 1, 8, fill=FILL_PARAM, border=BORDER_DATA, font=F_DATA)
    ws_pl.cell(7, 1).font = F_DATA_BOLD
    c_ge_pct.font = F_INPUT_BOLD
    c_ge_pct.fill = FILL_INPUT
    c_ge_pct.alignment = AL_CENTER
    ws_pl.cell(7, 4).font = F_NOTE
    ws_pl.row_dimensions[7].height = 20

    # Row 8: Tri Star GP Share
    ws_pl.merge_cells("A8:B8")
    ws_pl.cell(8, 1, "Quota Utili Competenza Tri Star Energy Ltda (GP)")
    c_ts_pct = ws_pl.cell(8, 3, "=1-C7")
    c_ts_pct.number_format = FMT_PCT
    ws_pl.merge_cells("D8:H8")
    ws_pl.cell(8, 4, "Accordo societario SCP: 17,50% a Tri Star Energy Ltda (Socio Ostensivo / General Partner).")
    style_range(ws_pl, 8, 1, 8, fill=FILL_PARAM, border=BORDER_DATA, font=F_DATA)
    ws_pl.cell(8, 1).font = F_DATA_BOLD
    c_ts_pct.font = F_DATA_BOLD
    c_ts_pct.alignment = AL_CENTER
    ws_pl.cell(8, 4).font = F_NOTE
    ws_pl.row_dimensions[8].height = 20

    ws_pl.row_dimensions[9].height = 10

    # Main Table Header (Row 10)
    pl_headers = [
        "Voce di Conto Economico",
        "2025\n(R$)",
        "2026\n(R$)",
        "Totale 2025-2026\n(R$)",
        "2025\n(€)",
        "2026\n(€)",
        "Totale 2025-2026\n(€)",
        "Note / Fonte",
    ]
    for ci, h in enumerate(pl_headers, start=1):
        c = ws_pl.cell(10, ci, h)
        c.font = F_TBL_HDR
        c.fill = FILL_NAVY
        c.alignment = AL_CENTER
        c.border = BORDER_DATA
    ws_pl.row_dimensions[10].height = 30

    cur = 11

    def add_section_banner(text, fill):
        nonlocal cur
        ws_pl.merge_cells(f"A{cur}:H{cur}")
        c = ws_pl.cell(cur, 1, text)
        c.font = F_SEC_HDR
        c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        style_range(ws_pl, cur, 1, 8, fill=fill, border=BORDER_SUBTOTAL)
        ws_pl.row_dimensions[cur].height = 24
        cur += 1

    def add_subsection(text, fill):
        nonlocal cur
        ws_pl.merge_cells(f"A{cur}:H{cur}")
        c = ws_pl.cell(cur, 1, text)
        c.font = F_SUBSEC
        c.alignment = Alignment(horizontal="left", vertical="center", indent=1)
        style_range(ws_pl, cur, 1, 8, fill=fill, border=BORDER_DATA)
        ws_pl.row_dimensions[cur].height = 20
        cur += 1

    # ------------------------------------------------------------------
    # SEZIONE 1: TRI STAR ENERBRAS ONE SCP
    # ------------------------------------------------------------------
    add_section_banner("1. TRI STAR ENERBRAS ONE SCP (Brasile — Valuta nativa: R$)", FILL_TEAL_DARK)
    add_subsection("1.A  RICAVI TRI STAR (Vendita Energia + Ricavi Finanziari — App TriStar)", FILL_TEAL_BG)

    ts_rev_start = cur
    for idx, (lbl, _, _) in enumerate(PLANT_COLS):
        r = cur
        col_src = get_column_letter(5 + idx)
        ws_pl.cell(r, 1, lbl).alignment = AL_LEFT
        ws_pl.cell(r, 2, 0.0).number_format = FMT_BRL
        ws_pl.cell(r, 3, f"='Ricavi Tri Star'!{col_src}{rev_tot_r}").number_format = FMT_BRL
        ws_pl.cell(r, 4, f"=B{r}+C{r}").number_format = FMT_BRL
        ws_pl.cell(r, 5, f"=B{r}/$C$6").number_format = FMT_EUR
        ws_pl.cell(r, 6, f"=C{r}/$C$6").number_format = FMT_EUR
        ws_pl.cell(r, 7, f"=E{r}+F{r}").number_format = FMT_EUR
        ws_pl.cell(r, 8, "Da foglio 'Ricavi Tri Star' (Lug–Dic 2026)").alignment = AL_LEFT
        style_range(ws_pl, r, 1, 8, fill=FILL_ZEBRA if idx % 2 == 1 else None, border=BORDER_DATA, font=F_DATA)
        for ci in range(2, 8):
            ws_pl.cell(r, ci).alignment = AL_RIGHT
        ws_pl.cell(r, 8).font = F_NOTE
        ws_pl.row_dimensions[r].height = 19
        cur += 1

    ts_rev_end = cur - 1

    # Subtotale Ricavi da Vendita Energia
    ts_vend_tot = cur
    ws_pl.cell(ts_vend_tot, 1, "Subtotale Ricavi da Vendita Energia").alignment = AL_LEFT
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_vend_tot, ci, f"=SUM({cl}{ts_rev_start}:{cl}{ts_rev_end})").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_vend_tot, ci, f"=SUM({cl}{ts_rev_start}:{cl}{ts_rev_end})").number_format = FMT_EUR_ZERO
    ws_pl.cell(ts_vend_tot, 8, "Riconciliato con App TriStar (164.438 kWh / R$ 118.404,09)")
    style_range(ws_pl, ts_vend_tot, 1, 8, fill=FILL_SLATE_BG, border=BORDER_SUBTOTAL, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(ts_vend_tot, ci).alignment = AL_RIGHT
    ws_pl.cell(ts_vend_tot, 8).font = F_NOTE
    ws_pl.row_dimensions[ts_vend_tot].height = 20
    cur += 1

    # Ricavi di Natura Finanziaria (App TriStar)
    ts_fin_r = cur
    ws_pl.cell(ts_fin_r, 1, "Ricavi di Natura Finanziaria (App TriStar)").alignment = AL_LEFT
    ws_pl.cell(ts_fin_r, 2, f"='Ricavi Tri Star'!B{fin_data_r}").number_format = FMT_BRL_ZERO
    ws_pl.cell(ts_fin_r, 3, f"='Ricavi Tri Star'!C{fin_data_r}").number_format = FMT_BRL_ZERO
    ws_pl.cell(ts_fin_r, 4, f"=B{ts_fin_r}+C{ts_fin_r}").number_format = FMT_BRL_ZERO
    ws_pl.cell(ts_fin_r, 5, f"=B{ts_fin_r}/$C$6").number_format = FMT_EUR_ZERO
    ws_pl.cell(ts_fin_r, 6, f"=C{ts_fin_r}/$C$6").number_format = FMT_EUR_ZERO
    ws_pl.cell(ts_fin_r, 7, f"=E{ts_fin_r}+F{ts_fin_r}").number_format = FMT_EUR_ZERO
    ws_pl.cell(ts_fin_r, 8, "Rendimenti liquidità Brasile (da foglio 'Ricavi Tri Star' Tab. 2)").alignment = AL_LEFT
    style_range(ws_pl, ts_fin_r, 1, 8, border=BORDER_DATA, font=F_DATA)
    for ci in range(2, 8):
        ws_pl.cell(ts_fin_r, ci).alignment = AL_RIGHT
    ws_pl.cell(ts_fin_r, 8).font = F_NOTE
    ws_pl.row_dimensions[ts_fin_r].height = 20
    cur += 1

    # Total Tri Star Revenues
    ts_rev_tot = cur
    ws_pl.cell(ts_rev_tot, 1, "TOTALE RICAVI TRI STAR").alignment = AL_LEFT
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_rev_tot, ci, f"={cl}{ts_vend_tot}+{cl}{ts_fin_r}").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_rev_tot, ci, f"={cl}{ts_vend_tot}+{cl}{ts_fin_r}").number_format = FMT_EUR_ZERO
    ws_pl.cell(ts_rev_tot, 8, "Riconciliato al centesimo con App TriStar (R$ 159.578,84)")
    style_range(ws_pl, ts_rev_tot, 1, 8, fill=FILL_TEAL_BG, border=BORDER_SUBTOTAL, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(ts_rev_tot, ci).alignment = AL_RIGHT
    ws_pl.cell(ts_rev_tot, 8).font = F_NOTE
    ws_pl.row_dimensions[ts_rev_tot].height = 22
    cur += 1

    # 1.B Costs (Consuntivo App TriStar — no double counting!)
    add_subsection("1.B  COSTI TRI STAR (Consuntivo App TriStar — segno negativo)", FILL_TEAL_BG)

    def add_pl_cost_row(label, ref_row, note_lbl, is_subtotal=False, zebra=False):
        nonlocal cur
        r = cur
        ws_pl.cell(r, 1, label).alignment = AL_LEFT
        ws_pl.cell(r, 2, f"='Costi Tri Star'!B{ref_row}").number_format = FMT_BRL_ZERO
        ws_pl.cell(r, 3, f"='Costi Tri Star'!C{ref_row}").number_format = FMT_BRL_ZERO
        ws_pl.cell(r, 4, f"=B{r}+C{r}").number_format = FMT_BRL_ZERO
        ws_pl.cell(r, 5, f"=B{r}/$C$6").number_format = FMT_EUR_ZERO
        ws_pl.cell(r, 6, f"=C{r}/$C$6").number_format = FMT_EUR_ZERO
        ws_pl.cell(r, 7, f"=E{r}+F{r}").number_format = FMT_EUR_ZERO
        ws_pl.cell(r, 8, note_lbl).alignment = AL_LEFT
        style_range(
            ws_pl,
            r,
            1,
            8,
            fill=FILL_SLATE_BG if is_subtotal else (FILL_ZEBRA if zebra else None),
            border=BORDER_SUBTOTAL if is_subtotal else BORDER_DATA,
            font=F_DATA_BOLD if is_subtotal else F_DATA,
        )
        for ci in range(2, 8):
            ws_pl.cell(r, ci).alignment = AL_RIGHT
        ws_pl.cell(r, 8).font = F_NOTE
        ws_pl.row_dimensions[r].height = 20 if is_subtotal else 19
        cur += 1
        return r

    r_contab = add_pl_cost_row("Amministrativi — Contabilità", t1_row_map["contabilita"], "Da 'Costi Tri Star' Tab. 1 (App TriStar)")
    r_seguro = add_pl_cost_row("Amministrativi — Seguro (Assicurazioni)", t1_row_map["seguro"], "Da 'Costi Tri Star' Tab. 1 (App TriStar)", zebra=True)
    # Subtotale Amministrativi computed locally
    ts_amm_tot = cur
    ws_pl.cell(ts_amm_tot, 1, "Subtotale Amministrativi").alignment = AL_LEFT
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_amm_tot, ci, f"=SUM({cl}{r_contab}:{cl}{r_seguro})").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_amm_tot, ci, f"=SUM({cl}{r_contab}:{cl}{r_seguro})").number_format = FMT_EUR_ZERO
    ws_pl.cell(ts_amm_tot, 8, "Subtotale Contabilità + Seguro")
    style_range(ws_pl, ts_amm_tot, 1, 8, fill=FILL_SLATE_BG, border=BORDER_SUBTOTAL, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(ts_amm_tot, ci).alignment = AL_RIGHT
    ws_pl.cell(ts_amm_tot, 8).font = F_NOTE
    ws_pl.row_dimensions[ts_amm_tot].height = 20
    cur += 1

    r_imp = add_pl_cost_row("Impostos (Imposte Brasile)", t1_row_map["impostos"], "Da 'Costi Tri Star' Tab. 1 (App TriStar)")
    r_leg = add_pl_cost_row("Legali (Spese Legali)", t1_row_map["legali"], "Da 'Costi Tri Star' Tab. 1 (App TriStar)", zebra=True)
    r_loc = add_pl_cost_row("Locativi (Affitti Terreni / Impianti)", t1_row_map["locativi"], "Da 'Costi Tri Star' Tab. 1 (App TriStar)")
    r_alt = add_pl_cost_row("Altri Costi Tri Star (editabile)", t1_row_map["altri"], "Da 'Costi Tri Star' Tab. 1 (riga libera)", zebra=True)

    ts_cost_tot = cur
    ws_pl.cell(ts_cost_tot, 1, "TOTALE COSTI TRI STAR").alignment = AL_LEFT
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_cost_tot, ci, f"={cl}{ts_amm_tot}+{cl}{r_imp}+{cl}{r_leg}+{cl}{r_loc}+{cl}{r_alt}").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_cost_tot, ci, f"={cl}{ts_amm_tot}+{cl}{r_imp}+{cl}{r_leg}+{cl}{r_loc}+{cl}{r_alt}").number_format = FMT_EUR_ZERO
    ws_pl.cell(ts_cost_tot, 8, "Riconciliato al centesimo con App TriStar (-R$ 87.381,11)")
    style_range(ws_pl, ts_cost_tot, 1, 8, fill=FILL_TEAL_BG, border=BORDER_SUBTOTAL, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(ts_cost_tot, ci).alignment = AL_RIGHT
    ws_pl.cell(ts_cost_tot, 8).font = F_NOTE
    ws_pl.row_dimensions[ts_cost_tot].height = 22
    cur += 1

    # 1.C Net Tri Star (100%)
    ts_net_r = cur
    ws_pl.cell(ts_net_r, 1, "1.C  RISULTATO NETTO TRI STAR ENERBRAS ONE SCP (100%)")
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_net_r, ci, f"={cl}{ts_rev_tot}+{cl}{ts_cost_tot}").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_net_r, ci, f"={cl}{ts_rev_tot}+{cl}{ts_cost_tot}").number_format = FMT_EUR_ZERO
    ws_pl.cell(ts_net_r, 8, "Ricavi - Costi (100% della SCP brasiliana)")
    style_range(ws_pl, ts_net_r, 1, 8, fill=FILL_TOTAL, border=BORDER_TOTAL, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(ts_net_r, ci).alignment = AL_RIGHT
    ws_pl.cell(ts_net_r, 8).font = F_NOTE
    ws_pl.row_dimensions[ts_net_r].height = 23
    cur += 1

    # Margin %
    ts_margin_r = cur
    ws_pl.cell(ts_margin_r, 1, "      Margine Netto Tri Star (% su Ricavi)")
    for ci in range(2, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_margin_r, ci, f"=IF({cl}{ts_rev_tot}=0,0,{cl}{ts_net_r}/{cl}{ts_rev_tot})").number_format = FMT_PCT1
    ws_pl.cell(ts_margin_r, 8, "EBITDA / Risultato Netto su ricavi lordi")
    style_range(ws_pl, ts_margin_r, 1, 8, border=BORDER_DATA, font=F_NOTE)
    for ci in range(2, 8):
        ws_pl.cell(ts_margin_r, ci).alignment = AL_RIGHT
    ws_pl.row_dimensions[ts_margin_r].height = 18
    cur += 1

    # 1.D Profit split
    add_subsection("1.D  RIPARTIZIONE RISULTATO TRI STAR (Accordo Societario SCP)", FILL_TEAL_BG)
    ts_ge_share_r = cur
    ws_pl.cell(ts_ge_share_r, 1, "Quota di competenza GREEN ENERBRAS ONE SCSp (82,50%)")
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_ge_share_r, ci, f"={cl}{ts_net_r}*$C$7").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_ge_share_r, ci, f"={cl}{ts_net_r}*$C$7").number_format = FMT_EUR_ZERO
    ws_pl.cell(ts_ge_share_r, 8, "Socio Participante (consolidata in Sezione 3)")
    style_range(ws_pl, ts_ge_share_r, 1, 8, fill=FILL_EMERALD_BG, border=BORDER_DATA, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(ts_ge_share_r, ci).alignment = AL_RIGHT
    ws_pl.cell(ts_ge_share_r, 8).font = F_NOTE
    ws_pl.row_dimensions[ts_ge_share_r].height = 20
    cur += 1

    ts_gp_share_r = cur
    ws_pl.cell(ts_gp_share_r, 1, "Quota di competenza TRI STAR ENERGY LTDA — GP (17,50%)")
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_gp_share_r, ci, f"={cl}{ts_net_r}*$C$8").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(ts_gp_share_r, ci, f"={cl}{ts_net_r}*$C$8").number_format = FMT_EUR_ZERO
    ws_pl.cell(ts_gp_share_r, 8, "Socio Ostensivo (quota di terzi / non di competenza GE)")
    style_range(ws_pl, ts_gp_share_r, 1, 8, border=BORDER_DATA, font=F_DATA)
    for ci in range(2, 8):
        ws_pl.cell(ts_gp_share_r, ci).alignment = AL_RIGHT
    ws_pl.cell(ts_gp_share_r, 8).font = F_NOTE
    ws_pl.row_dimensions[ts_gp_share_r].height = 20
    cur += 1

    ws_pl.row_dimensions[cur].height = 10
    cur += 1

    # ------------------------------------------------------------------
    # SEZIONE 2: GREEN ENERBRAS ONE SCSp
    # ------------------------------------------------------------------
    add_section_banner("2. GREEN ENERBRAS ONE SCSp (Lussemburgo — Valuta nativa: €)", FILL_EMERALD_DARK)
    add_subsection("2.A  RICAVI STANDALONE GREEN ENERBRAS (esclusa quota Tri Star)", FILL_EMERALD_BG)

    ge_rev_start = cur
    r = cur
    ws_pl.cell(r, 1, "7000000 - Produits d'exploitation / Altri Ricavi Lussemburgo")
    ws_pl.cell(r, 5, 0.0).number_format = FMT_EUR_ZERO
    ws_pl.cell(r, 6, 0.0).number_format = FMT_EUR_ZERO
    ws_pl.cell(r, 7, f"=E{r}+F{r}").number_format = FMT_EUR_ZERO
    ws_pl.cell(r, 2, f"=E{r}*$C$6").number_format = FMT_BRL
    ws_pl.cell(r, 3, f"=F{r}*$C$6").number_format = FMT_BRL
    ws_pl.cell(r, 4, f"=B{r}+C{r}").number_format = FMT_BRL
    ws_pl.cell(r, 8, "Classe 7 PCN (nessun ricavo standalone 2025/2026; extourne +341,88 € già netta in 6188000)")
    style_range(ws_pl, r, 1, 8, border=BORDER_DATA, font=F_DATA)
    for ci in (5, 6):
        ws_pl.cell(r, ci).font = F_INPUT
        ws_pl.cell(r, ci).fill = FILL_INPUT
    for ci in range(2, 8):
        ws_pl.cell(r, ci).alignment = AL_RIGHT
    ws_pl.cell(r, 8).font = F_NOTE
    ws_pl.row_dimensions[r].height = 19
    cur += 1

    r = cur
    ws_pl.cell(r, 1, "Altri Ricavi Standalone Green Enerbras (editabile)")
    ws_pl.cell(r, 5, 0.0).number_format = FMT_EUR
    ws_pl.cell(r, 6, 0.0).number_format = FMT_EUR
    ws_pl.cell(r, 7, f"=E{r}+F{r}").number_format = FMT_EUR
    ws_pl.cell(r, 2, f"=E{r}*$C$6").number_format = FMT_BRL
    ws_pl.cell(r, 3, f"=F{r}*$C$6").number_format = FMT_BRL
    ws_pl.cell(r, 4, f"=B{r}+C{r}").number_format = FMT_BRL
    ws_pl.cell(r, 8, "Editabile — eventuali interessi/proventi in €")
    style_range(ws_pl, r, 1, 8, fill=FILL_ZEBRA, border=BORDER_DATA, font=F_DATA)
    for ci in (5, 6):
        ws_pl.cell(r, ci).font = F_INPUT
        ws_pl.cell(r, ci).fill = FILL_INPUT
    for ci in range(2, 8):
        ws_pl.cell(r, ci).alignment = AL_RIGHT
    ws_pl.cell(r, 8).font = F_NOTE
    ws_pl.row_dimensions[r].height = 19
    ge_rev_end = r
    cur += 1

    ge_rev_tot = cur
    ws_pl.cell(ge_rev_tot, 1, "TOTALE RICAVI STANDALONE GREEN ENERBRAS")
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(ge_rev_tot, ci, f"=SUM({cl}{ge_rev_start}:{cl}{ge_rev_end})").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(ge_rev_tot, ci, f"=SUM({cl}{ge_rev_start}:{cl}{ge_rev_end})").number_format = FMT_EUR_ZERO
    ws_pl.cell(ge_rev_tot, 8, "Esclusa quota utili Tri Star (esposta in Sez. 3)")
    style_range(ws_pl, ge_rev_tot, 1, 8, fill=FILL_EMERALD_BG, border=BORDER_SUBTOTAL, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(ge_rev_tot, ci).alignment = AL_RIGHT
    ws_pl.cell(ge_rev_tot, 8).font = F_NOTE
    ws_pl.row_dimensions[ge_rev_tot].height = 22
    cur += 1

    # 2.B Costs Green Enerbras
    add_subsection("2.B  COSTI GREEN ENERBRAS ONE SCSp (PCN Lussemburgo — segno negativo)", FILL_EMERALD_BG)
    ge_cost_start = cur

    pcn_rows = [
        ("61333", "61333 - Frais de compte banque (Banque de Luxembourg)", "Da 'Costi Green Enerbras' Tab. 1 (PCN Lussemburgo)"),
        ("6135000", "6135000 - Frais d'actes notariés et assimilés", "Da 'Costi Green Enerbras' Tab. 1 (PCN Lussemburgo)"),
        ("6188000", "6188000 - Honoraires et commissions (Participation Fee 2%)", "Da 'Costi Green Enerbras' Tab. 1 (PCN Lussemburgo)"),
        ("6511200", "6511200 - TVA non récupérable", "Da 'Costi Green Enerbras' Tab. 1 (PCN Lussemburgo)"),
    ]
    for idx, (pcn_code, lbl, note_lbl) in enumerate(pcn_rows):
        r = cur
        src_r = ge_cost_row_map[pcn_code]
        ws_pl.cell(r, 1, lbl)
        ws_pl.cell(r, 5, f"='Costi Green Enerbras'!B{src_r}").number_format = FMT_EUR_ZERO
        ws_pl.cell(r, 6, f"='Costi Green Enerbras'!C{src_r}").number_format = FMT_EUR_ZERO
        ws_pl.cell(r, 7, f"=E{r}+F{r}").number_format = FMT_EUR_ZERO
        ws_pl.cell(r, 2, f"=E{r}*$C$6").number_format = FMT_BRL
        ws_pl.cell(r, 3, f"=F{r}*$C$6").number_format = FMT_BRL
        ws_pl.cell(r, 4, f"=B{r}+C{r}").number_format = FMT_BRL
        ws_pl.cell(r, 8, note_lbl)
        style_range(ws_pl, r, 1, 8, fill=FILL_ZEBRA if idx % 2 == 1 else None, border=BORDER_DATA, font=F_DATA)
        for ci in range(2, 8):
            ws_pl.cell(r, ci).alignment = AL_RIGHT
        ws_pl.cell(r, 8).font = F_NOTE
        ws_pl.row_dimensions[r].height = 19
        cur += 1

    # Linked extra Green Enerbras cost row from 'Costi Green Enerbras' Tab. 1
    r = cur
    alt_src_r = ge_cost_row_map["altri"]
    ws_pl.cell(r, 1, "Altri Costi / Accantonamenti Green Enerbras (editabile)")
    ws_pl.cell(r, 5, f"='Costi Green Enerbras'!B{alt_src_r}").number_format = FMT_EUR
    ws_pl.cell(r, 6, f"='Costi Green Enerbras'!C{alt_src_r}").number_format = FMT_EUR
    ws_pl.cell(r, 7, f"=E{r}+F{r}").number_format = FMT_EUR
    ws_pl.cell(r, 2, f"=E{r}*$C$6").number_format = FMT_BRL
    ws_pl.cell(r, 3, f"=F{r}*$C$6").number_format = FMT_BRL
    ws_pl.cell(r, 4, f"=B{r}+C{r}").number_format = FMT_BRL
    ws_pl.cell(r, 8, "Da 'Costi Green Enerbras' Tab. 1 (riga libera)")
    style_range(ws_pl, r, 1, 8, border=BORDER_DATA, font=F_DATA)
    for ci in range(2, 8):
        ws_pl.cell(r, ci).alignment = AL_RIGHT
    ws_pl.cell(r, 8).font = F_NOTE
    ws_pl.row_dimensions[r].height = 19
    ge_cost_end = r
    cur += 1

    ge_cost_tot = cur
    ws_pl.cell(ge_cost_tot, 1, "TOTALE COSTI GREEN ENERBRAS")
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(ge_cost_tot, ci, f"=SUM({cl}{ge_cost_start}:{cl}{ge_cost_end})").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(ge_cost_tot, ci, f"=SUM({cl}{ge_cost_start}:{cl}{ge_cost_end})").number_format = FMT_EUR_ZERO
    ws_pl.cell(ge_cost_tot, 8, "Riconciliato al centesimo con CONTABILITA SCSp")
    style_range(ws_pl, ge_cost_tot, 1, 8, fill=FILL_EMERALD_BG, border=BORDER_SUBTOTAL, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(ge_cost_tot, ci).alignment = AL_RIGHT
    ws_pl.cell(ge_cost_tot, 8).font = F_NOTE
    ws_pl.row_dimensions[ge_cost_tot].height = 22
    cur += 1

    # 2.C Standalone Net Green Enerbras
    ge_net_r = cur
    ws_pl.cell(ge_net_r, 1, "2.C  RISULTATO NETTO STANDALONE GREEN ENERBRAS ONE SCSp")
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(ge_net_r, ci, f"={cl}{ge_rev_tot}+{cl}{ge_cost_tot}").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(ge_net_r, ci, f"={cl}{ge_rev_tot}+{cl}{ge_cost_tot}").number_format = FMT_EUR_ZERO
    ws_pl.cell(ge_net_r, 8, "Solo gestione lussemburghese (esclusa Tri Star)")
    style_range(ws_pl, ge_net_r, 1, 8, fill=FILL_TOTAL, border=BORDER_TOTAL, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(ge_net_r, ci).alignment = AL_RIGHT
    ws_pl.cell(ge_net_r, 8).font = F_NOTE
    ws_pl.row_dimensions[ge_net_r].height = 23
    cur += 1

    ws_pl.row_dimensions[cur].height = 12
    cur += 1

    # ------------------------------------------------------------------
    # SEZIONE 3: PERDITE E PROFITTI GLOBALE CONSOLIDATO
    # ------------------------------------------------------------------
    add_section_banner("3. PERDITE E PROFITTI GLOBALE CONSOLIDATO (TRI STAR + GREEN ENERBRAS)", FILL_NAVY)

    r = cur
    ws_pl.cell(r, 1, "Risultato Tri Star di competenza Green Enerbras (82,50%)")
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(r, ci, f"={cl}{ts_ge_share_r}").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(r, ci, f"={cl}{ts_ge_share_r}").number_format = FMT_EUR_ZERO
    ws_pl.cell(r, 8, "Da Sezione 1.D (quota 82,50%)")
    style_range(ws_pl, r, 1, 8, fill=FILL_SLATE_BG, border=BORDER_DATA, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(r, ci).alignment = AL_RIGHT
    ws_pl.cell(r, 8).font = F_NOTE
    ws_pl.row_dimensions[r].height = 21
    gl_ts_r = r
    cur += 1

    r = cur
    ws_pl.cell(r, 1, "Risultato Standalone Green Enerbras One SCSp (100%)")
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(r, ci, f"={cl}{ge_net_r}").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(r, ci, f"={cl}{ge_net_r}").number_format = FMT_EUR_ZERO
    ws_pl.cell(r, 8, "Da Sezione 2.C (costi struttura Lussemburgo)")
    style_range(ws_pl, r, 1, 8, fill=FILL_SLATE_BG, border=BORDER_DATA, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(r, ci).alignment = AL_RIGHT
    ws_pl.cell(r, 8).font = F_NOTE
    ws_pl.row_dimensions[r].height = 21
    gl_ge_r = r
    cur += 1

    # Grand Global Consolidated Result
    gl_net_r = cur
    ws_pl.cell(gl_net_r, 1, "RISULTATO NETTO GLOBALE DI COMPETENZA GREEN ENERBRAS")
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(gl_net_r, ci, f"={cl}{gl_ts_r}+{cl}{gl_ge_r}").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(gl_net_r, ci, f"={cl}{gl_ts_r}+{cl}{gl_ge_r}").number_format = FMT_EUR_ZERO
    ws_pl.cell(gl_net_r, 8, "Utile/Perdita netto globale per i soci SCSp")
    style_range(ws_pl, gl_net_r, 1, 8, fill=FILL_GLOBAL, border=BORDER_TOTAL, font=F_GLOBAL)
    for ci in range(2, 8):
        ws_pl.cell(gl_net_r, ci).alignment = AL_RIGHT
    ws_pl.cell(gl_net_r, 8).font = Font(name=FONT_FAMILY, size=9, italic=True, color="DCE6F2")
    ws_pl.row_dimensions[gl_net_r].height = 27
    cur += 1

    ws_pl.row_dimensions[cur].height = 10
    cur += 1

    # Pro-memoria & KPI Riepilogativi
    add_subsection("PRO-MEMORIA E KPI RIEPILOGATIVI", FILL_TOTAL)

    gl_int_r = cur
    ws_pl.cell(gl_int_r, 1, "Pro-memoria: Risultato Globale Integrale di Gruppo (100% Tri Star + 100% GE)")
    for ci in range(2, 5):
        cl = get_column_letter(ci)
        ws_pl.cell(gl_int_r, ci, f"={cl}{ts_net_r}+{cl}{ge_net_r}").number_format = FMT_BRL_ZERO
    for ci in range(5, 8):
        cl = get_column_letter(ci)
        ws_pl.cell(gl_int_r, ci, f"={cl}{ts_net_r}+{cl}{ge_net_r}").number_format = FMT_EUR_ZERO
    ws_pl.cell(gl_int_r, 8, "Consolidato integrale prima della quota terzi GP 17,5%")
    style_range(ws_pl, gl_int_r, 1, 8, fill=FILL_ZEBRA, border=BORDER_DATA, font=F_DATA_BOLD)
    for ci in range(2, 8):
        ws_pl.cell(gl_int_r, ci).alignment = AL_RIGHT
    ws_pl.cell(gl_int_r, 8).font = F_NOTE
    ws_pl.row_dimensions[gl_int_r].height = 20
    cur += 1

    cap_ge_r = cur
    ws_pl.cell(cap_ge_r, 1, "Pro-memoria: Capitale Sociale Versato Green Enerbras (GP + LPs)")
    ws_pl.cell(cap_ge_r, 7, 261000.0).number_format = FMT_EUR_ZERO
    ws_pl.cell(cap_ge_r, 4, f"=G{cap_ge_r}*$C$6").number_format = FMT_BRL_ZERO
    ws_pl.cell(cap_ge_r, 8, "GP New Life € 1.000 + Limited Partners € 260.000")
    style_range(ws_pl, cap_ge_r, 1, 8, border=BORDER_DATA, font=F_DATA)
    ws_pl.cell(cap_ge_r, 4).alignment = AL_RIGHT
    ws_pl.cell(cap_ge_r, 7).alignment = AL_RIGHT
    ws_pl.cell(cap_ge_r, 8).font = F_NOTE
    ws_pl.row_dimensions[cap_ge_r].height = 19
    cur += 1

    roi_ge_r = cur
    ws_pl.cell(roi_ge_r, 1, "Rendimento Netto Globale % su Capitale Totale (€ 261.000)")
    ws_pl.cell(roi_ge_r, 7, f"=IF(G{cap_ge_r}=0,0,G{gl_net_r}/G{cap_ge_r})").number_format = FMT_PCT
    ws_pl.cell(roi_ge_r, 8, "Risultato Netto Globale competenza GE / Capitale SCSp")
    style_range(ws_pl, roi_ge_r, 1, 8, fill=FILL_ZEBRA, border=BORDER_DATA, font=F_DATA_BOLD)
    ws_pl.cell(roi_ge_r, 7).alignment = AL_RIGHT
    ws_pl.cell(roi_ge_r, 8).font = F_NOTE
    ws_pl.row_dimensions[roi_ge_r].height = 20
    cur += 1

    cap_ts_r = cur
    ws_pl.cell(cap_ts_r, 1, "Pro-memoria: Capitale Investito in Tri Star (5 Trasferimenti)")
    ws_pl.cell(cap_ts_r, 4, f"='Costi Green Enerbras'!F{tr_tot_r}").number_format = FMT_BRL_ZERO
    ws_pl.cell(cap_ts_r, 7, f"='Costi Green Enerbras'!D{tr_tot_r}").number_format = FMT_EUR_ZERO
    ws_pl.cell(cap_ts_r, 8, "Da foglio 'Costi Green Enerbras' Tab. 2 (OP.01–05)")
    style_range(ws_pl, cap_ts_r, 1, 8, border=BORDER_DATA, font=F_DATA)
    ws_pl.cell(cap_ts_r, 4).alignment = AL_RIGHT
    ws_pl.cell(cap_ts_r, 7).alignment = AL_RIGHT
    ws_pl.cell(cap_ts_r, 8).font = F_NOTE
    ws_pl.row_dimensions[cap_ts_r].height = 19
    cur += 1

    roi_ts_r = cur
    ws_pl.cell(roi_ts_r, 1, "Rendimento Netto Tri Star (100%) % su Capitale Trasferito (R$)")
    ws_pl.cell(roi_ts_r, 4, f"=IF(D{cap_ts_r}=0,0,D{ts_net_r}/D{cap_ts_r})").number_format = FMT_PCT
    ws_pl.cell(roi_ts_r, 8, "Risultato Netto Tri Star 100% / Totale R$ accreditati")
    style_range(ws_pl, roi_ts_r, 1, 8, fill=FILL_ZEBRA, border=BORDER_DATA, font=F_DATA_BOLD)
    ws_pl.cell(roi_ts_r, 4).alignment = AL_RIGHT
    ws_pl.cell(roi_ts_r, 8).font = F_NOTE
    ws_pl.row_dimensions[roi_ts_r].height = 20
    cur += 1

    capex_r = cur
    ws_pl.cell(capex_r, 1, "Pro-memoria: CAPEX Impianti Tri Star (12 Usine)")
    ws_pl.cell(capex_r, 4, f"='Costi Tri Star'!E{p_tot_r}").number_format = FMT_BRL_ZERO
    ws_pl.cell(capex_r, 7, f"=D{capex_r}/$C$6").number_format = FMT_EUR_ZERO
    ws_pl.cell(capex_r, 8, "Valore investimento impianti da Impianti Tri Star.xlsx")
    style_range(ws_pl, capex_r, 1, 8, border=BORDER_DATA, font=F_DATA)
    ws_pl.cell(capex_r, 4).alignment = AL_RIGHT
    ws_pl.cell(capex_r, 7).alignment = AL_RIGHT
    ws_pl.cell(capex_r, 8).font = F_NOTE
    ws_pl.row_dimensions[capex_r].height = 19
    cur += 1

    # Blank row 62 so Destinazione Risultato aligns G64 and G65 exactly
    ws_pl.row_dimensions[cur].height = 10
    cur += 1

    add_subsection("DESTINAZIONE RISULTATO NETTO GLOBALE (DISTRIBUZIONE AI SOCI)", FILL_EMERALD_BG)

    dist_r = cur
    assert dist_r == 64, f"Attesa riga 64 per Utile da distribuire, trovata {dist_r}"
    ws_pl.cell(dist_r, 1, "Utile destinato a distribuzione ai Soci Commanditaires (editabile)").alignment = AL_LEFT
    ws_pl.cell(dist_r, 4, f"=G{dist_r}*$C$6").number_format = FMT_BRL_ZERO
    c_dist = ws_pl.cell(dist_r, 7, dist_amount)
    c_dist.number_format = FMT_EUR_ZERO
    ws_pl.cell(dist_r, 8, "Utile da distribuire ai soci di GE (alimenta il foglio 'Distribuzione')").alignment = AL_LEFT
    style_range(ws_pl, dist_r, 1, 8, border=BORDER_DATA, font=F_DATA_BOLD)
    ws_pl.cell(dist_r, 4).alignment = AL_RIGHT
    c_dist.font = F_INPUT_BOLD
    c_dist.fill = FILL_INPUT
    c_dist.alignment = AL_RIGHT
    ws_pl.cell(dist_r, 8).font = F_NOTE
    ws_pl.row_dimensions[dist_r].height = 21
    cur += 1

    res_r = cur
    assert res_r == 65, f"Attesa riga 65 per Riserva, trovata {res_r}"
    ws_pl.cell(res_r, 1, "Accantonamento a Riserva Green Enerbras One SCSp").alignment = AL_LEFT
    ws_pl.cell(res_r, 4, f"=G{res_r}*$C$6").number_format = FMT_BRL_ZERO
    ws_pl.cell(res_r, 7, f"=G{gl_net_r}-G{dist_r}").number_format = FMT_EUR_ZERO
    ws_pl.cell(res_r, 8, "Riserva (Risultato Netto Globale - Utile distribuito)").alignment = AL_LEFT
    style_range(ws_pl, res_r, 1, 8, fill=FILL_SLATE_BG, border=BORDER_SUBTOTAL, font=F_DATA_BOLD)
    ws_pl.cell(res_r, 4).alignment = AL_RIGHT
    ws_pl.cell(res_r, 7).alignment = AL_RIGHT
    ws_pl.cell(res_r, 8).font = F_NOTE
    ws_pl.row_dimensions[res_r].height = 21
    cur += 1

    ws_pl.row_dimensions[cur].height = 10
    cur += 1

    # Methodology notes box
    notes = [
        "NOTE METODOLOGICHE:",
        "1. Convenzione segni: ricavi con segno positivo (+), costi con segno negativo (-). Il Risultato Netto è sempre la somma algebrica (Ricavi + Costi).",
        "2. Tasso di cambio: tutte le conversioni EUR ↔ R$ utilizzano il cambio attuale di mercato in cella C6 (modificabile). I cambi storici dei bonifici sono esposti solo pro-memoria nel foglio 'Costi Green Enerbras' Tabella 2.",
        "3. Riconciliazione Tri Star SCP: tutti i ricavi (R$ 159.578,84 = vendita energia R$ 118.404,09 + finanziari R$ 41.174,75) e i costi (-R$ 87.381,11) riconciliano al centesimo con il Conto Economico ufficiale dell'App TriStar (risultato netto 100%: +R$ 72.197,73).",
        "4. Riconciliazione Green Enerbras SCSp: i costi in 'Costi Green Enerbras' Tabella 1 riconciliano al centesimo con 'CONTABILITA Green Enerbras One SCSp.xlsx' (-7.034,03 € nel 2025/2026 = Classe 6 -7.375,91 € + Extourne +341,88 €). La ripartizione ai soci dell'importo in G64 è calcolata pro-rata temporis nel foglio 'Distribuzione'.",
    ]
    n_start = cur
    for i, line in enumerate(notes):
        ws_pl.merge_cells(f"A{cur}:H{cur}")
        cell = ws_pl.cell(cur, 1, line)
        cell.font = F_DATA_BOLD if i == 0 else F_NOTE
        cell.alignment = Alignment(horizontal="left", vertical="center", wrap_text=True, indent=1)
        style_range(ws_pl, cur, 1, 8, fill=FILL_ALERT)
        ws_pl.row_dimensions[cur].height = 18 if i < 3 else 26
        cur += 1
    n_end = cur - 1
    for rr in range(n_start, n_end + 1):
        for cc in range(1, 9):
            ws_pl.cell(rr, cc).border = Border(
                top=THIN_DARK if rr == n_start else None,
                bottom=THIN_DARK if rr == n_end else None,
                left=THIN_DARK if cc == 1 else None,
                right=THIN_DARK if cc == 8 else None,
            )

    pl_widths = {1: 52, 2: 16, 3: 16, 4: 18, 5: 15, 6: 15, 7: 18, 8: 48}
    for ci, w in pl_widths.items():
        ws_pl.column_dimensions[get_column_letter(ci)].width = w
    ws_pl.freeze_panes = "B11"
    setup_print(ws_pl, landscape=True)

    wb.save(OUT_XLSX)
    print(f"[OK] File generato: {OUT_XLSX}")

    # Return metadata for verification display
    return {
        "live_rate": live_rate,
        "rate_source": rate_source,
        "rows": {
            "ts_vend_tot": ts_vend_tot,
            "ts_fin_r": ts_fin_r,
            "ts_rev_tot": ts_rev_tot,
            "ts_amm_tot": ts_amm_tot,
            "ts_cost_tot": ts_cost_tot,
            "ts_net_r": ts_net_r,
            "ts_margin_r": ts_margin_r,
            "ts_ge_share_r": ts_ge_share_r,
            "ts_gp_share_r": ts_gp_share_r,
            "ge_rev_tot": ge_rev_tot,
            "ge_cost_tot": ge_cost_tot,
            "ge_net_r": ge_net_r,
            "gl_net_r": gl_net_r,
            "gl_int_r": gl_int_r,
            "roi_ge_r": roi_ge_r,
            "roi_ts_r": roi_ts_r,
            "rev_tot_r": rev_tot_r,
            "fin_data_r": fin_data_r,
            "fin_tot_r": fin_tot_r,
            "kwh_tot_r": kwh_tot_r,
            "t1_tot_r": t1_tot_r,
            "p_tot_r": p_tot_r,
            "ge_cost_tot_r": ge_cost_tot_r,
            "tr_tot_r": tr_tot_r,
            "dist_r": dist_r,
            "res_r": res_r,
            "d_t1_tot": d_t1_tot,
            "d_t2_tot": d_t2_tot,
        },
    }


if __name__ == "__main__":
    meta = build_workbook()
    print(json.dumps(meta, indent=2, ensure_ascii=False))
