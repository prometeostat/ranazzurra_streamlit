"""
views/aquasport_admin.py — Gestione > Aquasport, caricamento di una giornata.

Si sceglie la giornata, si carica l'Excel dei risultati e prima di scrivere
si vede tutto: quante righe, quali societa' e con quanti punti, chi dei
nostri e' agganciato all'anagrafica e chi no, cosa cambia rispetto a quello
che c'e' gia'. Poi un bottone solo.

Il file e' quello col foglio Dettaglio, una riga per partenza (vedi
aquasport.COLONNE per le intestazioni accettate). I punti si prendono come
sono, l'app non li ricalcola. Ricaricare lo stesso file non cambia niente;
caricarne uno corretto sostituisce le righe di quella giornata, e solo
quelle, in un colpo solo.
"""
from __future__ import annotations

import datetime as _dt

import pandas as pd
import streamlit as st

import aquasport as aq
import auth
import crud
import data
from views._common import page_header

page_header("Aquasport", "Carica i risultati di una giornata")

if not auth.is_admin():
    st.info("Il caricamento dei risultati del circuito e' riservato "
            "all'amministratore.")
    st.stop()

if not data.aquasport_pronta():
    st.warning(
        "La tabella `aquasport_risultati` non c'e' ancora a database. Va "
        "creata una volta sola con lo script "
        "`migrazioni/2026-11-30_aquasport_risultati.sql`; poi questa pagina "
        "si accende da sola (al massimo un minuto).")
    st.stop()

msg = st.session_state.pop("aq_admin_msg", None)
if msg:
    st.success(msg)

tutte = data.load_aquasport_giornate()
if tutte.empty:
    st.warning("Nessuna giornata del circuito a database: la manifestazione "
               "va creata prima in Anagrafica manifestazioni, con "
               "'Aquasport' nel nome e senza la spunta FIN.")
    st.stop()

# Le giornate dalla piu' recente, numerate dentro la loro stagione. Di
# partenza si propone l'ultima gia' disputata.
numerate = pd.concat([aq.numera_giornate(g) for _, g in tutte.groupby("stagione")],
                     ignore_index=True)
numerate = numerate.sort_values("start_date", ascending=False).reset_index(drop=True)
ELENCO = {int(r["comp_id"]): r for r in numerate.to_dict("records")}
oggi = pd.Timestamp(_dt.date.today())
passate = [c for c, r in ELENCO.items() if r["start_date"] <= oggi]
if st.session_state.get("aq_admin_comp") not in ELENCO:
    st.session_state["aq_admin_comp"] = passate[0] if passate else next(iter(ELENCO))


def _etichetta(comp_id: int) -> str:
    """Solo data e nome: niente che cambi col caricamento. Se l'etichetta
    cambiasse (per esempio col numero di righe), Streamlit la prenderebbe
    per un altro widget e la scelta tornerebbe alla prima voce."""
    r = ELENCO[int(comp_id)]
    return f"{r['start_date'].strftime('%d/%m/%Y')} · {r['nome']}"


comp_id = st.selectbox("Giornata", list(ELENCO), key="aq_admin_comp",
                       format_func=_etichetta)
giornata = ELENCO[int(comp_id)]
if int(giornata["righe"]):
    quando = pd.to_datetime(giornata.get("caricata_utc"), errors="coerce")
    st.caption(f"{aq.etichetta_giornata(giornata)} del circuito "
               f"{int(giornata['stagione'])}/{int(giornata['stagione']) + 1}: "
               f"{int(giornata['righe'])} righe già caricate"
               + ("" if pd.isna(quando) else
                  f", l'ultima volta il {quando.strftime('%d/%m/%Y')} (UTC)") + ".")
else:
    st.caption(f"{aq.etichetta_giornata(giornata)} del circuito "
               f"{int(giornata['stagione'])}/{int(giornata['stagione']) + 1}: "
               "nessuna riga caricata.")

file = st.file_uploader("File dei risultati (.xlsx, foglio Dettaglio)",
                        type=["xlsx"], key=f"aq_admin_file_{comp_id}")
st.caption("Una riga per partenza, di tutte le società: gara, fase, sesso, "
           "atleta, anno, categoria, società, tempo (o ASS, SQU), posizione "
           "e punti in assoluta e in categoria. Le staffette sono le righe con "
           "la gara tipo 4x50: contano per la società e non per gli atleti.")
if file is None:
    st.stop()

lettura = aq.leggi_excel(file.getvalue())
for e in lettura.errori[:15]:
    st.error(e)
if len(lettura.errori) > 15:
    st.error(f"... e altri {len(lettura.errori) - 15} errori.")
if lettura.errori:
    st.stop()

club = data.load_club()
anagrafica = crud.anagrafica_aquasport()
avvisi = list(lettura.avvisi) + aq.aggancia(lettura.righe, anagrafica, club)

# La data scritta nel file deve essere quella della giornata scelta: e'
# l'errore piu' facile, caricare il file giusto sulla giornata sbagliata.
giorno = giornata["start_date"].date()
if lettura.date and giorno not in lettura.date:
    avvisi.insert(0, "Nel file c'e' la data "
                  + ", ".join(d.strftime("%d/%m/%Y") for d in lettura.date)
                  + f", la giornata scelta e' del {giorno.strftime('%d/%m/%Y')}.")

# Societa' mai viste nelle altre giornate della stessa stagione: di solito
# e' la stessa scritta in un altro modo, e in classifica sarebbero due.
stessa = numerate[(numerate["stagione"] == giornata["stagione"])
                  & (numerate["comp_id"] != int(comp_id))
                  & (numerate["righe"] > 0)]
if not stessa.empty:
    viste = data.load_aquasport_risultati(tuple(int(c) for c in stessa["comp_id"]))
    note = {aq.norm(s) for s in viste["societa"]}
    nuove = sorted({r["societa"] for r in lettura.righe
                    if aq.norm(r["societa"]) not in note})
    if nuove and note:
        avvisi.append("Società che non c'erano nelle altre giornate della "
                      "stagione: " + ", ".join(nuove) + ". Se una è già in "
                      "classifica con un nome scritto diverso, conviene "
                      "correggere il file.")

for a in avvisi:
    st.warning(a)

# ── Anteprima ─────────────────────────────────────────────────────
anteprima = aq.come_da_database(lettura.righe, int(comp_id), anagrafica)
sola = pd.DataFrame([{"comp_id": int(comp_id), "start_date": giornata["start_date"],
                      "numero": 1}])
cs = aq.classifica_societa(anteprima, sola, club=club)
cg = aq.classifica_giornata(anteprima, int(comp_id), club)
nostre = [r for r in lettura.righe if aq.e_nostra(r["societa"], club)]
agganciate = sum(r["athlete_id"] is not None for r in nostre)
individuali_nostre = sum(not r["is_relay"] for r in nostre)
staffette = sum(r["is_relay"] for r in lettura.righe)

c1, c2, c3 = st.columns(3)
c1.metric("Partenze", len(lettura.righe),
          help=f"{staffette} di staffetta" if staffette else None)
c2.metric("Società", len(cs))
c3.metric("Nostri agganciati", f"{agganciate}/{individuali_nostre}")

st.markdown("**Classifica di società della giornata, dal file**")
st.dataframe(
    pd.DataFrame({
        "Pos.": cs["posizione"],
        "Società": cs["societa"],
        "Punti": cs["totale"].map(aq.fmt_punti),
        "Partenze": cs["partenze"].map(lambda d: sum(d.values())),
    }),
    hide_index=True, use_container_width=True)

if not cg.empty:
    with st.expander(f"I nostri atleti della giornata ({len(cg)})"):
        st.dataframe(
            pd.DataFrame({
                "Pos.": cg["posizione"],
                "Atleta": cg["atleta"],
                "Ass.": cg["punti_assoluta"].map(aq.fmt_punti),
                "Cat.": cg["punti_categoria"].map(aq.fmt_punti),
                "Tot.": cg["totale"].map(aq.fmt_punti),
                "In anagrafica": cg["athlete_id"].map(
                    lambda v: "sì" if v is not None and not pd.isna(v) else "no"),
            }),
            hide_index=True, use_container_width=True)

# ── Confronto con quello che c'e' ─────────────────────────────────
gia = crud.righe_aquasport(int(comp_id))
uguale = bool(gia) and aq.impronta(gia) == aq.impronta(lettura.righe)
if uguale:
    st.info(f"La giornata ha già esattamente queste {len(gia)} righe: "
            "non c'è niente da caricare.")
    st.stop()
if gia:
    st.warning(f"La giornata ha già {len(gia)} righe caricate: verranno "
               f"sostituite tutte dalle {len(lettura.righe)} del file.")

if auth.sola_lettura():
    st.caption("Stai guardando l'app con gli occhi di un altro: in sola "
               "lettura non si carica niente.")
    st.stop()

if st.button(f"Carica {len(lettura.righe)} righe", type="primary",
             key="aq_admin_carica", use_container_width=True):
    try:
        esito = crud.carica_aquasport(int(comp_id), lettura.righe)
    except Exception as err:                 # la scrittura e' tutta o niente
        st.error(f"Caricamento non riuscito, nessuna riga cambiata: {err}")
        st.stop()
    if esito["invariata"]:
        st.session_state["aq_admin_msg"] = "Niente da cambiare: la giornata " \
                                           "aveva già queste righe."
    else:
        st.session_state["aq_admin_msg"] = (
            f"Giornata caricata: {esito['inserite']} righe"
            + (f", al posto di {esito['tolte']}" if esito["tolte"] else "")
            + ". Le classifiche in Cerca > Aquasport sono già aggiornate.")
    st.rerun()
