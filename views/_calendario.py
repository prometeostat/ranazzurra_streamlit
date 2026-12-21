"""
views/_calendario.py — il calendario dell'Agenda.

Il disegno lo fa un componente HTML/JS scritto da noi
(`componenti/calendario/index.html`, nessuna libreria): mese, frecce,
scorrimento col dito e scelta del giorno girano nel browser, senza un giro
di Python a ogni tocco. Qui si preparano gli eventi con le parole gia'
pronte e si decide dove porta il tocco su un riassunto:

  - manifestazione futura con la pre-iscrizione aperta -> Iscriviti, con
    quella manifestazione gia' scelta (`isc_comp`, come la fascia in cima);
  - futura ma non ancora aperta o gia' chiusa -> il riassunto lo dice e
    basta; se l'atleta e' gia' iscritto porta a Le mie iscrizioni, gia'
    aperta su quella manifestazione (`mie_da_agenda`);
  - passata o in corso, con nostri risultati -> Cerca > Manifestazioni con
    quella manifestazione gia' aperta (`mf_da_agenda`, letto da
    views/risultati.py), periodo sistemato da solo.

Le regole delle date non stanno qui: finestra, termine della squadra e
ultimo giorno utile sono quelli di `crud`, gli stessi della fascia e della
pagina Iscriviti. `eventi_calendario` e' pura (niente Streamlit, niente
database) e la provano i test.
"""
from __future__ import annotations

import datetime as _dt
import re
from pathlib import Path

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

import aquasport
import crud
import season as season_mod

_COMPONENTE = components.declare_component(
    "calendario_agenda",
    path=str(Path(__file__).resolve().parent.parent / "componenti" / "calendario"))

# Dove porta il tocco su un riassunto: azione mandata dal componente ->
# pagina. Le parole del collegamento stanno accanto.
ISCRIVITI, MIE, RISULTATI = "iscriviti", "mie", "risultati"
ETICHETTE = {
    ISCRIVITI: "Vai alla pre-iscrizione",
    MIE: "Vedi le mie iscrizioni",
    RISULTATI: "Vedi i risultati",
}

# Chiave in sessione dell'ultimo tocco gestito: il componente manda un
# valore nuovo a ogni tocco, e quello vecchio resta li' finche' non ne
# arriva un altro. Senza questo, tornando in Agenda si ripartirebbe.
_ULTIMO = "agenda_cal_gestito"


def tipo_manifestazione(nome, is_fin) -> str:
    """fin, aquasport o altro: decide colore del pallino ed etichetta.

    Le giornate del circuito si riconoscono dal nome, con la stessa regola
    della sezione Aquasport (`aquasport.NOME_GIORNATA`), e solo se non sono
    gare del calendario federale.
    """
    if bool(is_fin) and not pd.isna(is_fin):
        return "fin"
    if re.search(aquasport.NOME_GIORNATA, str(nome or ""), re.I):
        return "aquasport"
    return "altro"


def _gare(n: int) -> str:
    return "1 gara" if n == 1 else f"{n} gare"


def _data(v) -> _dt.date | None:
    q = pd.to_datetime(v, errors="coerce")
    return None if pd.isna(q) else q.date()


def _futura(r: dict, mie: int, atleta: bool, sola_lettura: bool,
            oggi: _dt.date) -> tuple[str, bool, str | None]:
    """(riga di stato, urgente, azione) di una manifestazione da nuotare."""
    apertura, chiusura = r.get("open_registration_date"), r.get(
        "close_registration_date")
    da = crud.primo_giorno_utile(apertura)
    fino = crud.ultimo_giorno_utile(chiusura)
    aperta, _ = crud.stato_finestra(apertura, chiusura, oggi)

    if aperta:
        if not atleta:
            return (f"Pre-iscrizioni aperte fino al {fino:%d/%m/%Y}", False,
                    None)
        azione = None if sola_lettura else ISCRIVITI
        if mie:
            return (f"Sei pre-iscritto a {_gare(mie)} · puoi cambiare fino "
                    f"al {fino:%d/%m/%Y}", False, azione)
        termine = crud.giorno_sollecito(apertura)
        giorni = (termine - oggi).days
        if giorni < 0:
            riga = (f"Il termine della squadra era il {termine:%d/%m/%Y}: "
                    "pre-iscriviti e avvisa i coach")
        elif giorni == 0:
            riga = (f"Pre-iscrizione entro il {termine:%d/%m/%Y} · oggi è "
                    "l'ultimo giorno")
        elif giorni == 1:
            riga = (f"Pre-iscrizione entro il {termine:%d/%m/%Y} · manca "
                    "1 giorno")
        else:
            riga = (f"Pre-iscrizione entro il {termine:%d/%m/%Y} · mancano "
                    f"{giorni} giorni")
        return riga, giorni <= crud.GIORNI_SOLLECITO_ROSSO, azione

    if da is None or fino is None or fino < da:
        riga = "Date delle pre-iscrizioni non ancora inserite"
    elif oggi < da:
        riga = f"Pre-iscrizioni dal {da:%d/%m/%Y}"
    else:
        riga = f"Pre-iscrizioni chiuse il {fino:%d/%m/%Y}"
    if atleta and mie:
        return f"Sei iscritto a {_gare(mie)} · {riga[0].lower()}{riga[1:]}", \
            False, MIE
    return riga, False, None


def _passata(r: dict, mie: int, oggi: _dt.date,
             fine: _dt.date) -> tuple[str, bool, str | None]:
    """(riga di stato, urgente, azione) di una manifestazione nuotata o in
    corso."""
    nostre = int(r.get("nostre_gare") or 0)
    atleti = int(r.get("nostri_atleti") or 0)
    in_corso = fine >= oggi
    if not nostre:
        riga = ("In corso · nessun nostro iscritto" if in_corso
                else "Risultati non ancora caricati")
        return riga, False, None
    riga = (f"{atleti} nostr{'o' if atleti == 1 else 'i'} "
            f"atlet{'a' if atleti == 1 else 'i'} · {_gare(nostre)}")
    if mie:
        riga += " · ci sei anche tu"
    if in_corso:
        riga = "In corso · " + riga
    return riga, False, RISULTATI


def eventi_calendario(manif: pd.DataFrame, mie: dict[int, int],
                      atleta: bool, sola_lettura: bool,
                      oggi: _dt.date) -> list[dict]:
    """
    Le manifestazioni come le vuole il componente, con le parole pronte.

    manif: righe di `data.load_agenda` (gia' filtrate per FIN se serve).
    mie: comp_id -> righe dell'atleta in quella manifestazione.
    atleta: l'utente ha una scheda atleta (allenatori senza tesseramento e
    amministratore no: vedono tutto, ma non hanno pre-iscrizioni da fare).

    Una manifestazione in corso conta come passata: le iscrizioni sono
    chiuse da giorni e quello che c'e' da vedere sono iscritti e tempi.
    """
    fuori: list[dict] = []
    if manif is None or manif.empty:
        return fuori
    for r in manif.to_dict("records"):
        inizio = _data(r.get("start_date"))
        if inizio is None:
            continue
        fine = _data(r.get("end_date"))
        if fine is None or fine < inizio:
            fine = inizio
        cid = int(r["comp_id"])
        n_mie = int(mie.get(cid, 0)) if atleta else 0
        if inizio > oggi:
            riga, urgente, azione = _futura(r, n_mie, atleta, sola_lettura,
                                            oggi)
        else:
            riga, urgente, azione = _passata(r, n_mie, oggi, fine)
        fuori.append({
            "id": cid,
            "nome": str(r.get("nome") or "Manifestazione").strip(),
            "inizio": inizio.isoformat(),
            "fine": fine.isoformat(),
            "tipo": tipo_manifestazione(r.get("nome"), r.get("is_fin")),
            "mio": bool(n_mie),
            "riga": riga,
            "urgente": bool(urgente),
            "azione": azione,
            "etichetta": ETICHETTE.get(azione) if azione else None,
        })
    fuori.sort(key=lambda e: (e["inizio"], e["nome"]))
    return fuori


def vai(valore, manif: pd.DataFrame) -> None:
    """Porta dove dice il tocco sul riassunto. Ogni tocco una volta sola."""
    if not isinstance(valore, dict) or not valore.get("n"):
        return
    if st.session_state.get(_ULTIMO) == valore["n"]:
        return
    st.session_state[_ULTIMO] = valore["n"]
    try:
        cid = int(valore.get("comp_id"))
    except (TypeError, ValueError):
        return
    azione = valore.get("azione")
    if azione == ISCRIVITI:
        st.session_state["isc_comp"] = cid
        st.switch_page("views/iscrizioni_nuove.py")
    elif azione == MIE:
        st.session_state["mie_da_agenda"] = cid
        st.switch_page("views/iscrizioni_mie.py")
    elif azione == RISULTATI:
        righe = manif[manif["comp_id"] == cid] if not manif.empty else manif
        if not righe.empty:
            inizio = _data(righe.iloc[0]["start_date"])
            if inizio is not None:
                # Il periodo di Manifestazioni e' quello di tutta l'app: lo
                # si porta sulla stagione della gara, se no il menu di la'
                # non la contiene e si aprirebbe un'altra manifestazione.
                st.session_state["season_year"] = (
                    season_mod.current_season_year(inizio))
        st.session_state["mf_da_agenda"] = cid
        st.switch_page("views/risultati.py")


def disegna(manif: pd.DataFrame, mie: dict[int, int], atleta: bool,
            sola_lettura: bool, css: str, font: str,
            oggi: _dt.date | None = None) -> None:
    """Il calendario in pagina, e la navigazione se si e' toccato qualcosa."""
    oggi = oggi or _dt.date.today()
    eventi = eventi_calendario(manif, mie, atleta, sola_lettura, oggi)
    valore = _COMPONENTE(eventi=eventi, oggi=oggi.isoformat(), css=css,
                         font=font, key="agenda_calendario", default=None)
    vai(valore, manif)
