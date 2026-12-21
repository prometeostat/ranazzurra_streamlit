"""
views/_iscrizioni_form.py — il modulo delle iscrizioni, una volta sola.

Due pagine lo chiamano con un modo diverso: `iscrizioni_nuove.py` con
"nuova", per chi si iscrive, e `iscrizioni_modifica.py` con "modifica", per
chi torna a cambiare quello che aveva scelto. Cambiano l'elenco delle
manifestazioni proposte e le parole a video; le gare, i tempi, il limite
delle individuali e il salvataggio sono gli stessi, perche' sono la stessa
cosa e scriverli due volte voleva dire vederli divergere.

Tre regole valgono sempre, e stanno in `crud.salva_iscrizioni` perche'
l'interfaccia da sola non basta: si scrive solo dentro la finestra della
manifestazione (dai 30 giorni prima dell'apertura ufficiale al giorno PRIMA
della chiusura), non si superano le gare individuali concesse, e ognuno
tocca solo le proprie righe. L'id dell'atleta arriva da
`auth.current_user()`, cioe' dalla sessione creata al login, mai da un
widget o dall'indirizzo.

Niente griglia editabile qui dentro: servono caselle che si spengono da
sole quando il limite e' pieno, e una cella di st.data_editor non si puo'
disabilitare una per una.

Le staffette sono gare a parte: elenco loro, nessun tempo d'iscrizione (la
squadra la fa l'allenatore) e fuori dal conteggio del limite.

Si salva con un bottone solo, Salva, che scrive subito. Fino alla 1.2.1 in
mezzo c'era un passaggio "Rivedi e conferma" con il riepilogo e un secondo
bottone: molti atleti si fermavano al primo convinti di aver gia' salvato, e
la pre-iscrizione non partiva. L'esito adesso lo dice una finestra al
centro dello schermo, che si vede anche da chi ha premuto Salva in fondo
alla pagina, con le gare rilette dal database dopo il salvataggio.
"""
from __future__ import annotations

import html

import pandas as pd
import streamlit as st

import auth
import crud
from theme import fmt_time, pool_label, section
from views._common import blocchi_programma, page_header

# Titolo e sottotitolo delle due porte.
MODI = {
    "nuova": ("Iscriviti", "Scegli le gare e il tempo"),
    "modifica": ("Modifica", "Cambia gare e tempi"),
}


def _giorno(v) -> str:
    q = pd.to_datetime(v, errors="coerce")
    return "—" if pd.isna(q) else q.strftime("%d/%m/%Y")


def _elenco_aperte() -> dict[int, dict]:
    """Le manifestazioni su cui si puo' scrivere oggi."""
    meet = crud.manifestazioni_iscrivibili()
    if meet.empty:
        return {}
    return {int(r["comp_id"]): {
        "nome": r.get("nome"),
        "start_date": r.get("start_date"),
        "apertura": r.get("apertura"),
        "chiusura": r.get("chiusura"),
        "ultimo_giorno": r.get("ultimo_giorno"),
        "organizzatore": r.get("organizzatore"),
        "aperta": True,
    } for r in meet.to_dict("records")}


def _elenco_mie(athlete_id: int) -> dict[int, dict]:
    """
    Le manifestazioni ancora da nuotare in cui l'atleta ha gia' delle gare.

    Ci restano anche quelle col termine scaduto: sono proprio quelle per cui
    serve dirlo chiaramente invece di farle sparire dal menu.
    """
    teste = crud.mie_manifestazioni(int(athlete_id))
    if teste.empty:
        return {}
    teste = teste[teste["futura"].fillna(False).astype(bool)]
    return {int(r["comp_id"]): {
        "nome": r.get("manifestazione"),
        "start_date": r.get("start_date"),
        # Qui `apertura` non c'e': la mette la rilettura della finestra in
        # disegna(), che la porta sempre.
        "apertura": r.get("apertura"),
        "chiusura": r.get("chiusura"),
        "ultimo_giorno": r.get("ultimo_giorno"),
        "organizzatore": None,
        "aperta": bool(r.get("aperta")),
        "gare": int(r.get("gare") or 0),
    } for r in teste.to_dict("records")}


FUORI_ELENCO = (
    "La manifestazione da cui arrivi non è aperta alle iscrizioni: o è "
    "stata tolta dal calendario, oppure il termine è passato. Qui sotto ci "
    "sono quelle su cui puoi ancora scrivere.")


def _manifestazione_di_arrivo(pre, disponibili) -> tuple[int | None,
                                                         str | None]:
    """
    Quale manifestazione aprire quando si arriva da un bottone, e cosa
    dire quando non si puo'.

    `pre` e' l'id che l'Agenda o la fascia delle scadenze hanno lasciato in
    sessione; `disponibili` sono quelle su cui si puo' scrivere adesso.

    Prima, se `pre` non era fra le disponibili, si apriva in silenzio la
    prima della lista: chi aveva cliccato Iscriviti su una gara si
    ritrovava davanti il modulo di un'altra senza accorgersene, e poteva
    iscriversi alla manifestazione sbagliata. Non e' un caso di scuola,
    l'elenco dell'Agenda e' cachato: puo' proporre una manifestazione che
    intanto e' stata tolta dal calendario o a cui e' scaduto il termine.

    Torna (id da selezionare o None, avviso da mostrare o None).
    """
    try:
        pre = None if pre is None else int(pre)
    except (TypeError, ValueError):
        return None, None          # non e' un id: si fa finta di niente
    if pre is None:
        return None, None
    if pre in disponibili:
        return pre, None
    return None, FUORI_ELENCO


def _scheda_manifestazione(riga: dict, massimo: int | None) -> None:
    """La testata con data, nome e due righe di contesto."""
    meta = []
    if riga.get("organizzatore"):
        meta.append(str(riga["organizzatore"]))
    if riga.get("gare"):
        meta.append(f"{riga['gare']} gare tue")
    meta.append("nessun limite di gare individuali" if massimo is None
                else f"massimo {massimo} gare individuali")
    st.markdown(
        f'''<div class="ag-card">
          <div class="ag-data">{_giorno(riga.get("start_date"))}</div>
          <div class="ag-nome">{str(riga.get("nome") or "Manifestazione")}</div>
          <div class="ag-meta">{" · ".join(meta)}</div>
        </div>''', unsafe_allow_html=True)


def _scadenza(riga: dict, aperta: bool) -> None:
    """
    La data che conta, bene in vista: quella della **pre-iscrizione**.

    E' il giorno prima dell'apertura ufficiale, quando gli allenatori devono
    avere le adesioni in mano per portarle sul portale federale. E' la
    stessa data, calcolata dalla stessa funzione, che l'Agenda scrive nella
    sua fascia in cima: per il Trofeo di Belluno del 21/11 e' il 30/10. Un
    atleta che qui leggesse solo il limite tecnico (il giorno prima della
    *chiusura*, che cade settimane dopo) si presenterebbe tardi convinto di
    essere in orario, ed e' esattamente l'equivoco da evitare.

    Il limite tecnico resta scritto sotto, perche' dopo il 30/10 si puo'
    ancora cambiare qualcosa: ma e' una coda, non la scadenza.
    """
    sollecito = crud.giorno_sollecito(riga.get("apertura"))
    ultimo = crud.ultimo_giorno_utile(riga.get("chiusura"))
    if ultimo is None:
        ultimo = pd.to_datetime(riga.get("ultimo_giorno"), errors="coerce")
        ultimo = None if pd.isna(ultimo) else ultimo.date()
    if sollecito is None and ultimo is None:
        return

    oggi = pd.Timestamp.today().date()
    # Senza la data di apertura non si puo' parlare di pre-iscrizione: si
    # ripiega sul limite tecnico, com'era prima.
    quando, etichetta = ((sollecito, "Pre-iscrizione entro il")
                         if sollecito is not None
                         else (ultimo, "Iscrizioni entro il"))
    mancano = (quando - oggi).days
    coda = ("oggi e' l'ultimo giorno" if mancano == 0 else
            "scaduta" if mancano < 0 else
            "manca 1 giorno" if mancano == 1 else f"mancano {mancano} giorni")
    stile = ("urgente" if mancano <= crud.GIORNI_SOLLECITO_ROSSO else "")
    st.html(
        f'<div class="isc-scadenza {stile}">'
        f'<span class="isc-scadenza-lbl">{etichetta}</span>'
        f'<span class="isc-scadenza-data">{quando.strftime("%d/%m/%Y")}</span>'
        f'<span class="isc-scadenza-coda">{coda}</span></div>')

    if sollecito is None or ultimo is None or not aperta:
        return
    ultimo_txt = ultimo.strftime("%d/%m/%Y")
    if mancano < 0:
        st.caption(f"Il termine per la squadra e' passato: da qui si scrive "
                   f"ancora fino al {ultimo_txt}, ma l'iscrizione vera "
                   "potrebbe essere gia' partita. Avvisa i coach.")
    else:
        st.caption(f"Entro questa data gli allenatori devono avere le tue "
                   f"gare. Dopo puoi ancora cambiare qui fino al "
                   f"{ultimo_txt}, avvisando i coach.")


def _elenco_iscritte(gare: pd.DataFrame) -> None:
    """Le gare a cui l'atleta e' iscritto, da guardare e basta."""
    mie = gare[gare["entry_id"].notna()]
    if mie.empty:
        st.info("Non risulti iscritto a nessuna gara di questa "
                "manifestazione.")
        return
    for titolo, fetta in blocchi_programma(mie):
        if titolo:
            st.markdown(f'<div class="stroke-head">{titolo}</div>',
                        unsafe_allow_html=True)
        righe = ""
        for g in fetta.to_dict("records"):
            if bool(g["is_relay"]):
                tempo = "disponibilità"
            elif pd.notna(g.get("entry_sec")):
                tempo = fmt_time(g["entry_sec"])
            else:
                tempo = "senza tempo"
            righe += (f'<div class="mf-row"><div class="mf-chi">'
                      f'<div class="mf-nome">'
                      f'{str(g.get("name") or g.get("etichetta"))}</div>'
                      f'<span class="badge-cat">'
                      f'{pool_label(g["pool_length"], breve=True)}</span></div>'
                      f'<div class="mf-dx"><div class="mf-tempo">{tempo}</div>'
                      f'</div></div>')
        st.html(f'<div class="glass-card" style="padding:12px 10px">{righe}</div>')


# Le parole della finestra di esito, in un posto solo.
ESITO_OK = "Pre-iscrizione avvenuta con successo!"
ESITO_ANNULLATA = "Pre-iscrizione annullata"
NIENTE_DA_SALVARE = ("Non hai spuntato nessuna gara: non c'è niente da "
                     "salvare.")


def esito_salvataggio(conteggi: dict, scelte: list[dict]) -> dict | None:
    """
    Cosa dire dopo un salvataggio andato a buon fine.

    Torna None quando non c'era niente da salvare (nessuna gara spuntata e
    nessuna iscrizione tolta): li' non si apre nessuna finestra, basta un
    avviso sotto il bottone. Altrimenti torna il dizionario che la finestra
    di esito legge: `annullata` se l'atleta ha tolto tutte le gare,
    `invariata` se le gare erano gia' quelle e non si e' scritto niente.
    Decide sui conteggi di `crud.salva_iscrizioni`, che vengono dallo stato
    riletto a database, e non sulla fotografia della pagina.
    """
    spuntate = any(bool(s.get("iscritto")) for s in scelte)
    tolte = int((conteggi or {}).get("tolte") or 0)
    if not spuntate and not tolte:
        return None
    return {
        "annullata": not spuntate,
        "invariata": not any(int(v or 0) for v in (conteggi or {}).values()),
    }


@st.dialog("Pre-iscrizione")
def _finestra_esito(esito: dict, athlete_id: int) -> None:
    """
    La finestra che si apre dopo Salva.

    Il messaggio grande, la manifestazione e, se la pre-iscrizione c'e', le
    gare registrate rilette dal database: chi la legge vede quello che e'
    stato scritto davvero, non quello che credeva di aver spuntato.
    """
    annullata = bool(esito.get("annullata"))
    nome = html.escape(str(esito.get("nome") or ""))
    if annullata:
        st.html(
            '<div class="isc-esito annullata">'
            '<div class="isc-esito-icona">✓</div>'
            f'<div class="isc-esito-titolo">{ESITO_ANNULLATA}</div>'
            f'<div class="isc-esito-gara">{nome}</div></div>')
        st.caption("Hai tolto tutte le gare: per questa manifestazione non "
                   "risulti più pre-iscritto.")
    else:
        st.html(
            '<div class="isc-esito">'
            '<div class="isc-esito-icona">✓</div>'
            f'<div class="isc-esito-titolo">{ESITO_OK}</div>'
            f'<div class="isc-esito-gara">{nome}</div></div>')
        if esito.get("invariata"):
            st.caption("Le gare erano già queste: non c'era niente da "
                       "cambiare.")
        gare = crud.gare_iscrizione(int(esito["comp_id"]), int(athlete_id))
        _elenco_iscritte(gare)
        st.caption("La ritrovi quando vuoi in Vedi le mie iscrizioni.")
    if st.button("Chiudi", type="primary", use_container_width=True,
                 key="esito_chiudi"):
        st.rerun()


def disegna(modo: str = "nuova") -> None:
    """Disegna la pagina delle iscrizioni nel modo richiesto."""
    titolo, sottotitolo = MODI.get(modo, MODI["nuova"])
    page_header(titolo, sottotitolo)

    utente = auth.current_user() or {}
    mio_id = utente.get("athlete_id")
    if mio_id is None:
        st.info("Le iscrizioni sono per i tesserati: il tuo account non e' "
                "collegato a una scheda atleta.")
        st.stop()
    mio_id = int(mio_id)

    # Il giro dopo un Salva andato a buon fine apre la finestra di esito. Si
    # toglie subito dalla sessione: chiusa la finestra, non deve riaprirsi
    # al prossimo clic.
    esito = st.session_state.pop("isc_esito", None)
    if esito:
        _finestra_esito(esito, mio_id)

    # ══════════════════════════════════════════════════════════════
    # Manifestazione
    # ══════════════════════════════════════════════════════════════
    ELENCO = _elenco_mie(mio_id) if modo == "modifica" else _elenco_aperte()

    # Da dove si arriva: l'Agenda e la fascia delle scadenze mettono qui la
    # manifestazione su cui si e' cliccato. Si legge subito, anche quando
    # non c'e' niente di aperto, se no resta in sessione e salta fuori al
    # prossimo giro su una pagina che non c'entra.
    pre = st.session_state.pop("isc_comp", None)

    if not ELENCO:
        if modo == "modifica":
            st.info("Non hai iscrizioni da cambiare su manifestazioni ancora "
                    "da nuotare. Quelle vecchie le trovi in Vedi le mie "
                    "iscrizioni.")
            if st.button("Vai a Iscriviti", type="primary",
                         use_container_width=True, key="isc_vai_nuova"):
                st.switch_page("views/iscrizioni_nuove.py")
        else:
            st.info("Nessuna manifestazione aperta alle iscrizioni in questo "
                    "momento. Le raccogliamo dai 30 giorni prima "
                    "dell'apertura ufficiale fino al giorno prima della "
                    "chiusura: le date le trovi in Agenda.")
        st.stop()

    opzioni = list(ELENCO)

    scelta, avviso = _manifestazione_di_arrivo(pre, ELENCO)
    if scelta is not None:
        st.session_state["isc_sel"] = scelta
    if avviso:
        st.warning(avviso, icon="⚠️")
    if st.session_state.get("isc_sel") not in opzioni:
        st.session_state["isc_sel"] = opzioni[0]

    def _etichetta_meet(comp_id: int) -> str:
        r = ELENCO[int(comp_id)]
        coda = "" if r.get("aperta", True) else "  ·  termine scaduto"
        return (f"{_giorno(r['start_date'])} · "
                f"{r.get('nome') or 'Manifestazione'}{coda}")

    comp_id = st.selectbox("Manifestazione", opzioni, key="isc_sel",
                           format_func=_etichetta_meet)
    riga = dict(ELENCO[int(comp_id)])

    # La finestra si rilegge a database: l'elenco qui sopra arriva da una
    # lettura cachata 60 secondi, e fra quella e adesso il termine puo'
    # essere scaduto.
    finestra = crud.finestra_iscrizioni(int(comp_id))
    massimo = finestra.get("max_gare")
    # `apertura` serve alla fascia della pre-iscrizione: nell'elenco di
    # Modifica non c'e', e la rilettura la porta sempre.
    for c in ("apertura", "chiusura", "ultimo_giorno"):
        if finestra.get(c) is not None:
            riga[c] = finestra[c]

    _scheda_manifestazione(riga, massimo)
    _scadenza(riga, bool(finestra.get("aperta")))

    gare = crud.gare_iscrizione(int(comp_id), mio_id)

    if not finestra.get("aperta"):
        # Termine scaduto: in Modifica le iscrizioni si vedono comunque, in
        # sola lettura, perche' e' la domanda per cui si e' aperta la pagina.
        st.warning(crud.motivo_chiusura(finestra))
        if modo == "modifica" and not gare.empty:
            section("Le tue gare")
            _elenco_iscritte(gare)
        st.stop()

    # Emulazione: si guarda e basta. Una riga scritta da qui sarebbe
    # indistinguibile da una scritta dall'atleta, quindi l'elenco delle gare
    # si ferma prima delle caselle.
    if auth.sola_lettura():
        st.info("Stai guardando come un altro atleta: da qui non si scrive. "
                "Per vedere le sue gare e i suoi tempi usa Vedi le mie "
                "iscrizioni.")
        st.stop()

    if gare.empty:
        st.info("Il programma gare non e' ancora stato caricato per questa "
                "manifestazione.")
        st.stop()

    individuali = gare[~gare["is_relay"].astype(bool)].copy()
    staffette = gare[gare["is_relay"].astype(bool)].copy()

    # ══════════════════════════════════════════════════════════════
    # Scelta delle gare
    # ══════════════════════════════════════════════════════════════
    # Le spunte e i tempi vivono in session_state con una chiave per gara,
    # cosi' sopravvivono ai rerun che servono a spegnere le caselle quando il
    # limite e' pieno. La chiave porta dentro il comp_id: cambiando
    # manifestazione si riparte da capo.

    def _k_sel(race_id: int) -> str:
        return f"isc_s_{int(comp_id)}_{int(race_id)}"

    def _k_tempo(race_id: int) -> str:
        return f"isc_t_{int(comp_id)}_{int(race_id)}"

    for _, g in gare.iterrows():
        rid = int(g["race_id"])
        st.session_state.setdefault(_k_sel(rid), pd.notna(g["entry_id"]))
        if not bool(g["is_relay"]):
            # Il campo parte con il tempo gia' dichiarato; se non c'e'
            # ancora, con il personale, che resta modificabile.
            if pd.notna(g["entry_sec"]):
                iniziale = crud.tempo_in_testo(g["entry_sec"])
            elif pd.notna(g["pb_sec"]):
                iniziale = crud.tempo_in_testo(g["pb_sec"])
            else:
                iniziale = ""
            st.session_state.setdefault(_k_tempo(rid), iniziale)

    scelte_ind = [int(r) for r in individuali["race_id"]
                  if st.session_state.get(_k_sel(int(r)))]
    pieno = massimo is not None and len(scelte_ind) >= massimo

    def _riga_gara(g: dict, con_tempo: bool) -> None:
        """Una gara per riga: casella con il nome a sinistra, tempo a destra.

        Nome e vasca stanno nell'etichetta della casella e non in una colonna
        a parte: su un telefono tre colonne diventano tre righe, e una gara
        sola si mangiava mezzo schermo.
        """
        rid = int(g["race_id"])
        spuntata = bool(st.session_state.get(_k_sel(rid)))
        # Quando il limite e' pieno le gare non ancora scelte si spengono:
        # per cambiarne una bisogna prima togliere quella che non serve piu'.
        blocca = con_tempo and pieno and not spuntata
        nome = str(g.get("name") or g.get("etichetta"))
        sotto = pool_label(g["pool_length"], breve=True)
        if con_tempo and pd.notna(g.get("pb_sec")):
            sotto += f" · PB {fmt_time(g['pb_sec'])}"
        etichetta = f"**{nome}** &nbsp; :grey[{sotto}]"

        if con_tempo:
            c_gara, c_tempo = st.columns([5, 3], vertical_alignment="center")
            c_gara.checkbox(etichetta, key=_k_sel(rid), disabled=blocca,
                            help=("Hai gia' il massimo di gare individuali: "
                                  "togline una per scegliere questa."
                                  if blocca else None))
            c_tempo.text_input("tempo", key=_k_tempo(rid),
                               label_visibility="collapsed",
                               placeholder="mm:ss.dd", disabled=not spuntata)
        else:
            st.checkbox(etichetta, key=_k_sel(rid))

    section("Gare individuali")
    if individuali.empty:
        st.caption("Nessuna gara individuale in programma.")
    else:
        st.caption("Spunta le gare: nel campo a destra trovi gia' il tuo "
                   "personale sulla stessa distanza e nella stessa vasca, "
                   "cambialo se vuoi. Lasciandolo vuoto vale il personale.")
        # Le gare arrivano gia' nell'ordine di programma: qui si mettono solo
        # le intestazioni di giornata e fascia dove il programma cambia. Se
        # la manifestazione non ce l'ha, torna un blocco solo senza titolo e
        # l'elenco resta quello di sempre.
        for titolo_blocco, fetta in blocchi_programma(individuali):
            if titolo_blocco:
                st.markdown(f'<div class="stroke-head">{titolo_blocco}</div>',
                            unsafe_allow_html=True)
            for _, g in fetta.iterrows():
                _riga_gara(g.to_dict(), con_tempo=True)

    if massimo is not None:
        quante = len([r for r in individuali["race_id"]
                      if st.session_state.get(_k_sel(int(r)))])
        if quante >= massimo:
            st.info(f"Hai raggiunto il massimo di {massimo} gare individuali: "
                    "per sceglierne un'altra togli prima una di queste.")
        else:
            st.caption(f"Scelte {quante} gare individuali su {massimo}.")

    if not staffette.empty:
        section("Staffette")
        st.caption("Qui dai solo la disponibilita': squadre e frazioni le "
                   "decide l'allenatore, e le staffette non contano nel "
                   "limite.")
        # Stesse intestazioni delle individuali: anche una staffetta ha la
        # sua giornata e la sua fascia, e vederle sparse non aiuterebbe
        # nessuno. I blocchi si calcolano sulle sole staffette, quindi la
        # numerazione delle fasce e' quella loro.
        for titolo_blocco, fetta in blocchi_programma(staffette):
            if titolo_blocco:
                st.markdown(f'<div class="stroke-head">{titolo_blocco}</div>',
                            unsafe_allow_html=True)
            for _, g in fetta.iterrows():
                _riga_gara(g.to_dict(), con_tempo=False)

    def _scelte() -> list[dict]:
        fuori = []
        for _, g in gare.iterrows():
            rid = int(g["race_id"])
            fuori.append({
                "race_id": rid,
                "iscritto": bool(st.session_state.get(_k_sel(rid))),
                "tempo": (None if bool(g["is_relay"])
                          else st.session_state.get(_k_tempo(rid))),
                "entry_id": (None if pd.isna(g["entry_id"])
                             else int(g["entry_id"])),
            })
        return fuori

    # ══════════════════════════════════════════════════════════════
    # Salvataggio
    # ══════════════════════════════════════════════════════════════
    # Un bottone solo, che scrive subito. Le parole di prima ("Rivedi e
    # conferma", poi "Conferma iscrizione") facevano credere a molti di aver
    # gia' salvato al primo clic. L'esito buono lo dice la finestra al giro
    # dopo. Errori e avvisi vanno nel contenitore SOPRA il bottone: chi ha
    # premuto Salva in fondo alla pagina ha il bottone in basso sullo
    # schermo, e quello che compare sotto finisce fuori vista. Sopra,
    # spinge giu' il bottone e prende il suo posto, sotto gli occhi.
    avvisi = st.container()
    if st.button("Salva", type="primary", use_container_width=True,
                 key="salva_preiscrizione"):
        scelte = _scelte()
        conteggi, errori = crud.salva_iscrizioni(mio_id, int(comp_id), scelte)
        if errori:
            for e in errori:
                avvisi.error(e)
            avvisi.caption("Non e' stato salvato niente: correggi e riprova.")
            return
        esito = esito_salvataggio(conteggi, scelte)
        if esito is None:
            avvisi.warning(NIENTE_DA_SALVARE)
            return
        esito.update(comp_id=int(comp_id), nome=riga.get("nome"))
        st.session_state["isc_esito"] = esito
        # Le chiavi dei widget si buttano: al prossimo giro spunte e tempi
        # ripartono dal database, che adesso e' aggiornato.
        for _, g in gare.iterrows():
            st.session_state.pop(_k_sel(int(g["race_id"])), None)
            st.session_state.pop(_k_tempo(int(g["race_id"])), None)
        st.rerun()
