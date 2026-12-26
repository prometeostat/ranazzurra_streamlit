"""
theme.py — palette chiara/scura, CSS globale e helper di formattazione.

Il tema si sceglie a runtime dalla barra laterale: la scelta sta in
st.session_state["ui_theme"] ("dark" o "light") e viene letta all'inizio di
ogni rerun, prima di disegnare qualsiasi cosa.

Due livelli di colore:
  - l'HTML usa le variabili CSS (--teal, --muted, ...), che cambiano da sole;
  - i grafici Plotly prendono i colori da palette(), perche' Plotly vuole
    valori espliciti e non capisce var().
"""
from __future__ import annotations

import math
import re

import streamlit as st

# ── Colori dei tracciati, uno per tema ────────────────────────────
_MARKS = {
    "dark": {
        "teal": "#00c2c7", "teal2": "#00e5ea", "gold": "#f0b429",
        "green": "#00e676", "red": "#ff4d6d", "purple": "#9b59b6",
        "muted": "#a4b6d2", "text": "#f5f8ff",
        "grid": "rgba(255,255,255,0.06)", "zero": "rgba(255,255,255,0.10)",
        "marker_edge": "#0a1628", "ghost": "rgba(255,255,255,0.07)",
        "silver": "#c0c0c0", "bronze": "#cd7f32",
    },
    "light": {
        "teal": "#00838a", "teal2": "#006a70", "gold": "#b8780a",
        "green": "#0a8f4d", "red": "#d02b4c", "purple": "#7b45b0",
        "muted": "#5b6b85", "text": "#0a1628",
        "grid": "rgba(10,22,40,0.08)", "zero": "rgba(10,22,40,0.14)",
        "marker_edge": "#ffffff", "ghost": "rgba(10,22,40,0.07)",
        "silver": "#9aa2ad", "bronze": "#b5722c",
    },
}

# Costanti storiche, tema scuro. Il codice nuovo usa palette().
TEAL, TEAL2 = "#00c2c7", "#00e5ea"
GOLD, GREEN, RED, MUTED, WHITE = "#f0b429", "#00e676", "#ff4d6d", "#7a8fb5", "#f0f4ff"
NAVY, NAVY2 = "#0a1628", "#111f3a"

RESP_H, RESP_H_TALL, RESP_H_SMALL = 340, 400, 280


def mode() -> str:
    """Tema attivo in questo rerun."""
    return "light" if st.session_state.get("ui_theme") == "light" else "dark"


def is_light() -> bool:
    return mode() == "light"


def palette() -> dict:
    """Colori per i grafici, coerenti col tema attivo."""
    return _MARKS[mode()]


def series_colors() -> list[str]:
    p = palette()
    return [p["teal"], p["gold"], p["green"], p["purple"], p["red"],
            "#5dade2", "#f39c12"]


# Compatibilita' con il codice che importava SERIES_COLORS
SERIES_COLORS = [TEAL, GOLD, GREEN, "#9b59b6", RED, "#5dade2", "#f39c12"]

STROKE_COLORS = {
    "Stile Libero": TEAL, "Dorso": GOLD, "Rana": GREEN,
    "Farfalla": "#9b59b6", "Misti": RED,
}


# ══════════════════════════════════════════════════════════════════
# CSS
# ══════════════════════════════════════════════════════════════════

FONT_URL = ("https://fonts.googleapis.com/css2?family=Bebas+Neue&"
            "family=Barlow+Condensed:wght@300;400;600;700&"
            "family=Barlow:wght@300;400;500&display=swap")
_FONTS = f'<link href="{FONT_URL}" rel="stylesheet">'

_ROOT_DARK = """
:root {
    --teal:   #00c2c7;
    --teal2:  #00e5ea;
    --gold:   #f0b429;
    --green:  #00e676;
    /* Inchiostro da scrivere SOPRA il verde pieno: sul tema scuro il verde
       e' acceso e vuole testo scuro, sul chiaro e' cupo e vuole testo
       bianco. Serve al bottone Calcola del calcolatore. */
    --green-ink: #04140d;
    --red:    #ff4d6d;
    --white:  #f5f8ff;
    --muted:  #a4b6d2;
    --sky:    #b9d2f0;
    --border: rgba(0,194,199,0.20);
    --glass:  rgba(255,255,255,0.04);
    --glass2: rgba(255,255,255,0.08);
    --bg1: #0a1628; --bg2: #111f3a; --bg3: #0d1f3c;
    --sidebar: rgba(10,22,40,0.95);
    --shadow: rgba(0,194,199,0.40);
    --hairline: rgba(255,255,255,0.12);
}
"""

_ROOT_LIGHT = """
:root {
    --teal:   #00838a;
    --teal2:  #006a70;
    --gold:   #b8780a;
    --green:  #0a8f4d;
    --green-ink: #ffffff;
    --red:    #d02b4c;
    --white:  #0e1b30;
    --muted:  #55657f;
    --sky:    #1e4f7c;
    --border: rgba(0,131,138,0.22);
    --glass:  rgba(255,255,255,0.75);
    --glass2: rgba(10,22,40,0.05);
    --bg1: #eef3fb; --bg2: #f7fafe; --bg3: #e9f1f8;
    --sidebar: rgba(255,255,255,0.94);
    --shadow: rgba(0,131,138,0.22);
    --hairline: rgba(10,22,40,0.08);
}
"""

# Ritocchi che servono solo sul chiaro: i widget di Streamlit nascono scuri
# perche' il tema di config.toml e' dark.
_LIGHT_FIXES = """
.stApp, .stApp p, .stApp span, .stApp label, .stApp li,
section[data-testid="stSidebar"] * { color: var(--white); }
section[data-testid="stSidebar"] { box-shadow: 0 0 24px rgba(10,22,40,0.06); }
.glass-card, .glass-card-accent, .kpi-wrap {
    box-shadow: 0 2px 10px rgba(10,22,40,0.06);
}
input, textarea, .stTextInput input, .stDateInput input {
    background: #ffffff !important; color: var(--white) !important;
}
div[data-baseweb="select"] > div, div[data-baseweb="popover"] div {
    background: #ffffff !important; color: var(--white) !important;
}
/* Calendario del date_input. Sul chiaro BaseWeb continua a disegnarlo con i
   colori scuri di config.toml: le caselle vuote della prima settimana
   restavano nere e il nome del mese quasi invisibile. Si riporta a bianco
   tutto il calendario, pseudo-elementi compresi, e poi si ridisegna a mano
   il giorno scelto e quello sotto al mouse. */
div[data-baseweb="calendar"], div[data-baseweb="calendar"] *,
div[data-baseweb="calendar"] *::before, div[data-baseweb="calendar"] *::after {
    background-color: #ffffff !important;
    color: var(--white) !important;
}
/* Il giorno selezionato e' l'unico con tabindex 0, BaseWeb ci mette il fuoco. */
div[data-baseweb="calendar"] [role="gridcell"][tabindex="0"] > div {
    background-color: var(--teal) !important;
    color: #ffffff !important;
    border-radius: 50% !important;
}
div[data-baseweb="calendar"] [role="gridcell"]:hover > div {
    background-color: rgba(0,131,138,0.14) !important;
    border-radius: 50% !important;
}
div[data-baseweb="calendar"] [role="gridcell"][tabindex="0"]:hover > div {
    background-color: var(--teal) !important; color: #ffffff !important;
}
/* Bottoni, bottoni di form e link-bottoni: sul chiaro nascono scuri perche'
   il tema di config.toml e' dark. Attenzione: mai scrivere parentesi angolari
   nei commenti di questo CSS, il sanitizer di st.html le legge come tag e
   scarta l'intero blocco di stile. */
.stButton button, .stFormSubmitButton button, .stDownloadButton button,
a[data-testid^="stBaseLinkButton"] {
    background: #ffffff !important;
    color: var(--white) !important;
    border: 1px solid var(--border) !important;
}
.stButton button:hover, .stFormSubmitButton button:hover,
.stDownloadButton button:hover, a[data-testid^="stBaseLinkButton"]:hover {
    border-color: var(--teal) !important; color: var(--teal) !important;
}
a[data-testid^="stBaseLinkButton"] p { color: inherit !important; }
/* I primari restano pieni di teal, altrimenti sparisce la gerarchia */
button[data-testid*="primary"], a[data-testid*="stBaseLinkButton-primary"] {
    background: var(--teal) !important;
    color: #ffffff !important;
    border-color: var(--teal) !important;
}
button[data-testid*="primary"] p { color: #ffffff !important; }

/* Pallini dei radio: il cerchio precede l'input nel DOM, quindi lo stato
   selezionato si prende con :has() e non con un selettore fratello. */
label[data-baseweb="radio"] > div:first-child {
    background-color: #ffffff !important;
    border: 1px solid var(--muted) !important;
    box-shadow: none !important;
}
label[data-baseweb="radio"] > div:first-child > div {
    background-color: #ffffff !important;
}
label[data-baseweb="radio"]:has(input:checked) > div:first-child {
    background-color: var(--teal) !important;
    border-color: var(--teal) !important;
}
label[data-baseweb="radio"]:has(input:checked) > div:first-child > div {
    background-color: #ffffff !important;
}

/* Barra in alto dell'app: resta navy se non la si schiarisce */
header[data-testid="stHeader"] { background: transparent !important; }
/* st.dataframe disegna su canvas col tema del server, che resta scuro:
   l'inversione lo riallinea al fondo chiaro. Togli questa regola se preferisci
   impostare base = "light" in .streamlit/config.toml. */
div[data-testid="stDataFrame"], div[data-testid="stTable"] {
    filter: invert(0.92) hue-rotate(180deg);
    border-radius: 10px; overflow: hidden;
}
"""

_BASE = """
.stApp {
    background: linear-gradient(135deg, var(--bg1) 0%, var(--bg2) 60%, var(--bg3) 100%);
    background-attachment: fixed;
}
section[data-testid="stSidebar"] {
    background: var(--sidebar) !important;
    border-right: 1px solid var(--border);
}
html, body, [class*="css"] { font-family: 'Barlow', sans-serif !important; color: var(--white); }
h1, h2, h3 { font-family: 'Bebas Neue', sans-serif !important; letter-spacing: 3px; }

.sidebar-logo { font-family:'Bebas Neue',sans-serif; font-size:28px; letter-spacing:4px;
                color:var(--teal); text-align:center; padding:12px 0 4px; }
.sidebar-sub  { font-family:'Barlow Condensed',sans-serif; font-size:11px; letter-spacing:2px;
                color:var(--muted); text-align:center; text-transform:uppercase; margin-bottom:20px; }
.season-pill {
    display:inline-block; background:rgba(240,180,41,0.12);
    border:1px solid rgba(240,180,41,0.35); border-radius:20px; padding:4px 16px;
    font-family:'Barlow Condensed',sans-serif; font-size:12px; font-weight:700;
    letter-spacing:2px; color:var(--gold); text-transform:uppercase;
}

/* Scheda identita' nella sidebar */
.id-card {
    background: var(--glass); border:1px solid var(--border); border-radius:12px;
    padding:12px 14px; margin-bottom:12px; text-align:center;
}
.id-name { font-family:'Bebas Neue',sans-serif; font-size:20px; letter-spacing:2px;
           color:var(--white); line-height:1.1; }
.id-cat  { display:inline-block; margin-top:6px; padding:2px 12px; border-radius:20px;
           background:rgba(0,194,199,0.14); border:1px solid var(--border);
           font-family:'Bebas Neue',sans-serif; font-size:18px; letter-spacing:2px;
           color:var(--teal); }
.id-meta { font-family:'Barlow Condensed',sans-serif; font-size:11px; letter-spacing:1px;
           color:var(--muted); margin-top:6px; line-height:1.6; }

.glass-card {
    background: var(--glass); border:1px solid var(--border); border-radius:14px;
    padding:24px 28px; backdrop-filter: blur(10px); margin-bottom:20px;
}
.glass-card-accent {
    background: var(--glass); border:1px solid var(--border); border-left:4px solid var(--teal);
    border-radius:14px; padding:20px 24px; backdrop-filter: blur(10px); margin-bottom:16px;
}

.hero-name { font-family:'Bebas Neue',sans-serif; font-size:52px; letter-spacing:5px;
             color:var(--white); line-height:1; margin:0; }
.hero-sub  { font-family:'Barlow Condensed',sans-serif; font-size:14px; letter-spacing:2px;
             color:var(--sky); text-transform:uppercase; margin-top:4px; }
.hero-meta { font-family:'Barlow Condensed',sans-serif; font-size:13px; color:var(--muted);
             letter-spacing:1px; margin-top:2px; }
.hero-meta span { color:var(--white); font-weight:600; }

.kpi-wrap { text-align:center; padding:18px 12px; background:var(--glass);
            border:1px solid var(--border); border-radius:12px; }
.kpi-val  { font-family:'Bebas Neue',sans-serif; font-size:46px; line-height:1; color:var(--teal); }
.kpi-val.gold  { color:var(--gold); }
.kpi-val.green { color:var(--green); }
.kpi-val.small { font-size:34px; }
.kpi-lbl  { font-family:'Barlow Condensed',sans-serif; font-size:11px; letter-spacing:2px;
            color:var(--muted); text-transform:uppercase; margin-top:2px; }
/* Riga piccola sotto all'etichetta: quale gara ha prodotto quel numero. */
.kpi-sub  { font-family:'Barlow Condensed',sans-serif; font-size:11px;
            color:var(--muted); line-height:1.25; margin-top:2px;
            overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
a.kpi-link { display:block; text-decoration:none; color:inherit; }
a.kpi-link .kpi-wrap { transition: border-color .15s, background .15s; }
a.kpi-link:hover .kpi-wrap { border-color:var(--teal); background:var(--glass2); }
a.kpi-link:hover .kpi-sub { color:var(--sky); }

.section-title { font-family:'Bebas Neue',sans-serif; font-size:22px; letter-spacing:4px;
                 color:var(--sky); border-bottom:1px solid var(--border);
                 padding-bottom:8px; margin:28px 0 16px; }

.rank-1 { background:#f0b429; color:#0a1628; padding:2px 10px; border-radius:4px;
          font-weight:800; font-family:'Bebas Neue',sans-serif; font-size:18px; }
.rank-2 { background:#c0c0c0; color:#0a1628; padding:2px 10px; border-radius:4px;
          font-weight:800; font-family:'Bebas Neue',sans-serif; font-size:18px; }
.rank-3 { background:#cd7f32; color:#fff; padding:2px 10px; border-radius:4px;
          font-weight:800; font-family:'Bebas Neue',sans-serif; font-size:18px; }
.rank-n { background:var(--glass2); color:var(--muted); padding:2px 10px; border-radius:4px;
          font-weight:600; font-family:'Barlow Condensed',sans-serif; }

.delta-pos { color:var(--green); font-weight:700; }
.delta-neg { color:var(--red);   font-weight:700; }
.delta-neu { color:var(--muted); }

.event-pill { display:inline-block; background:rgba(0,194,199,0.12);
              border:1px solid var(--border); border-radius:4px; padding:2px 10px;
              font-family:'Barlow Condensed',sans-serif; font-size:13px; font-weight:600;
              color:var(--teal2); }
.badge-cat  { display:inline-block; background:rgba(240,180,41,0.12);
              border:1px solid rgba(240,180,41,0.30); border-radius:4px; padding:1px 8px;
              font-family:'Barlow Condensed',sans-serif; font-size:12px; font-weight:700;
              color:var(--gold); }

.race-row { display:flex; align-items:center; justify-content:space-between; gap:12px;
            padding:10px 14px; margin-bottom:8px; background:var(--glass);
            border:1px solid var(--border); border-left:3px solid var(--teal);
            border-radius:10px; font-family:'Barlow Condensed',sans-serif; }

/* ── Elenco gare raggruppato per specialita' ── */
.combo-box { margin-bottom:14px; }
.combo-head {
    display:flex; align-items:baseline; justify-content:space-between; gap:10px;
    padding:0 4px 6px; border-bottom:1px solid var(--hairline); margin-bottom:6px;
}
.combo-name { font-family:'Barlow Condensed',sans-serif; font-size:17px;
              font-weight:700; letter-spacing:1px; color:var(--white); }
.combo-pb   { font-family:'Barlow Condensed',sans-serif; font-size:12px;
              letter-spacing:1px; color:var(--muted); white-space:nowrap; }
.evt-season { font-family:'Bebas Neue',sans-serif; font-size:20px;
              letter-spacing:2px; color:var(--teal); line-height:1.1; }
.evt-gap    { font-family:'Barlow Condensed',sans-serif; font-size:13px;
              color:var(--muted); margin-left:6px; }
.evt-meet   { font-family:'Barlow Condensed',sans-serif; font-size:13px;
              letter-spacing:0.5px; margin-top:1px; }
.evt-meet a { color:var(--teal); text-decoration:none; }
.evt-meet a:hover { text-decoration:underline; }
.meet-city a { color:inherit; text-decoration:none; }
.meet-city a:hover { color:var(--teal); }

/* ── Barra di navigazione in basso (stile app) ── */
.st-key-bottombar {
    position: fixed; left: 0; right: 0; bottom: 0; z-index: 9990;
    /* Da sola resterebbe larga quanto il contenuto e appiccicata a sinistra:
       la barra prende tutto lo schermo e i bottoni si centrano sotto. */
    width: 100% !important;
    background: var(--sidebar);
    border-top: 1px solid var(--border);
    backdrop-filter: blur(14px);
    padding: 6px 6px calc(6px + env(safe-area-inset-bottom, 0px));
    box-shadow: 0 -6px 20px rgba(0,0,0,0.18);
}
/* Le colonne di Streamlit si impilano sotto i 640px: qui no, devono restare
   affiancate come in una tab bar. */
.st-key-bottombar [data-testid="stHorizontalBlock"] {
    gap: 2px !important; flex-wrap: nowrap !important; align-items: stretch;
    width: 100% !important; max-width: 704px;
    margin-left: auto; margin-right: auto;
}
.st-key-bottombar [data-testid="stColumn"] {
    flex: 1 1 0 !important; width: auto !important;
    min-width: 0 !important; padding: 0 !important;
}
.st-key-bottombar .stButton button {
    background: transparent !important;
    border: none !important;
    box-shadow: none !important;
    color: var(--muted) !important;
    flex-direction: column !important;
    gap: 2px !important;
    padding: 6px 2px !important;
    min-height: 54px;
    border-radius: 14px !important;
}
.st-key-bottombar .stButton button p {
    font-family: 'Barlow Condensed', sans-serif !important;
    letter-spacing: 0.5px; margin: 0 !important; color: inherit !important;
}
/* l'etichetta e' due paragrafi: icona sopra, testo sotto */
.st-key-bottombar .stButton button p:first-child {
    font-size: 21px !important; line-height: 1.15 !important;
}
.st-key-bottombar .stButton button p:last-child { font-size: 11px !important; }
.st-key-bottombar .stButton button:hover { color: var(--teal) !important; }
.st-key-bottombar .nav-attiva .stButton button,
.st-key-bottombar .stButton button[kind="primary"] {
    background: var(--glass2) !important;
    color: var(--teal) !important;
}
/* spazio sotto al contenuto, se no la barra copre l'ultima riga */
.block-container { padding-bottom: 92px !important; }

/* La barra laterale sparisce: la navigazione sta in basso */
section[data-testid="stSidebar"],
[data-testid="stSidebarCollapsedControl"] { display: none !important; }

/* ── Voci hub (Cerca, Gestione): la scheda e' il bottone ──
   L'etichetta del bottone e' icona, titolo e sottotitolo separati da righe
   vuote: Streamlit li rende come tre paragrafi, che la griglia qui sotto
   dispone come una card. La chiave del bottone inizia per hub_ e Streamlit
   la mette come classe st-key-hub_... sul contenitore. */
div[class*="st-key-hub_"] .stButton button {
    background: var(--glass) !important;
    border: 1px solid var(--border) !important;
    border-radius: 16px !important;
    box-shadow: none !important;
    padding: 14px 18px !important;
    margin-bottom: 2px;
    text-align: left !important;
    justify-content: flex-start !important;
}
div[class*="st-key-hub_"] .stButton button:hover {
    background: var(--glass2) !important;
    border-color: var(--teal) !important;
}
div[class*="st-key-hub_"] .stButton button div[data-testid="stMarkdownContainer"] {
    display: grid !important;
    grid-template-columns: 46px 1fr;
    column-gap: 14px; row-gap: 0;
    align-items: center; width: 100%;
}
div[class*="st-key-hub_"] .stButton button p {
    font-family: 'Barlow Condensed', sans-serif !important;
    margin: 0 !important; text-align: left !important;
}
div[class*="st-key-hub_"] .stButton button p:first-child {
    grid-column: 1; grid-row: 1 / span 2;
    width: 46px; height: 46px; border-radius: 50%;
    display: flex; align-items: center; justify-content: center;
    font-size: 22px !important; line-height: 1 !important;
    background: rgba(0,194,199,0.14);
    border: 1px solid var(--border);
}
div[class*="st-key-hub_"] .stButton button p:nth-child(2) {
    grid-column: 2; grid-row: 1; align-self: end;
    font-size: 20px !important; font-weight: 700 !important;
    letter-spacing: 0.5px; line-height: 1.15 !important;
    color: var(--white) !important;
}
div[class*="st-key-hub_"] .stButton button p:last-child {
    grid-column: 2; grid-row: 2; align-self: start;
    font-size: 13px !important; font-weight: 400 !important;
    line-height: 1.3 !important; color: var(--muted) !important;
}
div[class*="st-key-hub_"] .stButton button:hover p:nth-child(2) {
    color: var(--teal) !important;
}

/* ── Calcolatore: i quattro selettori, due per riga ──
   Sotto i 640px Streamlit impila le colonne, e quattro tendine in colonna
   riempiono lo schermo prima ancora di arrivare al campo del tempo. Due per
   riga: il risultato resta a portata di pollice. */
div[class*="st-key-calc_scelte_"] div[data-testid="stHorizontalBlock"] {
    flex-wrap: nowrap !important; gap: 8px !important;
}
div[class*="st-key-calc_scelte_"] div[data-testid="stColumn"] {
    flex: 1 1 0 !important; width: auto !important; min-width: 0 !important;
}
div[class*="st-key-calc_scelte_"] label p {
    font-size: 11px !important; letter-spacing: 1.5px;
    text-transform: uppercase; color: var(--muted) !important;
    font-family: 'Barlow Condensed', sans-serif !important;
}

/* ── Calcolatore: le caselle del tempo e il bottone Calcola ──
   Il blocco sta dentro st.container(key="calc_azione"), e non dentro il
   st.form, perche' st.form non lascia una classe st-key- a cui agganciarsi.

   Le frecciette su/giu' di st.number_input via: su tre caselle affiancate si
   mangiavano la larghezza del campo, e un tempo di gara nessuno lo regola un
   centesimo per clic. Il campo resta numerico, quindi sul telefono apre la
   tastiera dei numeri. */
div[class*="st-key-calc_azione"] button[data-testid="stNumberInputStepUp"],
div[class*="st-key-calc_azione"] button[data-testid="stNumberInputStepDown"] {
    display: none !important;
}
/* Minuti, secondi e centesimi restano in fila anche sul telefono. Sotto i
   640px Streamlit impila le colonne una sotto l'altra, e un tempo di gara
   impilato in verticale non si legge piu' come un tempo: stesso rimedio
   della barra in basso e delle righe dell'agenda. */
div[class*="st-key-calc_azione"] div[data-testid="stHorizontalBlock"] {
    flex-wrap: nowrap !important; gap: 6px !important;
}
div[class*="st-key-calc_azione"] div[data-testid="stColumn"] {
    flex: 1 1 0 !important; width: auto !important; min-width: 0 !important;
}
div[class*="st-key-calc_azione"] label p {
    font-size: 11px !important; letter-spacing: 1.5px;
    text-transform: uppercase; color: var(--muted) !important;
    font-family: 'Barlow Condensed', sans-serif !important;
}
div[class*="st-key-calc_azione"] input {
    font-family: 'Bebas Neue', sans-serif !important;
    font-size: 26px !important; letter-spacing: 2px;
    text-align: center !important;
}
/* "Press Enter to submit form" sotto ogni casella: Streamlit lo mostra
   appena il campo prende il fuoco, e su tre caselle in fila diventa rumore.
   Si nasconde la scritta, non il comportamento: l'Invio continua a
   calcolare. */
div[class*="st-key-calc_azione"] [data-testid="InputInstructions"] {
    display: none !important;
}
/* Calcola: verde pieno, che e' l'unico bottone della pagina che fa qualcosa
   e deve distinguersi dai quattro selettori sopra. Il teal dei primari qui
   si confonderebbe con i bordi delle schede. */
div[class*="st-key-calc_azione"] .stFormSubmitButton button {
    background: var(--green) !important;
    border: 1px solid var(--green) !important;
    color: var(--green-ink) !important;
    font-family: 'Barlow Condensed', sans-serif !important;
    font-size: 17px !important; font-weight: 700 !important;
    letter-spacing: 2px; text-transform: uppercase;
    min-height: 46px; border-radius: 12px !important;
}
div[class*="st-key-calc_azione"] .stFormSubmitButton button:hover {
    filter: brightness(1.12);
    border-color: var(--green) !important;
}
div[class*="st-key-calc_azione"] .stFormSubmitButton button p {
    color: var(--green-ink) !important;
}

/* ── Agenda ── */
.ag-card {
    background: var(--glass); border: 1px solid var(--border);
    border-left: 3px solid var(--teal); border-radius: 14px;
    padding: 12px 16px; margin-bottom: 8px;
}
.ag-data { font-family:'Bebas Neue',sans-serif; font-size:19px; letter-spacing:2px;
           color:var(--teal); }
.ag-nome { font-family:'Barlow Condensed',sans-serif; font-size:17px; font-weight:600;
           color:var(--white); line-height:1.25; }
.ag-meta { font-family:'Barlow Condensed',sans-serif; font-size:12px; color:var(--muted);
           letter-spacing:0.5px; margin-top:2px; }
.ag-meta a { color:var(--teal); text-decoration:none; }
.ag-meta a:hover { text-decoration:underline; }
.ag-futura { border-left-color: var(--gold); }
.ag-futura .ag-data { color: var(--gold); }

/* ── Righe del selettore atleta ── */
.ath-row {
    background: var(--glass); border:1px solid var(--border); border-radius:12px;
    padding:10px 14px;
}
.ath-name { font-family:'Barlow Condensed',sans-serif; font-size:19px; font-weight:600;
            color:var(--white); letter-spacing:0.5px; line-height:1.2; }
.ath-meta { font-family:'Barlow Condensed',sans-serif; font-size:13px; color:var(--muted); }
.ath-team { font-family:'Barlow Condensed',sans-serif; font-size:13px; color:var(--teal); }

/* ── Blocchi manifestazione (ultime gare) ── */
.meet-card {
    background: var(--glass); border:1px solid var(--border); border-radius:14px;
    padding:14px 16px; margin-bottom:6px; min-height:150px;
}
.meet-card:hover { border-color: var(--teal); }
/* Il blocchetto e' tutto un link ai risultati ufficiali: niente bottone
   Dettaglio sotto. */
a.meet-link { display:block; text-decoration:none; color:inherit; }
a.meet-link .meet-card { transition: border-color .15s, background .15s; }
a.meet-link:hover .meet-card {
    border-color: var(--teal); background: var(--glass2);
}
.meet-go { font-size:15px; letter-spacing:0; color:var(--teal); margin-left:6px; }
.meet-city { font-family:'Bebas Neue',sans-serif; font-size:22px; letter-spacing:2px;
             color:var(--white); line-height:1.1; }
.meet-meta { font-family:'Barlow Condensed',sans-serif; font-size:12px; letter-spacing:1px;
             color:var(--muted); margin-bottom:8px; }
.meet-line { display:flex; justify-content:space-between; gap:10px;
             font-family:'Barlow Condensed',sans-serif; font-size:13px;
             padding:3px 0; border-bottom:1px solid var(--hairline); }
.meet-line:last-child { border-bottom:none; }
.meet-ev { color:var(--muted); }
.meet-t  { color:var(--white); font-weight:600; white-space:nowrap; }

/* ── Classifiche ──
   Sotto al nome ci stanno data e manifestazione: riga piccola, una sola,
   troncata con i puntini quando il nome della gara e' lungo. */
.cl-nome { color:var(--white); font-weight:600; font-size:14px; line-height:1.2; }
.cl-sotto { padding:0 4px 9px; border-bottom:1px solid var(--hairline); }
.cl-meta { font-size:11px; color:var(--muted); line-height:1.3;
           overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.cl-meta a { color:var(--sky); text-decoration:none; }
.cl-meta a:hover { text-decoration:underline; }

/* ── Manifestazione, gara per gara ──
   Niente tabella: su un telefono quattro colonne finiscono fuori schermo.
   Ogni iscritto e' una riga flessibile, con posizione e nome a sinistra e
   tempo e punti a destra. */
.mf-row { display:flex; align-items:center; gap:10px; padding:7px 6px;
          border-bottom:1px solid var(--hairline); }
.mf-row:last-child { border-bottom:none; }
.mf-mio  { background:rgba(0,194,199,0.08); border-radius:8px; }
.mf-pos  { flex:0 0 22px; text-align:right; color:var(--muted);
           font-family:'Barlow Condensed',sans-serif; font-size:13px; }
.mf-chi  { flex:1 1 auto; min-width:0; }
.mf-nome { font-family:'Barlow Condensed',sans-serif; font-size:15px;
           font-weight:600; color:var(--white); line-height:1.2;
           overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.mf-dx   { flex:0 0 auto; text-align:right; }
.mf-tempo { font-family:'Barlow Condensed',sans-serif; font-size:16px;
            font-weight:600; color:var(--teal); line-height:1.1;
            white-space:nowrap; }
.mf-punti { font-family:'Barlow Condensed',sans-serif; font-size:11px;
            color:var(--muted); letter-spacing:0.5px; white-space:nowrap; }
/* Il segno accanto al tempo: personale, migliore recente o primo tempo.
   Un filo piu' piccolo del tempo, perche' il protagonista resta il numero.
   Larghezza fissa perche' nei riquadri che ne hanno uno anche le altre
   righe gli tengono il posto, vuoto, e i tempi restano in colonna. Il
   cursore a punto interrogativo solo dove c'e' un titolo da leggere. */
.mf-segno { display:inline-block; width:20px; margin-left:4px;
            text-align:center; font-size:14px; vertical-align:1px; }
.mf-segno[title] { cursor:help; }

/* ── Bottone Iscriviti dell'agenda ──
   Quadrato, accanto alla scheda della manifestazione: icona sopra e parola
   sotto. Da spento resta al suo posto, solo smorzato. */
div[class*="st-key-isc_"] .stButton button {
    width: 92px; height: 92px; margin-left: auto; margin-right: auto;
    border-radius: 14px; padding: 6px 4px; display: flex;
    flex-direction: column; align-items: center; justify-content: center;
    gap: 2px; line-height: 1.1;
}
div[class*="st-key-isc_"] .stButton button p { margin: 0 !important; }
div[class*="st-key-isc_"] .stButton button p:first-child {
    font-size: 22px !important;
}
div[class*="st-key-isc_"] .stButton button p:last-child {
    font-family: 'Barlow Condensed', sans-serif !important;
    font-size: 13px !important; letter-spacing: 1px; text-transform: uppercase;
}
div[class*="st-key-isc_"] .stButton button:disabled {
    opacity: 0.45; border-style: dashed;
}

/* Scheda e bottone restano affiancati anche sul telefono. Sotto i 640px
   Streamlit manda le colonne a capo una sotto l'altra: qui si toglie
   l'andata a capo e si lascia alla scheda tutto lo spazio che avanza,
   mentre il bottone tiene i suoi 92px piu' il margine. */
div[class*="st-key-riga_"] div[data-testid="stHorizontalBlock"] {
    flex-wrap: nowrap !important; gap: 8px;
}
div[class*="st-key-riga_"] div[data-testid="stColumn"]:first-child {
    flex: 1 1 auto !important; min-width: 0 !important;
}
div[class*="st-key-riga_"] div[data-testid="stColumn"]:last-child {
    flex: 0 0 104px !important; min-width: 104px !important;
    width: 104px !important;
}

/* ── Iscrizioni ──
   La scadenza e' l'unica data che fa perdere la gara: pastiglia accesa,
   gialla su scuro e arancio su chiaro, impossibile non vederla. */
.isc-scadenza {
    display:flex; align-items:baseline; gap:10px; flex-wrap:wrap;
    background:linear-gradient(90deg, rgba(240,180,41,0.22),
               rgba(240,180,41,0.06));
    border:1px solid var(--gold); border-left:5px solid var(--gold);
    border-radius:12px; padding:10px 14px; margin:2px 0 12px;
}
.isc-scadenza-lbl { font-family:'Barlow Condensed',sans-serif; font-size:12px;
                    letter-spacing:2px; text-transform:uppercase;
                    color:var(--gold); }
.isc-scadenza-data { font-family:'Bebas Neue',sans-serif; font-size:26px;
                     letter-spacing:2px; color:var(--gold); line-height:1; }
.isc-scadenza-coda { font-family:'Barlow Condensed',sans-serif; font-size:13px;
                     color:var(--white); }

/* Il nome della manifestazione, prima riga della fascia: flex-basis 100%
   lo manda a capo da solo, cosi' la riga sotto resta label + data + coda
   come prima. Senza nome la fascia diceva "entro il 30/10" senza dire
   entro il 30/10 per che cosa. */
.isc-scadenza-gara {
    flex:0 0 100%; font-family:'Bebas Neue',sans-serif; font-size:21px;
    letter-spacing:1.5px; line-height:1.1; color:var(--white);
    margin-bottom:2px;
}
.isc-scadenza-quando { font-family:'Barlow Condensed',sans-serif;
                       font-size:12px; letter-spacing:1px;
                       color:var(--muted); }

/* Stessa fascia, ma rossa: la pre-iscrizione scade fra pochi giorni o e'
   gia' scaduta. Il rosso sta solo qui, sulla data che fa perdere la gara,
   se no smette di voler dire qualcosa. */
.isc-scadenza.urgente {
    background:linear-gradient(90deg, rgba(255,77,109,0.22),
               rgba(255,77,109,0.06));
    border-color:var(--red); border-left-color:var(--red);
}
.isc-scadenza.urgente .isc-scadenza-lbl,
.isc-scadenza.urgente .isc-scadenza-data { color:var(--red); }

/* Variante calma: la pre-iscrizione e' gia' fatta, resta solo da sapere
   fino a quando si puo' cambiare. */
.isc-scadenza.fatta {
    background:linear-gradient(90deg, rgba(0,194,199,0.18),
               rgba(0,194,199,0.05));
    border-color:var(--teal); border-left-color:var(--teal);
}
.isc-scadenza.fatta .isc-scadenza-lbl,
.isc-scadenza.fatta .isc-scadenza-data { color:var(--teal); }

/* ── Auguri di compleanno ──
   In cima all'Agenda il giorno del compleanno: dorata come una festa, ma
   bassa, perche' sotto c'e' la fascia delle pre-iscrizioni che conta. */
.compleanno {
    display:flex; align-items:center; gap:12px;
    background:linear-gradient(100deg, rgba(240,180,41,0.26),
               rgba(255,77,109,0.10) 70%, rgba(0,194,199,0.10));
    border:1px solid var(--gold); border-radius:14px;
    padding:10px 14px; margin:2px 0 12px;
}
.compleanno-icona { font-size:28px; line-height:1; flex:0 0 auto; }
.compleanno-testo {
    font-family:'Bebas Neue',sans-serif; font-size:22px; letter-spacing:1.2px;
    line-height:1.15; color:var(--gold);
}
.compleanno-finestra { text-align:center; padding:2px 0 10px; }
.compleanno-torta { font-size:64px; line-height:1.1; }
.compleanno-titolo {
    font-family:'Bebas Neue',sans-serif; font-size:30px; letter-spacing:1.5px;
    line-height:1.1; color:var(--gold); margin-top:6px;
}
.compleanno-sotto {
    font-family:'Barlow Condensed',sans-serif; font-size:17px;
    color:var(--white); margin-top:6px;
}

/* ── Agenda: Calendario o Elenco ──
   Il selettore a due voci in cima all'Agenda, a pillola come nelle app di
   calendario: le due voci si dividono la riga, quella accesa e' piena. */
.st-key-agenda_vista_box [data-testid="stButtonGroup"],
.st-key-agenda_vista_box [data-testid="stElementContainer"] {
    width:100% !important; max-width:100% !important;
}
.st-key-agenda_vista_box [role="radiogroup"] {
    display:flex !important; flex-wrap:nowrap !important;
    width:100% !important; max-width:none !important; gap:4px; padding:4px;
    box-sizing:border-box; background:var(--glass);
    border:1px solid var(--border); border-radius:999px;
}
.st-key-agenda_vista_box [role="radiogroup"] button {
    flex:1 1 50% !important; min-width:0; max-width:none !important;
    margin:0 !important;
    border:none !important; border-radius:999px !important;
    min-height:42px; background:transparent !important;
    box-shadow:none !important;
}
.st-key-agenda_vista_box [role="radiogroup"] button p {
    font-family:'Barlow Condensed',sans-serif; font-weight:600;
    font-size:17px; letter-spacing:0.5px; white-space:nowrap;
    color:var(--sky);
}
.st-key-agenda_vista_box [role="radiogroup"]
    button[data-testid="stBaseButton-segmented_controlActive"] {
    background:var(--teal) !important;
}
.st-key-agenda_vista_box [role="radiogroup"]
    button[data-testid="stBaseButton-segmented_controlActive"] p {
    color:var(--bg1) !important;
}

/* ── Esito del salvataggio ──
   La finestra che si apre dopo Salva: cerchio verde con la spunta, il
   messaggio grande e il nome della manifestazione. Verde solo qui, perche'
   deve voler dire una cosa sola: e' salvato. Quando l'atleta ha tolto
   tutte le gare il cerchio e' teal, che conferma senza festeggiare. */
.isc-esito { text-align:center; padding:4px 0 10px; }
.isc-esito-icona {
    width:64px; height:64px; margin:0 auto 10px; border-radius:50%;
    display:flex; align-items:center; justify-content:center;
    background:var(--green); color:var(--green-ink);
    font-size:38px; font-weight:700; line-height:1;
    box-shadow:0 0 0 6px rgba(0,230,118,0.18);
}
.isc-esito-titolo {
    font-family:'Bebas Neue',sans-serif; font-size:28px; letter-spacing:1.5px;
    line-height:1.1; color:var(--green);
}
.isc-esito-gara {
    font-family:'Barlow Condensed',sans-serif; font-size:16px;
    color:var(--white); margin-top:6px;
}
.isc-esito.annullata .isc-esito-icona {
    background:var(--teal); color:#ffffff;
    box-shadow:0 0 0 6px rgba(0,194,199,0.18);
}
.isc-esito.annullata .isc-esito-titolo { color:var(--teal); }

/* ── Le altre pre-iscrizioni aperte, in righe basse ──
   In Agenda la piu' urgente si prende la fascia grande qui sopra; le altre
   stanno in righe compatte con lo stesso codice colore. A stagione piena
   le manifestazioni aperte insieme sono tre, e tre fasce alte di fila
   riempirebbero lo schermo del telefono prima del calendario. */
.isc-mini {
    display:flex; flex-direction:column; gap:1px;
    background:var(--glass); border:1px solid var(--border);
    border-left:4px solid var(--gold);
    border-radius:10px; padding:7px 12px;
}
.isc-mini-gara { font-family:'Bebas Neue',sans-serif; font-size:16px;
                 letter-spacing:1px; line-height:1.2; color:var(--white); }
.isc-mini-quando { font-family:'Barlow Condensed',sans-serif; font-size:11px;
                   letter-spacing:1px; color:var(--muted); }
.isc-mini-lbl { font-family:'Barlow Condensed',sans-serif; font-size:11px;
                letter-spacing:1.5px; text-transform:uppercase;
                color:var(--gold); }
.isc-mini-data { font-family:'Bebas Neue',sans-serif; font-size:16px;
                 letter-spacing:1px; color:var(--gold); }
.isc-mini-coda { font-family:'Barlow Condensed',sans-serif; font-size:12px;
                 color:var(--muted); }
.isc-mini.urgente { border-left-color:var(--red); }
.isc-mini.urgente .isc-mini-lbl,
.isc-mini.urgente .isc-mini-data { color:var(--red); }
.isc-mini.fatta { border-left-color:var(--teal); }
.isc-mini.fatta .isc-mini-lbl,
.isc-mini.fatta .isc-mini-data { color:var(--teal); }

/* Il nome della manifestazione porta al suo sito, o al programma PDF se
   il sito non c'e'. Il colore resta quello del titolo e non il blu di
   default del browser, che dentro una fascia oro stonerebbe: a dire che
   si clicca bastano la sottolineatura sottile e la freccia. */
.isc-scadenza-gara a, .isc-mini-gara a {
    color:inherit; text-decoration:none;
    border-bottom:1px solid currentColor; padding-bottom:1px;
}
.isc-scadenza-gara a:hover, .isc-mini-gara a:hover { opacity:0.75; }

/* Riga e bottone affiancati anche sul telefono: sotto i 640px Streamlit
   impila le colonne, e "Vai" finirebbe su una riga sua raddoppiando
   l'altezza. Stesso rimedio del calcolatore e della barra in basso.
   Il bottone sta in una colonna di larghezza fissa e il testo si prende
   tutto il resto: senza bloccarla, sul telefono Streamlit da' a tutte e
   due le colonne flex-basis 100% e quelle si dividono lo spazio a meta',
   cioe' un "Vai" largo come la riga e il nome della gara su quattro
   righe. Misurato in anteprima, non immaginato. */
div[class*="st-key-sollecito_mini"] { margin-bottom:8px; }
div[class*="st-key-sollecito_mini"] div[data-testid="stHorizontalBlock"] {
    flex-wrap: nowrap !important; gap: 8px !important;
    align-items: center !important;
}
div[class*="st-key-sollecito_mini"] div[data-testid="stColumn"] {
    width: auto !important; min-width: 0 !important;
}
div[class*="st-key-sollecito_mini"]
    div[data-testid="stColumn"]:last-child {
    flex: 0 0 76px !important; width: 76px !important;
}
div[class*="st-key-sollecito_mini"] button {
    min-height: 40px !important; padding: 2px 8px !important;
    font-family: 'Barlow Condensed', sans-serif !important;
    font-size: 14px !important; letter-spacing: 1.5px;
    text-transform: uppercase;
}

.isc-gara { font-family:'Barlow Condensed',sans-serif; font-size:16px;
            font-weight:600; color:var(--white); line-height:1.15; }
.isc-sotto { font-family:'Barlow Condensed',sans-serif; font-size:12px;
             color:var(--muted); letter-spacing:0.5px; }
.isc-pb { color:var(--teal); }
.isc-spenta, .isc-spenta .isc-sotto { color:var(--muted); opacity:0.55; }

/* ── Confronto testa a testa ──
   Tre colonne: tempo di uno, distacco, tempo dell'altro. Sotto a ogni tempo
   data, punteggio FIN e manifestazione. Il piu' veloce sta dentro una
   pastiglia accesa, cosi' si vede da lontano chi ha vinto. */
.vs-head {
    display:grid; grid-template-columns:1fr auto 1fr; align-items:end; gap:8px;
    padding:2px 12px 8px; margin-bottom:10px;
    border-bottom:1px solid var(--border);
}
.vs-nome { font-family:'Bebas Neue',sans-serif; font-size:19px; letter-spacing:1.5px;
           color:var(--white); line-height:1.15; }
.vs-vs   { font-family:'Barlow Condensed',sans-serif; font-size:11px; letter-spacing:2px;
           text-transform:uppercase; color:var(--muted); }
.vs-row {
    display:grid; grid-template-columns:1fr auto 1fr; align-items:start; gap:6px;
    padding:10px 12px; margin-bottom:8px; background:var(--glass);
    border:1px solid var(--border); border-radius:12px;
}
.vs-ev { grid-column:1 / -1; font-family:'Barlow Condensed',sans-serif; font-size:12px;
         letter-spacing:1.5px; text-transform:uppercase; color:var(--muted);
         margin-bottom:4px; }
.vs-side { min-width:0; padding:6px 8px; border-radius:10px;
           border:1px solid transparent; }
.vs-side.vincente { background:rgba(0,194,199,0.12); border-color:var(--border); }
.vs-t  { font-family:'Bebas Neue',sans-serif; font-size:24px; letter-spacing:1px;
         color:var(--muted); line-height:1.1; }
.vs-side.vincente .vs-t { color:var(--teal2); }
.vs-meta { font-family:'Barlow Condensed',sans-serif; font-size:11px; letter-spacing:0.5px;
           color:var(--muted); margin-top:2px; }
.vs-meet { font-family:'Barlow Condensed',sans-serif; font-size:12px; margin-top:1px;
           color:var(--muted); overflow:hidden; text-overflow:ellipsis;
           white-space:nowrap; }
.vs-meet a { color:var(--sky); text-decoration:none; }
.vs-meet a:hover { text-decoration:underline; }
.vs-gap { font-family:'Barlow Condensed',sans-serif; font-size:12px; color:var(--muted);
          white-space:nowrap; text-align:center; padding-top:12px; }
.vs-dx { text-align:right; }

/* ── Il componente di "Resta connesso" (auth.py) ──
   Un iframe alto zero che legge e scrive il token nel browser. Deve
   caricarsi, ma non deve occupare posto: fuori dal flusso della pagina, cosi'
   in cima non resta uno spazio vuoto. */
.st-key-auth_browser { position:absolute; width:0; height:0; overflow:hidden; }

/* ── Aquasport ──
   Classifiche come elenco e non come tabella, per il telefono: ogni riga e'
   un details, il riassunto e' una griglia (posizione, nome, numeri) e il
   dettaglio si apre sotto senza rerun. Tre colonne per societa' e atleti in
   classifica cumulata, cinque per la giornata (assoluta, categoria,
   totale). La testata usa la stessa griglia, cosi' le colonne stanno in
   fila. */
.aq-cal { display:flex; flex-wrap:wrap; gap:6px; margin:2px 0 4px; }
.aq-gg { font-family:'Barlow Condensed',sans-serif; font-size:13px;
         color:var(--muted); padding:2px 10px; border-radius:12px;
         border:1px dashed var(--border); white-space:nowrap; }
.aq-gg b { color:var(--sky); font-weight:700; }
.aq-gg-fatta { border-style:solid; color:var(--white);
               background:rgba(0,194,199,0.10); }
.aq-info { margin:4px 0 10px; }
.aq-info-nome { font-family:'Barlow Condensed',sans-serif; font-size:17px;
                font-weight:600; color:var(--white); line-height:1.25; }
.aq-info-nome a { color:var(--white); text-decoration:none; }
.aq-info-nome a:hover { text-decoration:underline; }
.aq-info-sotto { font-family:'Barlow Condensed',sans-serif; font-size:13px;
                 color:var(--muted); margin-top:2px; }
.aq-info-sotto b { color:var(--teal); }
.aq-lista { display:flex; flex-direction:column; gap:6px;
            font-family:'Barlow Condensed',sans-serif; }
.aq-g3 { display:grid; grid-template-columns:54px minmax(0,1fr) 62px;
         align-items:center; column-gap:6px; }
.aq-g5 { display:grid; grid-template-columns:54px minmax(0,1fr) 38px 38px 54px;
         align-items:center; column-gap:6px; }
.aq-pos { white-space:nowrap; }
.aq-pos span { font-size:15px; padding:1px 6px; }
.aq-testa { padding:0 12px 2px; font-size:10px; letter-spacing:1px;
            text-transform:uppercase; color:var(--muted); }
.aq-testa span:nth-child(n+3) { text-align:right; }
.aq-riga { background:var(--glass); border:1px solid var(--border);
           border-radius:10px; }
.aq-riga.aq-mia { background:rgba(0,194,199,0.10); border-color:var(--teal); }
.aq-sum { padding:8px 12px; cursor:pointer; list-style:none; }
.aq-sum::-webkit-details-marker { display:none; }
.aq-sum::marker { content:""; }
.aq-chi { min-width:0; }
.aq-nome { display:block; font-size:15px; font-weight:600; color:var(--white);
           line-height:1.2; overflow-wrap:anywhere; }
.aq-nome::after { content:" ▾"; font-size:10px; color:var(--muted); }
.aq-riga[open] .aq-nome::after { content:" ▴"; }
.aq-chi .badge-cat { margin-top:2px; font-size:11px; padding:0 6px; }
.aq-sotto { display:block; font-size:12px; color:var(--muted); line-height:1.3;
            overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.aq-num { text-align:right; font-size:14px; color:var(--sky); }
.aq-tot { text-align:right; font-family:'Bebas Neue',sans-serif; font-size:22px;
          letter-spacing:1px; color:var(--teal); line-height:1; }
.aq-det { padding:2px 12px 10px; border-top:1px solid var(--hairline); }
.aq-gara { display:flex; flex-wrap:wrap; justify-content:space-between;
           gap:2px 10px; padding:6px 0 0; font-size:13px; color:var(--muted); }
.aq-gara-nome { color:var(--white); }
.aq-gara-nome b { color:var(--teal); font-weight:600; }
.aq-gara-punti { display:flex; gap:10px; white-space:nowrap; }
.aq-parte b { color:var(--white); }

/* ── Elenco per stile ── */
.stroke-head {
    font-family:'Bebas Neue',sans-serif; font-size:24px; letter-spacing:3px;
    color:var(--sky); margin:22px 0 8px; padding-bottom:4px;
    border-bottom:1px solid var(--border);
}
.evt-row {
    display:flex; align-items:center; justify-content:space-between; gap:12px;
    padding:12px 16px; margin-bottom:8px; background:var(--glass);
    border:1px solid var(--border); border-radius:12px;
}
.evt-name { font-family:'Barlow Condensed',sans-serif; font-size:17px; font-weight:600;
            color:var(--white); letter-spacing:0.5px; }
.evt-meta { font-family:'Barlow Condensed',sans-serif; font-size:12px; color:var(--muted);
            letter-spacing:1px; margin-top:2px; }
.evt-time { font-family:'Bebas Neue',sans-serif; font-size:30px; letter-spacing:1px;
            color:var(--white); line-height:1; white-space:nowrap; }
.evt-time.pb { color:var(--gold); }
.pb-badge { display:inline-block; margin-left:6px; padding:1px 7px; border-radius:4px;
            background:rgba(240,180,41,0.14); border:1px solid rgba(240,180,41,0.35);
            font-family:'Barlow Condensed',sans-serif; font-size:11px; font-weight:700;
            letter-spacing:1px; color:var(--gold); vertical-align:middle; }
@media (max-width: 768px) {
    .evt-time { font-size:24px; }
    .meet-card { min-height:0; }
}

.stSelectbox > div > div, .stMultiSelect > div > div {
    background: var(--glass2) !important; border:1px solid var(--border) !important;
    border-radius:8px !important;
}
div[data-testid="stMetricValue"] { font-family:'Bebas Neue',sans-serif !important;
                                   font-size:36px !important; color:var(--teal) !important; }
.stTabs [data-baseweb="tab-list"] { background:transparent; border-bottom:1px solid var(--border);
                                    gap:4px; }
.stTabs [data-baseweb="tab"] { font-family:'Barlow Condensed',sans-serif !important;
    font-size:14px !important; font-weight:600 !important; letter-spacing:1.5px !important;
    text-transform:uppercase !important; color:var(--muted) !important;
    background:transparent !important; border:none !important; }
.stTabs [aria-selected="true"] { color:var(--teal) !important;
                                 border-bottom:2px solid var(--teal) !important; }
.stDataFrame { background:transparent !important; }
footer { display:none !important; }
#MainMenu { display:none !important; }

@media (max-width: 768px) {
    .hero-name { font-size:30px !important; letter-spacing:2px !important; }
    .hero-sub, .hero-meta { font-size:12px !important; }
    .kpi-val { font-size:30px !important; }
    .kpi-val.small { font-size:24px !important; }
    .kpi-lbl { font-size:10px !important; }
    .kpi-wrap { padding:12px 6px !important; }
    .section-title { font-size:18px !important; letter-spacing:2px !important; }
    .glass-card { padding:16px !important; }
    .block-container { padding-left:12px !important; padding-right:12px !important;
                       padding-top:12px !important; }
    table { min-width:560px; }
    .js-plotly-plot, .plotly, .main-svg { width:100% !important; }
    .race-row { flex-wrap:wrap; }
}
@media (display-mode: standalone) { .block-container { padding-top:28px !important; } }
.js-plotly-plot .plotly .main-svg { max-width:100% !important; height:auto !important; }
"""


_COMMENTO_CSS = re.compile(r"/\*.*?\*/", re.S)


def senza_tag(css: str) -> str:
    """
    Toglie i caratteri di maggiore e minore dai commenti del CSS.

    MAI scrivere un tag HTML dentro un commento CSS. Un solo carattere di
    minore dentro `/* ... */` fa buttare via dal filtro di sicurezza di
    Streamlit **tutto** il blocco `<style>`: non una regola, tutte. L'app
    resta senza un grammo di CSS, la barra in basso perde il `position:
    fixed` e si ritrova in cima alla pagina, le schede si sfasciano, e non
    compare nessun errore da nessuna parte. E' successo il 26/10/2026, con
    tre caratteri dentro tre commenti.

    Qui i commenti si ripuliscono da soli, cosi' la cosa non puo' ricapitare
    per distrazione: dentro un commento le parentesi angolari diventano le
    loro cugine tipografiche, che non vogliono dire niente per nessun filtro.
    Fuori dai commenti non si tocca niente: un selettore CSS non ha mai
    bisogno di un minore, e se ce ne fosse uno sarebbe un errore da vedere.
    """
    return _COMMENTO_CSS.sub(
        lambda m: m.group(0).replace("<", "‹").replace(">", "›"), css)


def variabili_css() -> str:
    """
    Il blocco :root con i colori del tema attivo.

    Serve a chi disegna fuori dalla pagina, dentro la cornice di un
    componente (il calendario dell'Agenda): li' il CSS dell'app non arriva,
    e copiarsi i colori vorrebbe dire vederli divergere al primo ritocco.
    """
    return _ROOT_LIGHT if is_light() else _ROOT_DARK


def inject_css() -> None:
    """Da chiamare una volta per rerun, subito dopo set_page_config."""
    root = _ROOT_LIGHT if is_light() else _ROOT_DARK
    extra = _LIGHT_FIXES if is_light() else ""
    css = senza_tag(f"{root}{_BASE}{extra}")
    st.html(f"{_FONTS}<style>{css}</style>")


# ══════════════════════════════════════════════════════════════════
# Formattazione
# ══════════════════════════════════════════════════════════════════

def fmt_time(sec: float | None) -> str:
    """
    Secondi -> formato gara:
        28.14"        sotto il minuto
        1:05.43       sotto l'ora
        01:29:18.50   dall'ora in su (fondo, 1500, maratone)
    """
    if sec is None or (isinstance(sec, float) and math.isnan(sec)):
        return "—"
    sec = float(sec)
    segno = "-" if sec < 0 else ""
    sec = abs(sec)
    ore = int(sec // 3600)
    minuti = int((sec % 3600) // 60)
    resto = sec % 60
    if ore:
        return f"{segno}{ore:02d}:{minuti:02d}:{resto:05.2f}"
    if minuti:
        return f"{segno}{minuti}:{resto:05.2f}"
    return f"{segno}{resto:.2f}\""


def fmt_delta(sec: float | None) -> str:
    if sec is None or (isinstance(sec, float) and math.isnan(sec)):
        return "—"
    return f"{'+' if sec > 0 else ''}{sec:.2f}"


def delta_html(d: float | None, unit: str = "s") -> str:
    """Nel nuoto meno e' meglio: il segno negativo e' verde."""
    if d is None or (isinstance(d, float) and math.isnan(d)):
        return '<span class="delta-neu">—</span>'
    sign = "+" if d > 0 else ""
    cls = "delta-neg" if d > 0 else "delta-pos"
    return f'<span class="{cls}">{sign}{d:.2f}{unit}</span>'


def rank_html(r: int) -> str:
    if r == 1:
        return '<span class="rank-1">🥇 1°</span>'
    if r == 2:
        return '<span class="rank-2">🥈 2°</span>'
    if r == 3:
        return '<span class="rank-3">🥉 3°</span>'
    return f'<span class="rank-n">{r}°</span>'


def improvement_grade(pct: float | None) -> tuple[str, str]:
    if pct is None:
        return ("—", "Nessun confronto disponibile")
    if pct < -3.0:
        return ("A+", "Miglioramento eccellente")
    if pct < -1.5:
        return ("A", "Ottimo miglioramento")
    if pct < -0.5:
        return ("B", "Buon progresso")
    if pct < 0.0:
        return ("C+", "Leggero miglioramento")
    if pct < 1.0:
        return ("C", "Prestazione stabile")
    return ("D", "Tempo in calo")


def fmt_int(v) -> str:
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    try:
        return str(int(v))
    except (ValueError, TypeError):
        return str(v)


def pool_label(v, breve: bool = False) -> str:
    """
    Etichetta della vasca. A DB le gare di fondo hanno pool_length uguale alla
    distanza (3000, 3300, 5000), quindi tutto cio' che non e' 25 o 50 e'
    acqua libera e non va scritto come "vasca 5000m".
    """
    try:
        n = int(v)
    except (TypeError, ValueError):
        return "—"
    if n in (25, 50):
        return f"{n}m" if breve else f"vasca {n}m"
    return "acque libere"


def section(title: str) -> None:
    st.markdown(f'<div class="section-title">{title}</div>', unsafe_allow_html=True)


def kpi(value: str, label: str, tone: str = "") -> str:
    small = " small" if len(str(value)) > 6 else ""
    return (f'<div class="kpi-wrap"><div class="kpi-val {tone}{small}">{value}</div>'
            f'<div class="kpi-lbl">{label}</div></div>')


# ══════════════════════════════════════════════════════════════════
# Plotly
# ══════════════════════════════════════════════════════════════════

def plotly_layout(title: str = "") -> dict:
    p = palette()
    return dict(
        title=dict(text=title, font=dict(family="Bebas Neue", size=18, color=p["teal2"]), x=0),
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Barlow Condensed", color=p["muted"]),
        legend=dict(bgcolor="rgba(0,0,0,0)", font=dict(color=p["muted"])),
        margin=dict(l=10, r=10, t=40, b=10),
        autosize=True,
    )


def apply_axes(fig):
    p = palette()
    fig.update_xaxes(gridcolor=p["grid"], zerolinecolor=p["zero"])
    fig.update_yaxes(gridcolor=p["grid"], zerolinecolor=p["zero"])
    return fig


def chart(fig, height: int = RESP_H) -> None:
    fig.update_layout(height=height)
    st.plotly_chart(fig, use_container_width=True,
                    config={"responsive": True, "displayModeBar": False})
