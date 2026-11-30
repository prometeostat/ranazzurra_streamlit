"""
views/aquasport.py — Cerca > Aquasport, le classifiche del circuito.

Tre viste sulla stagione scelta, e il bottone Regole punti che apre una
finestra con le regole del circuito:
  - Societa': la classifica di societa' dopo la giornata che si sceglie,
    con i punti giornata per giornata sotto a ogni nome;
  - Giornata: i nostri atleti in una giornata, punti in assoluta, in
    categoria e totale; toccando la riga si apre il dettaglio gara per gara;
  - Atleti: la classifica cumulata dei nostri sulla stagione, e da li' si
    salta alla classifica di una giornata.

I conti stanno in aquasport.py e i punti arrivano dal file caricato in
Gestione > Aquasport: questa pagina li mette in fila e li disegna, niente
di piu'. Niente tabelle HTML: su un telefono cinque colonne escono dallo
schermo, quindi ogni riga e' una griglia e il dettaglio si apre sul posto
(<details>, nessun rerun).
"""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

import aquasport as aq
import auth
import data
import season as season_mod
from theme import fmt_time, pool_label, rank_html
from views._common import nome_collegato, page_header

VISTE = ("Società", "Giornata", "Atleti")

# Le regole come sono scritte nei documenti del progetto (regolamento del
# 16° circuito, art. 7, 10 e 11, e le letture adottate per calcolare la 1a
# giornata 2026). Qui si raccontano e basta: i conti non li fa la pagina,
# i punti arrivano gia' fatti dal file di ogni giornata.
REGOLE = """
**In ogni gara le classifiche sono due**, l'assoluta e quella di categoria.
Ai primi nove di ognuna vanno 10, 8, 7, 6, 5, 4, 3, 2 e 1 punti (art. 10).
Un atleta può quindi fare punti due volte nella stessa gara, e il suo totale
è la somma: punti assoluta più punti categoria.

**Pari merito.** A pari tempo i punti delle posizioni coinvolte si dividono
in parti uguali: due atleti secondi a pari merito prendono
(8 + 7) / 2 = 7,5 punti a testa. Da qui vengono i mezzi punti.

**Due per società.** Il regolamento dice «solo 2 atleti per società per ogni
gara, sia nella classifica assoluta che in quella per categoria» (art. 11).
In ogni classifica fanno punti i primi due di ogni società: il terzo non
prende punti e non occupa la posizione, che passa al primo atleta utile
delle altre società.

**Staffette.** Valgono punteggio doppio: 20, 16, 14, 12, 10, 8, 6, 4 e 2
(art. 10). Per ogni società porta punti una sola staffetta, le altre nuotano
fuori gara (art. 7). In questa pagina contano per la società e non per la
classifica dei singoli atleti.

**Categorie.** Le fasce di cinque anni del master (M20, M25, M30...),
sull'età al 31 dicembre dell'anno in cui finisce la stagione. Sotto i
vent'anni c'è una categoria unica, U20. Quando la giornata ha due turni,
giovanile e master, ogni turno fa classifiche a sé, e nel giovanile, dove
sono tutti U20, la classifica di categoria coincide con l'assoluta.

**Le classifiche di questa pagina.** Quella di società è la somma dei punti
di tutte le partenze, staffette comprese, giornata dopo giornata. Quella
degli atleti somma i punti delle loro gare individuali. Niente scarti e
niente bonus; a parità di punti, stessa posizione.

Il riepilogo della 1ª giornata 2026 non riportava i punti: sono stati
calcolati con queste regole. Dove il regolamento si presta a più letture
(i due per società, la categoria unica sotto i vent'anni) qui sopra c'è
quella usata.
"""


@st.dialog("Regole punti")
def _regole() -> None:
    st.markdown(REGOLE)


page_header("Aquasport", "Circuito di società")

if not data.aquasport_pronta():
    st.info("Le classifiche del circuito non sono ancora attive: manca la "
            "tabella dei risultati a database. Si accendono da sole appena "
            "l'amministratore lancia la migrazione.")
    st.stop()

tutte = data.load_aquasport_giornate()
if tutte.empty:
    st.info("Nessuna giornata del circuito a database.")
    st.stop()

club = data.load_club()
me = (auth.current_user() or {}).get("athlete_id")

# ── Stagione ──────────────────────────────────────────────────────
# Si possono scegliere le stagioni che hanno almeno una giornata caricata,
# piu' quella in corso se ha giornate in calendario: e' la stagione che
# interessa anche quando non si e' ancora nuotato niente.
in_corso = season_mod.current_season_year()
con_dati = set(tutte.loc[tutte["righe"] > 0, "stagione"].astype(int))
stagioni = sorted(con_dati | ({in_corso} if (tutte["stagione"] == in_corso).any()
                              else set()), reverse=True)
if not stagioni:
    st.info("Nessuna giornata del circuito caricata.")
    st.stop()
if st.session_state.get("aq_stagione") not in stagioni:
    st.session_state["aq_stagione"] = stagioni[0]
if len(stagioni) > 1:
    st.selectbox("Stagione", stagioni, key="aq_stagione",
                 format_func=season_mod.label)
sy = int(st.session_state["aq_stagione"])

giornate = aq.numera_giornate(tutte[tutte["stagione"] == sy])
caricate = giornate[giornate["righe"] > 0].reset_index(drop=True)
ETICHETTE = {int(r["comp_id"]): aq.etichetta_giornata(r)
             for r in giornate.to_dict("records")}
NUMERO = {int(r["comp_id"]): int(r["numero"]) for r in giornate.to_dict("records")}


def _calendario() -> None:
    """Le giornate della stagione in una striscia: fatte e da fare."""
    pezzi = []
    for r in giornate.to_dict("records"):
        fatta = int(r["righe"]) > 0
        quando = pd.Timestamp(r["start_date"]).strftime("%d/%m")
        titolo = html.escape(f"{r['nome']} · "
                             f"{pd.Timestamp(r['start_date']).strftime('%d/%m/%Y')}"
                             f" · {pool_label(r.get('vasca'))}", quote=True)
        pezzi.append(
            f'<span class="aq-gg{" aq-gg-fatta" if fatta else ""}" title="{titolo}">'
            f'<b>{int(r["numero"])}ª</b> {quando}'
            f'{" ✓" if fatta else ""}</span>')
    st.html(f'<div class="aq-cal">{"".join(pezzi)}</div>')


_calendario()
st.caption(f"{len(giornate)} giornate in {season_mod.label(sy)}, "
           f"{len(caricate)} con i risultati caricati.")
if st.button("Regole punti", icon="📖", key="aq_regole"):
    _regole()

if caricate.empty:
    st.info("Per questa stagione non ci sono ancora risultati caricati.")
    st.stop()

ris = data.load_aquasport_risultati(tuple(int(c) for c in caricate["comp_id"]))

# ── Salto da Atleti a Giornata ────────────────────────────────────
# Il callback gira prima che i widget si disegnino, quindi puo' cambiare la
# vista e la giornata scelte senza l'errore "widget gia' creato".


def _vai_giornata() -> None:
    scelta = st.session_state.get("aq_vai")
    if scelta is None:
        return
    st.session_state["aq_vista"] = "Giornata"
    st.session_state["aq_giornata"] = int(scelta)
    st.session_state["aq_vai"] = None


if st.session_state.get("aq_vista") not in VISTE:
    st.session_state["aq_vista"] = VISTE[0]
vista = st.radio("Classifica", VISTE, horizontal=True, key="aq_vista",
                 label_visibility="collapsed")


# ══════════════════════════════════════════════════════════════════
# Pezzi di HTML
# ══════════════════════════════════════════════════════════════════

def _p(v) -> str:
    return aq.fmt_punti(v)


def _testa(*colonne: str, classe: str) -> str:
    celle = "".join(f"<span>{c}</span>" for c in colonne)
    return f'<div class="aq-testa {classe}">{celle}</div>'


def _gara(g: dict) -> str:
    """Una partenza nel dettaglio: gara e tempo, poi assoluta e categoria."""
    if g.get("esito"):
        tempo = html.escape(str(g["esito"]))
    else:
        tempo = fmt_time(g.get("tempo_sec"))
    fase = f' · {html.escape(str(g["fase"]))}' if g.get("fase") else ""

    def _parte(nome: str, pos, punti) -> str:
        dove = f"{int(pos)}°" if pos is not None and not pd.isna(pos) else "—"
        return (f'<span class="aq-parte">{nome} {dove} '
                f'<b>{_p(punti)}</b></span>')

    cat = html.escape(str(g.get("categoria") or "cat."))
    return (f'<div class="aq-gara"><span class="aq-gara-nome">'
            f'{html.escape(str(g["gara"]))}{fase} · <b>{tempo}</b></span>'
            f'<span class="aq-gara-punti">'
            f'{_parte("ass.", g.get("pos_assoluta"), g.get("punti_assoluta"))}'
            f'{_parte(cat, g.get("pos_categoria"), g.get("punti_categoria"))}'
            f'</span></div>')


def _mio(athlete_id) -> bool:
    return (me is not None and athlete_id is not None
            and not pd.isna(athlete_id) and int(athlete_id) == int(me))


# ══════════════════════════════════════════════════════════════════
# Societa'
# ══════════════════════════════════════════════════════════════════

def vista_societa() -> None:
    numeri = [int(n) for n in caricate["numero"]]
    if st.session_state.get("aq_dopo") not in numeri:
        st.session_state["aq_dopo"] = numeri[-1]
    if len(numeri) > 1:
        st.selectbox(
            "Classifica dopo la", numeri, key="aq_dopo",
            format_func=lambda n: ETICHETTE[int(giornate.loc[
                giornate["numero"] == n, "comp_id"].iloc[0])])
    dopo = int(st.session_state["aq_dopo"])
    cs = aq.classifica_societa(ris, giornate, fino_a=dopo, club=club)
    if cs.empty:
        st.info("Nessun punto caricato fino a questa giornata.")
        return
    fino = giornate[giornate["numero"] <= dopo]

    righe = []
    for r in cs.to_dict("records"):
        per = r["per_giornata"]
        partenze = r["partenze"]
        sotto = " · ".join(
            f'{int(g["numero"])}ª {_p(per[int(g["comp_id"])]) if int(g["comp_id"]) in per else "—"}'
            for g in fino.to_dict("records"))
        dettaglio = "".join(
            f'<div class="aq-gara"><span class="aq-gara-nome">'
            f'{html.escape(ETICHETTE[int(g["comp_id"])])}</span>'
            f'<span class="aq-gara-punti">'
            + (f'<span class="aq-parte">{partenze[int(g["comp_id"])]} partenze '
               f'<b>{_p(per[int(g["comp_id"])])}</b></span>'
               if int(g["comp_id"]) in per else
               '<span class="aq-parte">assente</span>')
            + '</span></div>'
            for g in fino.to_dict("records"))
        classe = " aq-mia" if r["nostra"] else ""
        righe.append(
            f'<details class="aq-riga{classe}"><summary class="aq-sum aq-g3">'
            f'<span class="aq-pos">{rank_html(int(r["posizione"]))}</span>'
            f'<span class="aq-chi"><span class="aq-nome">'
            f'{html.escape(str(r["societa"]))}</span>'
            f'<span class="aq-sotto">{sotto}</span></span>'
            f'<span class="aq-tot">{_p(r["totale"])}</span>'
            f'</summary><div class="aq-det">{dettaglio}</div></details>')
    st.html(f'<div class="aq-lista">'
            f'{_testa("Pos.", "Società", "Punti", classe="aq-g3")}'
            f'{"".join(righe)}</div>')
    st.caption(
        "La somma dei punti di tutte le partenze della società, staffette "
        "comprese, dalla prima giornata a quella scelta.")


# ══════════════════════════════════════════════════════════════════
# Giornata
# ══════════════════════════════════════════════════════════════════

def vista_giornata() -> None:
    ids = [int(c) for c in caricate["comp_id"]]
    if st.session_state.get("aq_giornata") not in ids:
        st.session_state["aq_giornata"] = ids[-1]
    st.selectbox("Giornata", ids, key="aq_giornata",
                 format_func=lambda c: ETICHETTE[int(c)])
    comp_id = int(st.session_state["aq_giornata"])
    info = giornate[giornate["comp_id"] == comp_id].iloc[0].to_dict()

    # La nostra posizione fra le societa' quel giorno, per dare il quadro.
    sola = giornate[giornate["comp_id"] == comp_id].copy()
    sola["numero"] = 1
    cs = aq.classifica_societa(ris, sola, club=club)
    nostra = cs[cs["nostra"]]
    cg = aq.classifica_giornata(ris, comp_id, club)

    testo = nome_collegato(info, info.get("nome"))
    quadro = ""
    if not nostra.empty:
        n = nostra.iloc[0]
        quadro = (f'{int(n["posizione"])}ª società su {len(cs)} con '
                  f'<b>{_p(n["totale"])}</b> punti · ')
    quadro += (f'{len(cg)} atleti, '
               f'{sum(len(g) for g in cg["gare"])} partenze individuali'
               if not cg.empty else "nessun nostro atleta")
    st.html(f'<div class="aq-info"><div class="aq-info-nome">{testo}</div>'
            f'<div class="aq-info-sotto">'
            f'{pd.Timestamp(info["start_date"]).strftime("%d/%m/%Y")} · '
            f'{pool_label(info.get("vasca"))} · {quadro}</div></div>')
    if cg.empty:
        st.info("In questa giornata non ci sono partenze individuali dei "
                "nostri atleti.")
        return

    righe = []
    for r in cg.to_dict("records"):
        classe = " aq-mia" if _mio(r["athlete_id"]) else ""
        cat = (f'<span class="badge-cat">{html.escape(str(r["categoria"]))}</span>'
               if r.get("categoria") else "")
        gare = "".join(_gara(g) for g in r["gare"])
        righe.append(
            f'<details class="aq-riga{classe}"><summary class="aq-sum aq-g5">'
            f'<span class="aq-pos">{rank_html(int(r["posizione"]))}</span>'
            f'<span class="aq-chi"><span class="aq-nome">'
            f'{html.escape(str(r["atleta"]))}</span>{cat}</span>'
            f'<span class="aq-num">{_p(r["punti_assoluta"])}</span>'
            f'<span class="aq-num">{_p(r["punti_categoria"])}</span>'
            f'<span class="aq-tot">{_p(r["totale"])}</span>'
            f'</summary><div class="aq-det">{gare}</div></details>')
    st.html(f'<div class="aq-lista">'
            f'{_testa("Pos.", "Atleta", "Ass.", "Cat.", "Tot.", classe="aq-g5")}'
            f'{"".join(righe)}</div>')
    st.caption(
        "I nostri atleti della giornata con i punti della classifica assoluta, "
        "di quella di categoria e il totale, che è la loro somma. Toccando la "
        "riga si vedono le gare, con posizione e punti in ognuna delle due "
        "classifiche. Le staffette non ci sono: contano per la società.")


# ══════════════════════════════════════════════════════════════════
# Atleti
# ══════════════════════════════════════════════════════════════════

def vista_atleti() -> None:
    ca = aq.classifica_atleti(ris, caricate, club)
    if ca.empty:
        st.info("Nessun nostro atleta nelle giornate caricate.")
        return
    ids = [int(c) for c in caricate["comp_id"]]
    st.pills("Classifica di giornata", ids, key="aq_vai",
             selection_mode="single", on_change=_vai_giornata,
             format_func=lambda c: f'{NUMERO[int(c)]}ª · '
             f'{pd.Timestamp(giornate.loc[giornate["comp_id"] == c, "start_date"].iloc[0]).strftime("%d/%m")}')

    righe = []
    for r in ca.to_dict("records"):
        per = r["per_giornata"]
        sotto = " · ".join(
            f'{NUMERO[c]}ª {_p(per[c]["totale"])}' if c in per else f'{NUMERO[c]}ª —'
            for c in ids)
        dettaglio = "".join(
            f'<div class="aq-gara"><span class="aq-gara-nome">'
            f'{html.escape(ETICHETTE[c])}</span><span class="aq-gara-punti">'
            + (f'<span class="aq-parte">ass. <b>{_p(per[c]["assoluta"])}</b></span>'
               f'<span class="aq-parte">cat. <b>{_p(per[c]["categoria"])}</b></span>'
               f'<span class="aq-parte">tot. <b>{_p(per[c]["totale"])}</b></span>'
               if c in per else '<span class="aq-parte">non ha gareggiato</span>')
            + '</span></div>'
            for c in ids)
        classe = " aq-mia" if _mio(r["athlete_id"]) else ""
        righe.append(
            f'<details class="aq-riga{classe}"><summary class="aq-sum aq-g3">'
            f'<span class="aq-pos">{rank_html(int(r["posizione"]))}</span>'
            f'<span class="aq-chi"><span class="aq-nome">'
            f'{html.escape(str(r["atleta"]))}</span>'
            f'<span class="aq-sotto">{sotto}</span></span>'
            f'<span class="aq-tot">{_p(r["totale"])}</span>'
            f'</summary><div class="aq-det">{dettaglio}</div></details>')
    st.html(f'<div class="aq-lista">'
            f'{_testa("Pos.", "Atleta", "Punti", classe="aq-g3")}'
            f'{"".join(righe)}</div>')
    st.caption(
        "La somma delle classifiche di giornata dei nostri atleti, senza "
        "scarti. Sotto al nome i punti di ogni giornata, il trattino dove non "
        "c'erano; toccando la riga si vede quanto viene dall'assoluta e quanto "
        "dalla categoria. I bottoni in alto aprono la classifica di una "
        "giornata.")


if vista == "Società":
    vista_societa()
elif vista == "Giornata":
    vista_giornata()
else:
    vista_atleti()
