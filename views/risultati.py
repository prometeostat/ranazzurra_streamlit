"""
views/risultati.py — risultati di una manifestazione, gara per gara.

Si sceglie il periodo, poi la manifestazione, poi si clicca Visualizza: sotto
esce l'elenco delle gare e, dentro ogni gara, gli iscritti con tempo e
punteggio. Il punteggio e' quello FIN sulle gare del calendario federale e
quello del regolamento Acquasport sulle giornate di circuito: l'etichetta lo
dice, perche' sono due grandezze diverse nello stesso campo.

Il bottone non e' un vezzo: l'elenco va letto dal database e con "tutte le
stagioni" nel menu ci sono centinaia di manifestazioni. Cosi' si scorre il
menu senza che l'app parta a interrogare a ogni passaggio.

Qui si cerca e si consulta, non si gestiscono iscrizioni: per quelle c'e'
Cerca, Iscrizioni, e il bottone accanto a ogni manifestazione in Agenda.
"""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

import auth
import data
import season as season_mod
from theme import fmt_time, pool_label
from views._common import (apply_fin, blocchi_programma, etichetta_punti,
                           fin_filter, inline_filters, page_header,
                           season_year)

# Quanto avanti si guarda, come in Agenda: le manifestazioni piu' in la'
# esistono a calendario ma non hanno ancora niente da mostrare qui, e
# allungherebbero il menu per nulla.
ORIZZONTE = 75
OGGI = pd.Timestamp.today().normalize()

page_header("Manifestazioni", "Gare, iscritti e tempi")

# ── Scelta ────────────────────────────────────────────────────────


def _scorda() -> None:
    """Cambiando periodo o manifestazione la tabella sparisce: resterebbe
    appesa a una scelta che non e' piu' quella a video."""
    st.session_state.pop("mf_vista", None)


inline_filters("mf", pool=False, on_fin=_scorda)

# Si arriva dal calendario dell'Agenda, toccando il riassunto di una
# manifestazione passata: si apre direttamente quella, senza passare dal
# menu e da Visualizza. Il calendario ha gia' portato il periodo sulla
# stagione giusta. Si toglie subito dalla sessione, cosi' al prossimo giro
# la pagina torna quella di sempre.
_da_agenda = st.session_state.pop("mf_da_agenda", None)

agenda = apply_fin(data.load_agenda(season_year())).copy()
if not agenda.empty:
    agenda["start_date"] = pd.to_datetime(agenda["start_date"], errors="coerce")
    # Solo quelle dove c'e' qualcosa di nostro: nel passato sono i risultati,
    # nel futuro gli iscritti, e a database sono la stessa riga di
    # athlete_races, una con il tempo e l'altra ancora senza.
    agenda = agenda[agenda["nostre_gare"].fillna(0) > 0]
    # Il futuro si guarda fino a ORIZZONTE giorni: oltre ci sono solo
    # iscrizioni che non si possono nemmeno fare ancora.
    agenda = agenda[agenda["start_date"]
                    <= OGGI + pd.Timedelta(days=ORIZZONTE)]
    agenda = agenda.sort_values("start_date", ascending=False)

if agenda.empty:
    st.info("Nessuna manifestazione con nostri risultati o iscritti nel "
            "periodo selezionato. Allarga il periodo a tutte le stagioni.")
    st.stop()

ELENCO = {int(r["comp_id"]): r for r in agenda.to_dict("records")}

if _da_agenda is not None and int(_da_agenda) in ELENCO:
    st.session_state["mf_scelta"] = int(_da_agenda)
    st.session_state["mf_vista"] = int(_da_agenda)


def _futura(r) -> bool:
    quando = r["start_date"]
    return (not pd.isna(quando)) and quando >= OGGI


def _etichetta_manif(comp_id: int) -> str:
    r = ELENCO[int(comp_id)]
    quando = r["start_date"]
    giorno = "—" if pd.isna(quando) else quando.strftime("%d/%m/%Y")
    coda = "  ·  da nuotare" if _futura(r) else ""
    return f"{giorno} · {str(r.get('nome') or 'Manifestazione')}{coda}"


opzioni = list(ELENCO)
if st.session_state.get("mf_scelta") not in opzioni:
    st.session_state["mf_scelta"] = opzioni[0]
    _scorda()
scelta = st.selectbox("Manifestazione", opzioni, key="mf_scelta",
                      format_func=_etichetta_manif, on_change=_scorda,
                      help="Ci sono le manifestazioni del periodo in cui "
                           "abbiamo gareggiato, dalla piu' recente.")
# Quante ne contiene il menu: chiuso mostra solo la prima, e senza questa
# riga sembra che il periodo ne abbia una sola.
_quante = len(opzioni)
st.caption(
    f"{_quante} manifestazion{'e' if _quante == 1 else 'i'} nel periodo "
    f"{season_mod.label(season_year()).lower()}, dalla più recente."
    if _quante else "Nessuna manifestazione nel periodo.")

if st.button("Visualizza", type="primary", use_container_width=True):
    st.session_state["mf_vista"] = int(scelta)

vista = st.session_state.get("mf_vista")
if vista is None or int(vista) not in ELENCO:
    st.caption("Scegli il periodo e la manifestazione, poi premi Visualizza.")
    st.stop()

# ── Testata della manifestazione ──────────────────────────────────
riga = ELENCO[int(vista)]
quando = riga["start_date"]
giorno = "—" if pd.isna(quando) else quando.strftime("%d/%m/%Y")
nome_grezzo = str(riga.get("nome") or "Manifestazione")
nome = html.escape(nome_grezzo)
url = (str(riga.get("pdf_link") or "").strip()
       or str(riga.get("website_link") or "").strip())
if url.lower().startswith(("http://", "https://")):
    nome = (f'<a href="{html.escape(url, quote=True)}" target="_blank" '
            f'rel="noopener">{nome} ↗</a>')

res = data.load_competition_results(int(vista))

# I segni accanto ai tempi: personale, migliore delle ultime stagioni,
# primo tempo. Si chiede il calcolo solo se c'e' almeno un tempo, cosi' una
# manifestazione ancora da nuotare non costa una query in piu'. Il filtro
# FIN vale sullo storico, come in Scheda atleta.
PRIMATI: dict = {}
if not res.empty and res["time_sec"].notna().any() and not pd.isna(
        riga["start_date"]):
    PRIMATI = data.load_primati(int(vista), riga["start_date"], fin_filter())

# Emoji, titolo per il passaggio del mouse, e parola per la legenda in
# fondo. Le emoji sono scelte fra quelle che l'app non usa gia' per altro:
# niente medaglie (posizioni), stelle (preferiti), pallini (certificati) o
# coppa (Classifiche).
ICONE = {
    data.PRIMO: ("🆕", "Primo tempo in questa gara e vasca",
                 "primo tempo in quella gara e vasca"),
    data.PB: ("🔥", "Personale: il miglior tempo di sempre in questa gara "
                   "e vasca", "personale"),
    data.RECENTE: ("📈", f"Miglior tempo delle ultime "
                         f"{data.STAGIONI_RECENTI} stagioni in questa gara "
                         f"e vasca",
                   f"miglior tempo delle ultime {data.STAGIONI_RECENTI} "
                   f"stagioni"),
}


def _segno(r: dict) -> str:
    """L'emoji accanto al tempo, o niente."""
    esito = PRIMATI.get((int(r["race_id"]), int(r["athlete_id"])))
    if not esito or esito not in ICONE:
        return ""
    emoji, titolo, _ = ICONE[esito]
    titolo = html.escape(titolo, quote=True)
    return (f'<span class="mf-segno" title="{titolo}" '
            f'aria-label="{titolo}">{emoji}</span>')


n_gare = 0 if res.empty else len(
    res.groupby(["is_relay", "stroke", "distance", "pool_length"], dropna=False))
n_atleti = 0 if res.empty else int(res["athlete_id"].nunique())

meta = [str(riga.get("organizzatore") or "").strip() or "—"]
if riga.get("vasche"):
    meta.append("vasca " + str(riga["vasche"]).replace("/", "m e ") + "m")
meta.append(f"{n_gare} gare")
meta.append(f"{n_atleti} atleti")

# Il bollino dice subito se i tempi valgono per le graduatorie federali.
ufficiale = bool(riga.get("is_fin"))
SPENTO = ("background:rgba(164,182,210,0.12);border-color:var(--border);"
          "color:var(--muted)")
bollino = (f'<span class="badge-cat" style="margin-left:8px;'
           f'{"" if ufficiale else SPENTO}">'
           f'{"FIN" if ufficiale else "non ufficiale"}</span>')

st.markdown(f'''<div class="ag-card">
  <div class="ag-data">{giorno}{bollino}</div>
  <div class="ag-nome">{nome}</div>
  <div class="ag-meta">{html.escape(" · ".join(meta))}</div>
</div>''', unsafe_allow_html=True)

if res.empty:
    st.info("Nessun risultato a database per questa manifestazione.")
    st.stop()

# ── Gare ──────────────────────────────────────────────────────────
# La categoria master dipende dalla stagione in cui si e' nuotato, non da
# quella che stiamo guardando: settembre fa da spartiacque.
_d = pd.to_datetime(res["comp_date"].iloc[0], errors="coerce")
stagione = (season_mod.current_season_year() if pd.isna(_d)
            else (_d.year if _d.month >= 9 else _d.year - 1))

me = (auth.current_user() or {}).get("athlete_id")


def _categoria(r: dict) -> str:
    """Categoria di quella stagione. Nei giovanili non c'e' la fascia, e in
    gare miste senza il sesso non si capirebbe chi e' chi."""
    anno = r.get("birth_year")
    if pd.isna(anno):
        return "—"
    cat = season_mod.master_category(int(anno), stagione, r.get("sex"))
    if cat == "Giovanile":
        return f"Giov. {str(r.get('sex') or '').upper()[:1] or '—'}"
    return cat


def _blocco(relay: bool, stroke: str, dist: str, pool, g: pd.DataFrame) -> str:
    titolo = f"Staffetta {dist} {stroke}" if relay else f"{stroke} {dist}m"
    tempi = int(g["time_sec"].notna().sum())
    cappello = f"{pool_label(pool)} · {len(g)} iscritti"
    if tempi < len(g):
        cappello += f" · {tempi} con tempo"

    record = g.to_dict("records")
    # Il segno solo sulle individuali: nelle staffette il tempo e' della
    # squadra, e la query non le guarda nemmeno.
    segni = ["" if relay or pd.isna(r["time_sec"]) else _segno(r)
             for r in record]
    # Se nel riquadro c'e' almeno un segno, tutte le righe gli tengono il
    # posto, anche vuoto: i tempi sono allineati a destra e si leggono in
    # colonna, e un'emoji solo su alcune righe li farebbe slittare. Dove
    # non c'e' nessun segno non si tiene il posto, per non lasciare un buco.
    posto = '<span class="mf-segno" aria-hidden="true"></span>'
    if any(segni):
        segni = [s_ or posto for s_ in segni]

    righe = ""
    for i, r in enumerate(record, start=1):
        mio = me is not None and int(r["athlete_id"]) == int(me)
        # Nelle staffette il tempo e' quello della squadra, ripetuto su ogni
        # frazionista: numerare i frazionisti darebbe una classifica finta.
        pos = "" if relay or pd.isna(r["time_sec"]) else f"{i}"
        tempo = fmt_time(r["time_sec"]) if pd.notna(r["time_sec"]) else "—"
        segno = segni[i - 1]
        # i punti si chiamano col nome giusto: FIN sulle gare federali,
        # Acquasport sulle giornate di circuito
        punti = ("" if pd.isna(r.get("fin_score"))
                 else f'{int(r["fin_score"])} '
                      f'{etichetta_punti(r.get("is_fin"))}')
        righe += (
            f'<div class="mf-row{" mf-mio" if mio else ""}">'
            f'<div class="mf-pos">{pos}</div>'
            f'<div class="mf-chi"><div class="mf-nome">'
            f'{html.escape(str(r["full_name"]).title())}</div>'
            f'<span class="badge-cat">{_categoria(r)}</span></div>'
            f'<div class="mf-dx"><div class="mf-tempo">{tempo}{segno}</div>'
            f'<div class="mf-punti">{punti}</div></div>'
            f'</div>'
        )

    return (
        f'<div class="glass-card" style="padding:12px 10px;margin-bottom:10px">'
        f'<div class="combo-head"><div class="combo-name">{html.escape(titolo)}'
        f'</div><div class="combo-pb">{html.escape(cappello)}</div></div>'
        f'{righe}</div>'
    )


def _gruppi(fetta: pd.DataFrame) -> str:
    gruppi = fetta.groupby(["is_relay", "stroke", "distance", "pool_length"],
                           sort=False, dropna=False)
    return "".join(_blocco(bool(relay), str(stroke), str(dist), pool, g)
                   for (relay, stroke, dist, pool), g in gruppi)


# Prima le giornate e le fasce, dentro ognuna le gare. Il programma si
# compila in Anagrafica manifestazioni: dove non c'e', blocchi_programma
# restituisce un pezzo solo senza intestazione e l'elenco resta piatto.
pezzi = ""
for titolo, fetta in blocchi_programma(res):
    if titolo:
        pezzi += f'<div class="stroke-head">{html.escape(titolo)}</div>'
    pezzi += _gruppi(fetta)
st.html(pezzi)

# La legenda dei segni, con le sole voci che compaiono davvero in pagina:
# elencare un simbolo che non c'e' e' rumore. Sul telefono il titolo al
# passaggio del mouse non si vede, quindi e' qui che si spiegano.
_presenti = [e for e in (data.PB, data.RECENTE, data.PRIMO)
             if e in PRIMATI.values()]
if _presenti:
    _voci = ", ".join(f"{ICONE[e][0]} {ICONE[e][2]}" for e in _presenti)
    _con_chi = {
        None: "tutte le manifestazioni precedenti",
        True: "le sole manifestazioni FIN precedenti, come chiede il filtro",
        False: "le sole manifestazioni non FIN precedenti, come chiede il "
               "filtro",
    }.get(fin_filter(), "tutte le manifestazioni precedenti")
    st.caption(f"Accanto ai tempi: {_voci}. Il confronto è con {_con_chi}, "
               "a parità di gara e vasca.")

if _futura(riga):
    st.caption(
        f"{n_gare} gare e {n_atleti} atleti iscritti in {nome_grezzo}, "
        f"{giorno}: la manifestazione deve ancora essere nuotata, quindi i "
        "tempi sono quelli dichiarati in iscrizione e le posizioni non ci "
        "sono. Giornate e fasce orarie arrivano dal programma, che si "
        "compila in Gestione, Anagrafica manifestazioni."
    )
else:
    st.caption(
        f"{n_gare} gare e {n_atleti} atleti nostri in {nome_grezzo}, {giorno}. "
        "L'ordine dentro ogni gara e' quello del tempo; gli iscritti senza "
        "tempo (non partiti, ritirati o squalificati) restano in elenco senza "
        "posizione. Nelle staffette il tempo e' quello della squadra, uguale "
        "per tutti i frazionisti, e il punteggio non viene assegnato. I punti "
        + ("sono il punteggio FIN." if ufficiale else
           "sono quelli del regolamento Acquasport, non il punteggio FIN.")
        + f" La categoria e' quella della stagione {season_mod.label(stagione)}."
    )
