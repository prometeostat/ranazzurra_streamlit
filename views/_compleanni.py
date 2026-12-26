"""
views/_compleanni.py — gli auguri di compleanno in cima all'Agenda.

Ogni giorno, per tutto il giorno, chi apre l'Agenda vede una fascia con gli
auguri ai membri attivi della squadra (atleti e staff, `is_deleted` falso in
anagrafica) che compiono gli anni: nome e cognome, l'eta' no. Chi compie gli
anni, la prima volta che apre l'Agenda nella sessione, riceve anche una
finestra con i palloncini. Agli altri basta la fascia: una finestra a tutti
a ogni apertura stancherebbe presto.

Tre regole, decise il 26/12/2026:
  - il giorno e' quello italiano (`oggi_in_italia`): il server di Streamlit
    gira in UTC, e a mezzanotte e mezza gli auguri sarebbero ancora quelli
    di ieri;
  - chi e' nato il 29 febbraio, negli anni non bisestili, si festeggia il
    28;
  - le date segnaposto non si festeggiano. A dicembre 2026 nove attivi
    risultavano nati il 01/01, in anni diversi e senza accesso all'app:
    date messe quando si conosceva solo l'anno. L'elenco dei giorni da
    saltare sta nei secrets, [app] compleanni_esclusi = ["01-01"], e quando
    l'anagrafica sara' corretta basta svuotarlo, senza toccare il codice.

Le funzioni di calcolo sono pure e le provano i test; `mostra()` e' l'unica
che disegna.
"""
from __future__ import annotations

import datetime as _dt
import html

import pandas as pd
import streamlit as st

import auth
import data

# Se nei secrets non c'e' niente: il 01/01 e' la data segnaposto trovata in
# anagrafica (vedi sopra).
ESCLUSI_PREDEFINITI = ("01-01",)

# In sessione: il giorno in cui il festeggiato ha gia' visto la sua finestra.
_VISTA = "compleanno_finestra_vista"


def oggi_in_italia() -> _dt.date:
    """La data di oggi in Italia, qualunque sia il fuso del server."""
    try:
        from zoneinfo import ZoneInfo
        return _dt.datetime.now(ZoneInfo("Europe/Rome")).date()
    except Exception:
        return _dt.date.today()


def giorni_esclusi() -> set[str]:
    """I giorni "MM-GG" da non festeggiare, dai secrets o il predefinito.

    Prima si chiede se i secrets ci sono: leggerli quando il file manca fa
    comparire in pagina l'avviso rosso di Streamlit "No secrets found",
    anche dentro un try.
    """
    valori = None
    try:
        esiste = getattr(st.secrets, "load_if_toml_exists", None)
        if esiste is None or esiste():
            valori = (st.secrets.get("app") or {}).get("compleanni_esclusi")
    except Exception:
        valori = None
    if valori is None:
        valori = ESCLUSI_PREDEFINITI
    return {str(v).strip() for v in valori if str(v).strip()}


def compie_gli_anni(nascita, oggi: _dt.date) -> bool:
    """Se chi e' nato in quella data compie gli anni oggi.

    Il 29 febbraio, negli anni non bisestili, conta come 28.
    """
    q = pd.to_datetime(nascita, errors="coerce")
    if pd.isna(q):
        return False
    mese, giorno = q.month, q.day
    if (mese, giorno) == (2, 29):
        bisestile = (oggi.year % 4 == 0 and oggi.year % 100 != 0) or \
            oggi.year % 400 == 0
        if not bisestile:
            giorno = 28
    return (oggi.month, oggi.day) == (mese, giorno)


def _nome(r: dict) -> str:
    """Nome e cognome, con le maiuscole a posto: in anagrafica sono spesso
    tutti in maiuscolo."""
    pezzi = [str(r.get("first_name") or "").strip(),
             str(r.get("last_name") or "").strip()]
    return " ".join(p.title() for p in pezzi if p)


def festeggiati(persone: pd.DataFrame, oggi: _dt.date,
                esclusi: set[str] | None = None) -> list[dict]:
    """Chi compie gli anni oggi: [{athlete_id, nome}], per cognome e nome.

    `persone` e' il risultato di `data.load_compleanni`: gia' solo attivi e
    con la data di nascita. Le date nei giorni esclusi (le segnaposto) non
    contano.
    """
    esclusi = esclusi or set()
    fuori = []
    if persone is None or persone.empty:
        return fuori
    for r in persone.to_dict("records"):
        q = pd.to_datetime(r.get("birth_date"), errors="coerce")
        if pd.isna(q) or q.strftime("%m-%d") in esclusi:
            continue
        if not compie_gli_anni(q, oggi):
            continue
        nome = _nome(r)
        if not nome:
            continue
        fuori.append({"athlete_id": int(r["athlete_id"]), "nome": nome,
                      "_ordine": (str(r.get("last_name") or "").lower(),
                                  str(r.get("first_name") or "").lower())})
    fuori.sort(key=lambda x: x.pop("_ordine"))
    return fuori


def messaggio(nomi: list[str]) -> str:
    """'Buon compleanno, Mario Rossi!' o 'Buon compleanno a A, B e C!'."""
    if not nomi:
        return ""
    if len(nomi) == 1:
        return f"Buon compleanno, {nomi[0]}!"
    return f"Buon compleanno a {', '.join(nomi[:-1])} e {nomi[-1]}!"


@st.dialog("Auguri!")
def _finestra(nome: str) -> None:
    st.html(
        '<div class="compleanno-finestra">'
        '<div class="compleanno-torta">🎂</div>'
        f'<div class="compleanno-titolo">{html.escape(messaggio([nome]))}</div>'
        '<div class="compleanno-sotto">Tanti auguri da tutta la squadra.</div>'
        '</div>')
    if st.button("Grazie!", type="primary", use_container_width=True,
                 key="compleanno_grazie"):
        st.rerun()


def mostra(oggi: _dt.date | None = None) -> None:
    """La fascia degli auguri e, per il festeggiato, la finestra.

    Non deve mai rompere l'Agenda: se l'anagrafica non si legge, niente
    auguri e la pagina va avanti.
    """
    oggi = oggi or oggi_in_italia()
    try:
        chi = festeggiati(data.load_compleanni(), oggi, giorni_esclusi())
    except Exception:
        return
    if not chi:
        return

    st.html(
        '<div class="compleanno">'
        '<span class="compleanno-icona">🎂</span>'
        f'<span class="compleanno-testo">'
        f'{html.escape(messaggio([c["nome"] for c in chi]))}</span>'
        '</div>')

    # La finestra solo a chi compie gli anni, e chi e' davvero: chi sta
    # guardando come un altro atleta non riceve gli auguri dell'altro.
    io = auth.utente_vero() or {}
    mio = io.get("athlete_id")
    if mio is None:
        return
    mio_compleanno = next((c for c in chi if c["athlete_id"] == int(mio)),
                          None)
    if mio_compleanno is None:
        return
    if st.session_state.get(_VISTA) == oggi.isoformat():
        return
    st.session_state[_VISTA] = oggi.isoformat()
    st.balloons()
    _finestra(mio_compleanno["nome"])
