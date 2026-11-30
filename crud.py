"""
crud.py — scritture sull'anagrafica atleti.

Tutto passa da db.execute(), con lo stesso stile parametrizzato delle
letture. Regole che valgono qui:

  - nessuna cancellazione fisica: "elimina" significa is_deleted = TRUE,
    cosi' restano gare, risultati e storico;
  - ogni scrittura riempie i campi di audit gia' previsti dallo schema
    (creation_user_id, last_modification_*, deletion_*);
  - dopo ogni scrittura i cache dei dati vengono svuotati, altrimenti le
    pagine continuerebbero a mostrare la fotografia vecchia per un'ora.
"""
from __future__ import annotations

import datetime as _dt
import json
import re

import pandas as pd
import streamlit as st

import aquasport
from db import execute, query_df
from queries import (ACCESS_LOG_DELETE_SQL, ATHLETE_DEACTIVATE_SQL, ATHLETE_FIN_TAKEN_SQL,
                     AQUASPORT_ANAGRAFICA_SQL, AQUASPORT_RISULTATI_SQL,
                     AQUASPORT_SOSTITUISCI_SQL, AQUASPORT_TABELLA_SQL,
                     ATHLETE_INSERT_SQL, ATHLETE_REACTIVATE_SQL,
                     ATHLETE_UPDATE_SQL, ATHLETES_ADMIN_SQL, COMPANIES_SQL,
                     COMPETITION_DEACTIVATE_SQL, COMPETITION_INSERT_SQL,
                     COMPETITION_REACTIVATE_SQL, COMPETITION_UPDATE_SQL,
                     COMPETITIONS_ADMIN_SQL, COLONNA_FEDERNUOTO_SQL,
                     COMP_ENTRIES_ADMIN_SQL,
                     COMP_ENTRIES_STATE_SQL, senza_federnuoto,
                     COMP_RACES_SQL, ENTRY_DEACTIVATE_SQL, ENTRY_INSERT_SQL,
                     ENTRY_MOVE_SQL,
                     ENTRY_OWNER_SQL, ENTRY_REACTIVATE_SQL, ENTRY_STATE_SQL,
                     ENTRY_UPDATE_SQL,
                     RACE_DEACTIVATE_SQL, RACE_ENTRIES_SQL, RACE_EVENTS_SQL,
                     RACE_INSERT_SQL, RACE_PROGRAM_UPDATE_SQL,
                     RACE_UPDATE_SQL, SIGNUP_COUNT_SQL,
                     GESTIONE_CONTEGGI_SQL, MY_SIGNUPS_SQL,
                     SIGNUP_INSERT_SQL, SIGNUP_MEETS_SQL,
                     SIGNUP_RACES_SQL, STAFF_ENTRY_INSERT_SQL,
                     SIGNUP_UPDATE_SQL, SIGNUP_WINDOW_SQL, TIMINGS_SQL,
                     FAVORITES_SQL, FAVORITE_DELETE_SQL,
                     FAVORITE_INSERT_SQL)

MAX_NOME = 50        # varchar(50) su first_name, last_name ed email
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")


def _user_id() -> int:
    """
    Utente tecnico usato per i campi di audit. A DB esistono 1 = system e
    2 = devsupport; si puo' cambiare con db_user_id nei secrets [app].
    """
    try:
        return int(st.secrets["app"].get("db_user_id", 1))
    except Exception:
        return 1


def _svuota_cache() -> None:
    st.cache_data.clear()


# ══════════════════════════════════════════════════════════════════
# Letture di servizio
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=60, show_spinner=False)
def elenco_atleti() -> pd.DataFrame:
    """Anagrafica completa, attivi e non. TTL corto: qui si scrive spesso."""
    df = query_df(ATHLETES_ADMIN_SQL)
    for c in ("athlete_id", "fin_code", "n_gare"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


@st.cache_data(ttl=600, show_spinner=False)
def elenco_societa() -> pd.DataFrame:
    return query_df(COMPANIES_SQL)


def fin_occupato(fin_code: int | None, escludi_id: int = -1) -> str | None:
    """Nome dell'atleta che usa gia' quel codice FIN, se c'e'."""
    if fin_code is None:
        return None
    df = query_df(ATHLETE_FIN_TAKEN_SQL, (int(fin_code), int(escludi_id)))
    return None if df.empty else str(df.iloc[0]["full_name"])


# ══════════════════════════════════════════════════════════════════
# Validazione
# ══════════════════════════════════════════════════════════════════

def valida(dati: dict, athlete_id: int = -1) -> list[str]:
    """Restituisce la lista degli errori bloccanti. Vuota = si puo' salvare."""
    errori: list[str] = []

    nome = (dati.get("first_name") or "").strip()
    cognome = (dati.get("last_name") or "").strip()
    if not nome:
        errori.append("Il nome e' obbligatorio.")
    if not cognome:
        errori.append("Il cognome e' obbligatorio.")
    if len(nome) > MAX_NOME or len(cognome) > MAX_NOME:
        errori.append(f"Nome e cognome non possono superare i {MAX_NOME} caratteri.")

    email = (dati.get("email") or "").strip()
    if email:
        if len(email) > MAX_NOME:
            errori.append(f"L'e-mail non puo' superare i {MAX_NOME} caratteri.")
        elif not EMAIL_RE.match(email):
            errori.append("L'e-mail non sembra valida.")

    nascita = dati.get("birth_date")
    if nascita and nascita > _dt.date.today():
        errori.append("La data di nascita e' nel futuro.")

    atleta = bool(dati.get("is_athlete", True))
    staff = bool(dati.get("is_staff", False))
    if not atleta and not staff:
        errori.append("Serve almeno un ruolo: atleta, allenatore o tutti e due.")
    if staff and not atleta and not email:
        errori.append("Chi allena e basta entra solo con l'e-mail: e' obbligatoria.")

    fin = dati.get("fin_code")
    if fin is not None:
        altro = fin_occupato(fin, athlete_id)
        if altro:
            errori.append(f"Il codice FIN {fin} e' gia' assegnato a {altro}.")

    return errori


# ══════════════════════════════════════════════════════════════════
# Scritture
# ══════════════════════════════════════════════════════════════════

def _pulisci(dati: dict) -> tuple:
    return (
        int(dati["fin_code"]) if dati.get("fin_code") is not None else None,
        (dati.get("first_name") or "").strip(),
        (dati.get("last_name") or "").strip(),
        bool(dati.get("sex", True)),
        dati.get("birth_date"),
        ((dati.get("email") or "").strip() or None),
    )


def crea_atleta(dati: dict) -> int:
    """Inserisce una persona in anagrafica e restituisce il nuovo id.

    Lo stato arriva dal form: "Attivo" spuntato vuol dire is_deleted = FALSE,
    che e' anche il valore predefinito. La scadenza del certificato e'
    facoltativa e puo' restare nulla.
    """
    fin, nome, cognome, sesso, nascita, email = _pulisci(dati)
    riga = execute(
        ATHLETE_INSERT_SQL,
        (fin, nome, cognome, sesso, nascita, email,
         dati.get("company_id"), _user_id(),
         bool(dati.get("is_athlete", True)), bool(dati.get("is_staff", False)),
         not bool(dati.get("attivo", True)), dati.get("certificato")),
        returning=True,
    )
    _svuota_cache()
    return int(riga["id"]) if riga else -1


def aggiorna_atleta(athlete_id: int, dati: dict) -> int:
    """Aggiorna i dati anagrafici, certificato medico compreso.

    Lo stato Attivo NON passa di qui: ha le sue due funzioni, che riempiono
    anche i campi di cancellazione (deletion_user_id e la data). Il form lo
    gestisce chiamandole quando la spunta cambia.
    """
    fin, nome, cognome, sesso, nascita, email = _pulisci(dati)
    n = execute(ATHLETE_UPDATE_SQL,
                (fin, nome, cognome, sesso, nascita, email,
                 bool(dati.get("is_athlete", True)),
                 bool(dati.get("is_staff", False)),
                 dati.get("certificato"),
                 _user_id(), int(athlete_id)))
    _svuota_cache()
    return n


def imposta_stato_atleta(athlete_id: int, attivo: bool) -> int:
    """Attiva o disattiva, riusando le funzioni di soft delete di sempre."""
    return (riattiva_atleta(int(athlete_id)) if attivo
            else disattiva_atleta(int(athlete_id)))


def salva_anagrafica(righe: list[dict]) -> tuple[int, list[str]]:
    """
    Scrive piu' atleti in un colpo, come li ha lasciati la griglia.

    O passa tutto o non passa niente: prima si validano tutte le righe, e
    solo se non c'e' un errore si comincia a scrivere. Con una griglia da
    270 righe salvarne meta' e fermarsi su un errore lascerebbe
    l'anagrafica in uno stato che nessuno sa piu' ricostruire.

    Ogni voce ha athlete_id piu' i campi modificabili. Le righe che non
    risultano cambiate rispetto a database non vengono nemmeno toccate, cosi'
    un salvataggio a vuoto non riscrive 270 volte lo stesso dato.
    Restituisce quante righe ha cambiato e gli errori trovati.
    """
    attuale = elenco_atleti()
    if attuale.empty:
        return 0, ["Anagrafica non disponibile."]
    per_id = {int(r["athlete_id"]): r for r in attuale.to_dict("records")}

    errori: list[str] = []
    da_scrivere: list[tuple[int, dict, bool | None]] = []
    fin_nel_lotto: dict[int, str] = {}

    for r in righe:
        aid = _intero(r.get("athlete_id"))
        if aid is None or aid not in per_id:
            continue                      # riga che non e' di questa anagrafica
        prima = per_id[aid]
        chi = (f"{_testo_o_vuoto(r.get('last_name'))} "
               f"{_testo_o_vuoto(r.get('first_name'))}").strip() or f"id {aid}"

        dati = {
            "fin_code": _intero(r.get("fin_code")),
            "first_name": _testo_o_vuoto(r.get("first_name")),
            "last_name": _testo_o_vuoto(r.get("last_name")),
            "sex": bool(r.get("sex")),
            "birth_date": _data_pura(r.get("birth_date")),
            "email": _testo_o_vuoto(r.get("email")),
            "is_athlete": bool(r.get("is_athlete")),
            "is_staff": bool(r.get("is_staff")),
            "certificato": _data_pura(r.get("certificato")),
        }

        for e in valida(dati, aid):
            errori.append(f"{chi}: {e}")

        # Il codice FIN e' unico, ma valida() lo cerca a database e non vede
        # le altre righe della griglia: due atleti a cui si da' lo stesso
        # numero nello stesso salvataggio passerebbero il controllo.
        fin = dati["fin_code"]
        if fin is not None:
            if fin in fin_nel_lotto:
                errori.append(f"{chi}: il codice FIN {fin} e' stato dato anche "
                              f"a {fin_nel_lotto[fin]} in questa tabella.")
            fin_nel_lotto[fin] = chi

        attivo = bool(r.get("attivo", True))
        era_attivo = not bool(prima.get("is_deleted"))
        cambia_stato = attivo if attivo != era_attivo else None

        if _anagrafica_cambiata(prima, dati) or cambia_stato is not None:
            da_scrivere.append((aid, dati, cambia_stato))

    if errori:
        return 0, errori

    for aid, dati, cambia_stato in da_scrivere:
        aggiorna_atleta(aid, dati)
        if cambia_stato is not None:
            imposta_stato_atleta(aid, cambia_stato)
    return len(da_scrivere), []


def _testo_o_vuoto(v) -> str:
    """Stringa pulita, mai None: i campi di testo della griglia tornano
    stringa vuota quando si svuota la cella, e pd.NA quando non si tocca."""
    try:
        if v is None or pd.isna(v):
            return ""
    except (TypeError, ValueError):
        pass
    return str(v).strip()


def _anagrafica_cambiata(prima: dict, dopo: dict) -> bool:
    """Confronto campo per campo con quello che c'e' a database."""
    confronti = (
        (_intero(prima.get("fin_code")), dopo["fin_code"]),
        (_testo_o_vuoto(prima.get("first_name")), dopo["first_name"]),
        (_testo_o_vuoto(prima.get("last_name")), dopo["last_name"]),
        (bool(prima.get("sex")), dopo["sex"]),
        (_data_pura(prima.get("birth_date")), dopo["birth_date"]),
        (_testo_o_vuoto(prima.get("email")), dopo["email"]),
        (bool(prima.get("is_athlete")), dopo["is_athlete"]),
        (bool(prima.get("is_staff")), dopo["is_staff"]),
        (_data_pura(prima.get("certificato")), dopo["certificato"]),
    )
    return any(a != b for a, b in confronti)


def disattiva_atleta(athlete_id: int) -> int:
    """Soft delete: nessun DELETE, solo is_deleted = TRUE."""
    n = execute(ATHLETE_DEACTIVATE_SQL, (_user_id(), int(athlete_id)))
    _svuota_cache()
    return n


def riattiva_atleta(athlete_id: int) -> int:
    n = execute(ATHLETE_REACTIVATE_SQL, (_user_id(), int(athlete_id)))
    _svuota_cache()
    return n


# ══════════════════════════════════════════════════════════════════
# Manifestazioni
# ══════════════════════════════════════════════════════════════════
MAX_NOME_GARA = 100      # competitions.type e' varchar(100)
MAX_LINK = 500           # website_link e pdf_link sono varchar(500)
MAX_ID_FEDERNUOTO = 20   # competitions.id_federnuoto e' varchar(20)
# Un codice, non una frase: cifre, lettere e trattini, senza spazi. Finisce
# pari pari in una cella dell'Excel che si carica sul portale federale.
_ID_FEDERNUOTO_RE = re.compile(r"^[A-Za-z0-9._-]+$")

# Fin dove si puo' datare una manifestazione. Non e' un vincolo del database,
# che sulle `date` accetta molto di piu': e' il calendario sensato per questa
# squadra, lo storico piu' vecchio a database e' del 2003.
#
# Serve soprattutto ai campi data dell'anagrafica: **st.date_input senza
# min_value e max_value ammette solo dieci anni intorno al valore che ha in
# mano**, e il calendario rifiutava una gara del 2003 con un "Date set outside
# allowed range" che non spiegava niente. I limiti vanno quindi messi a mano
# su ogni campo data, e qui ci sono una volta sola perche' il form di
# inserimento, quello di modifica e quello di clonazione dicano la stessa
# cosa. Li ricontrolla anche `valida_manifestazione`: l'interfaccia restringe
# quello che si puo' scegliere, non autorizza quello che si scrive.
PRIMA_DATA_GARA = _dt.date(1990, 1, 1)
ULTIMA_DATA_GARA = _dt.date(2999, 12, 31)


@st.cache_data(ttl=60, show_spinner=False)
def elenco_manifestazioni() -> pd.DataFrame:
    """Anagrafica manifestazioni, comprese le disattivate.

    Se `id_federnuoto` a database non c'e' ancora (codice arrivato prima
    della migrazione) la colonna esce vuota invece di far fallire la query:
    da questa lettura dipendono tre pagine, vedi queries.senza_federnuoto().
    """
    sql = (COMPETITIONS_ADMIN_SQL if ha_id_federnuoto()
           else senza_federnuoto(COMPETITIONS_ADMIN_SQL))
    df = query_df(sql)
    for c in ("comp_id", "max_races_per_athlete", "n_gare",
              "organizer_company_id"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


@st.cache_data(ttl=300, show_spinner=False)
def ha_id_federnuoto() -> bool:
    """
    Vero se `competitions.id_federnuoto` esiste a database.

    Lo decide il catalogo, non un tentativo andato male: una domanda sola a
    `information_schema`, cachata cinque minuti. Serve a tre posti: la
    lettura dell'anagrafica, il campo nel form (che senza colonna si spegne
    invece di promettere un salvataggio che fallisce) e il messaggio
    dell'Excel.

    In dubbio risponde True: se la domanda al catalogo non riesce, meglio
    provarci e vedere l'errore vero che spegnere una funzione che magari
    c'e'.
    """
    try:
        return not query_df(COLONNA_FEDERNUOTO_SQL).empty
    except Exception:                                       # noqa: BLE001
        return True


def manca_colonna_federnuoto() -> str | None:
    """Il messaggio da mostrare quando la colonna non c'e', o None."""
    if ha_id_federnuoto():
        return None
    return ("L'ID FederNuoto non e' ancora attivo su questo database: manca "
            "la colonna `id_federnuoto` in `competitions`. Il resto "
            "dell'anagrafica funziona; per accenderlo serve la migrazione "
            "(ALTER TABLE competitions ADD COLUMN id_federnuoto "
            "varchar(20) NULL).")


@st.cache_data(ttl=600, show_spinner=False)
def elenco_cronometraggi() -> list[str]:
    df = query_df(TIMINGS_SQL)
    return [] if df.empty else [str(v) for v in df["timing"].tolist()]


def _link_valido(url: str) -> bool:
    return (not url) or url.lower().startswith(("http://", "https://"))


def valida_manifestazione(dati: dict) -> list[str]:
    errori: list[str] = []
    nome = (dati.get("nome") or "").strip()
    if not nome:
        errori.append("Il nome della manifestazione e' obbligatorio.")
    if len(nome) > MAX_NOME_GARA:
        errori.append(f"Il nome non puo' superare i {MAX_NOME_GARA} caratteri.")

    inizio, fine = dati.get("start_date"), dati.get("end_date")
    if not inizio:
        errori.append("La data di inizio e' obbligatoria.")
    if inizio and fine and fine < inizio:
        errori.append("La data di fine viene prima di quella di inizio.")

    # Il calendario del campo data gia' non lascia scegliere fuori intervallo,
    # ma una data puo' arrivare anche da una griglia o da un clone: si
    # ricontrolla qui, dove la regola vale per tutti.
    for campo, etichetta in (("start_date", "data di inizio"),
                             ("end_date", "data di fine"),
                             ("open_reg", "apertura iscrizioni"),
                             ("close_reg", "chiusura iscrizioni")):
        quando = _data_pura(dati.get(campo))
        if quando is None:
            continue
        if not (PRIMA_DATA_GARA <= quando <= ULTIMA_DATA_GARA):
            errori.append(
                f"La {etichetta} deve stare fra il "
                f"{PRIMA_DATA_GARA.strftime('%d/%m/%Y')} e il "
                f"{ULTIMA_DATA_GARA.strftime('%d/%m/%Y')}.")

    apertura, chiusura = dati.get("open_reg"), dati.get("close_reg")
    if apertura and chiusura and chiusura < apertura:
        errori.append("La chiusura iscrizioni viene prima dell'apertura.")
    if chiusura and inizio and chiusura > inizio:
        errori.append("Le iscrizioni chiudono dopo l'inizio della manifestazione.")

    for campo, etichetta in (("website_link", "link al sito"),
                             ("pdf_link", "link al PDF")):
        url = (dati.get(campo) or "").strip()
        if not _link_valido(url):
            errori.append(f"Il {etichetta} deve cominciare con http:// o https://.")
        if len(url) > MAX_LINK:
            errori.append(f"Il {etichetta} e' troppo lungo.")

    # Codice FIN della manifestazione: si puo' lasciare vuoto, ma se c'e'
    # deve essere un codice, non una frase. Niente spazi in mezzo e niente
    # caratteri strani, perche' finisce pari pari in una cella dell'Excel
    # che si carica sul portale federale.
    codice = (dati.get("id_federnuoto") or "").strip()
    if codice:
        if len(codice) > MAX_ID_FEDERNUOTO:
            errori.append(f"L'ID FederNuoto non puo' superare i "
                          f"{MAX_ID_FEDERNUOTO} caratteri.")
        if not _ID_FEDERNUOTO_RE.match(codice):
            errori.append("L'ID FederNuoto puo' avere solo cifre, lettere e "
                          "trattini, senza spazi: per esempio 150103.")
    return errori


def _intero(v) -> int | None:
    """
    Intero oppure None. Passa da pd.isna per primo: i valori che arrivano da
    un data_editor con colonna Int64 sono pd.NA, e pd.NA dentro un confronto
    come `v in (None, "")` solleverebbe TypeError invece di dire "vuoto".
    """
    try:
        if v is None or pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, str) and not v.strip():
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _data_pura(v) -> _dt.date | None:
    """datetime.date oppure None: psycopg da' date, pandas a volte Timestamp
    o NaT, e un data_editor svuotato da' None."""
    try:
        if v is None or pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, pd.Timestamp):
        return v.date()
    if isinstance(v, _dt.datetime):
        return v.date()
    return v if isinstance(v, _dt.date) else None


def _pulisci_manifestazione(dati: dict) -> tuple:
    def testo(k, limite):
        v = (dati.get(k) or "").strip()
        return v[:limite] or None
    massimo = dati.get("max_races")
    return (
        testo("nome", MAX_NOME_GARA),
        dati.get("start_date"),
        dati.get("end_date"),
        dati.get("open_reg"),
        dati.get("close_reg"),
        testo("timing", 50),
        testo("website_link", MAX_LINK),
        testo("pdf_link", MAX_LINK),
        int(massimo) if massimo else None,
        # Manifestazione del calendario federale: in dubbio vale si', come il
        # default della colonna a database.
        bool(dati.get("is_fin", True)),
        # Codice della manifestazione sul portale federale. Nullable: lo
        # storico non ce l'ha e le gare non federali non ce l'hanno proprio.
        testo("id_federnuoto", MAX_ID_FEDERNUOTO),
        # organizer_company_id accetta NULL e buona parte dello storico ce
        # l'ha davvero vuoto: zero e pd.NA valgono "non indicato".
        _intero(dati.get("organizer_company_id")) or None,
    )


def crea_manifestazione(dati: dict) -> int:
    riga = execute(COMPETITION_INSERT_SQL,
                   _pulisci_manifestazione(dati) + (_user_id(),), returning=True)
    _svuota_cache()
    return int(riga["id"]) if riga else -1


def aggiorna_manifestazione(comp_id: int, dati: dict) -> int:
    n = execute(COMPETITION_UPDATE_SQL,
                _pulisci_manifestazione(dati) + (_user_id(), int(comp_id)))
    _svuota_cache()
    return n


def disattiva_manifestazione(comp_id: int) -> int:
    n = execute(COMPETITION_DEACTIVATE_SQL, (_user_id(), int(comp_id)))
    _svuota_cache()
    return n


def riattiva_manifestazione(comp_id: int) -> int:
    n = execute(COMPETITION_REACTIVATE_SQL, (_user_id(), int(comp_id)))
    _svuota_cache()
    return n


# ══════════════════════════════════════════════════════════════════
# Gare di una manifestazione
# ══════════════════════════════════════════════════════════════════

MAX_NOME_PROVA = 200     # races.name e' varchar(200)
MAX_CATEGORIA = 100      # athlete_races."group" e' varchar(100)
VASCHE = [25, 50]
# Fasce orarie di una giornata di gara, nell'ordine in cui si nuotano. Il
# numero e' quello che sta a database in races.session, con un CHECK che lo
# tiene fra 1 e 3. In una giornata ci possono essere solo il mattino, solo il
# pomeriggio, mattino e pomeriggio oppure pomeriggio e sera: l'app non
# impone quali combinazioni, le riconosce e basta.
SESSIONI = {1: "Mattino", 2: "Pomeriggio", 3: "Sera"}
PUNTI_MAX = 1500         # fin_score e' smallint, ma oltre il migliaio non si va


@st.cache_data(ttl=600, show_spinner=False)
def elenco_specialita() -> pd.DataFrame:
    """Le 32 combinazioni stile + distanza + staffetta gia' a database.

    L'app le propone e basta: non ne crea di nuove, cosi' non nascono
    doppioni e le query che raggruppano per specialita' restano pulite.
    """
    df = query_df(RACE_EVENTS_SQL)
    for c in ("race_event_id", "dist_num"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


@st.cache_data(ttl=60, show_spinner=False)
def gare_manifestazione(comp_id: int) -> pd.DataFrame:
    df = query_df(COMP_RACES_SQL, (int(comp_id),))
    for c in ("race_id", "pool_length", "race_event_id", "iscritti",
              "con_tempo", "dist_num", "session", "race_order"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if "race_date" in df.columns:
        df["race_date"] = pd.to_datetime(df["race_date"], errors="coerce")
    return df


def nome_gara_proposto(etichetta: str, dettaglio: str = "") -> str:
    """"50 Dorso" + "Assoluti Maschi" -> "50 Dorso - Assoluti Maschi".

    E' il formato che hanno le 2.867 gare gia' a database, meglio non
    inventarne un altro adesso.
    """
    dettaglio = (dettaglio or "").strip()
    nome = f"{etichetta} - {dettaglio}" if dettaglio else etichetta
    return nome[:MAX_NOME_PROVA]


def _sessione(v) -> int | None:
    """Numero di fascia oraria valido, oppure None. Accetta anche l'etichetta
    a video ('Mattino'), che e' quello che torna da un data_editor."""
    n = _intero(v)
    if n in SESSIONI:
        return n
    testo = "" if n is not None else str(v or "").strip().lower()
    for numero, nome in SESSIONI.items():
        if testo == nome.lower():
            return numero
    return None


def valida_gara(dati: dict, manifestazione: dict | None = None) -> list[str]:
    errori: list[str] = []
    if not dati.get("race_event_id"):
        errori.append("Scegli la specialita'.")
    nome = (dati.get("nome") or "").strip()
    if not nome:
        errori.append("Il nome della gara e' obbligatorio.")
    if len(nome) > MAX_NOME_PROVA:
        errori.append(f"Il nome non puo' superare i {MAX_NOME_PROVA} caratteri.")
    if dati.get("pool_length") not in VASCHE:
        errori.append("La vasca puo' essere 25 o 50 metri.")

    ordine = _intero(dati.get("race_order"))
    if ordine is not None and ordine < 1:
        errori.append("Il numero di programma parte da 1.")
    if dati.get("session") is not None and _sessione(dati.get("session")) is None:
        errori.append("La fascia oraria puo' essere mattino, pomeriggio o sera.")

    # La giornata deve cadere dentro la manifestazione. Il controllo si fa
    # qui e non con un CHECK: starebbe su due tabelle e vorrebbe un trigger.
    giorno = dati.get("race_date")
    if giorno is not None and manifestazione:
        inizio = manifestazione.get("start_date")
        fine = manifestazione.get("end_date") or inizio
        if inizio and (giorno < inizio or giorno > fine):
            errori.append(
                f"La giornata {giorno.strftime('%d/%m/%Y')} e' fuori dalla "
                f"manifestazione ({inizio.strftime('%d/%m/%Y')}"
                + (f" – {fine.strftime('%d/%m/%Y')}" if fine != inizio else "")
                + ").")
    return errori


def _programma(dati: dict) -> tuple:
    """(giornata, fascia, numero di programma) pronti per il database."""
    return (dati.get("race_date") or None,
            _sessione(dati.get("session")),
            _intero(dati.get("race_order")))


def _inserisci_gara(comp_id: int, dati: dict) -> int:
    """L'INSERT nudo, senza svuotare i cache: la clonazione ne fa molte di
    fila e li svuota una volta sola alla fine."""
    riga = execute(RACE_INSERT_SQL, (
        (dati.get("nome") or "").strip()[:MAX_NOME_PROVA],
        int(dati["pool_length"]),
        int(comp_id),
        int(dati["race_event_id"]),
    ) + _programma(dati) + (_user_id(),), returning=True)
    return int(riga["id"]) if riga else -1


def crea_gara(comp_id: int, dati: dict) -> int:
    nuovo = _inserisci_gara(int(comp_id), dati)
    _svuota_cache()
    return nuovo


def aggiorna_gara(race_id: int, dati: dict) -> int:
    # Niente utente di ultima modifica: races non ha quella colonna.
    n = execute(RACE_UPDATE_SQL, (
        (dati.get("nome") or "").strip()[:MAX_NOME_PROVA],
        int(dati["pool_length"]),
        int(dati["race_event_id"]),
    ) + _programma(dati) + (int(race_id),))
    _svuota_cache()
    return n


def salva_programma(comp_id: int, righe: list[dict]) -> tuple[int, list[str]]:
    """
    Scrive giornata, fascia e numero di programma di piu' gare in un colpo.

    Tocca solo quelle tre colonne: nome, vasca e specialita' restano quelle
    che sono, cosi' la griglia del programma non puo' rovinare il resto della
    gara. Le righe che non appartengono a questa manifestazione vengono
    scartate, non e' un controllo di cortesia: l'id arriva da un data_editor
    e una riga sbagliata riscriverebbe la gara di un'altra manifestazione.
    Restituisce quante ne ha aggiornate e gli errori trovati.
    """
    gare = gare_manifestazione(int(comp_id))
    ammesse = set(gare["race_id"].dropna().astype(int)) if not gare.empty else set()

    manif = elenco_manifestazioni()
    riga_m = manif[manif["comp_id"] == int(comp_id)]
    quale = riga_m.iloc[0].to_dict() if not riga_m.empty else {}
    limiti = {"start_date": _data_pura(quale.get("start_date")),
              "end_date": _data_pura(quale.get("end_date"))}

    errori: list[str] = []
    da_scrivere = []
    for r in righe:
        rid = _intero(r.get("race_id"))
        if rid is None or rid not in ammesse:
            continue
        giorno = _data_pura(r.get("race_date"))
        fascia = _sessione(r.get("session"))
        ordine = _intero(r.get("race_order"))
        if ordine is not None and ordine < 1:
            errori.append(f"Gara {rid}: il numero di programma parte da 1.")
            continue
        if giorno is not None and limiti["start_date"]:
            fine = limiti["end_date"] or limiti["start_date"]
            if giorno < limiti["start_date"] or giorno > fine:
                errori.append(f"Gara {rid}: la giornata "
                              f"{giorno.strftime('%d/%m/%Y')} e' fuori dalla "
                              "manifestazione.")
                continue
        da_scrivere.append((giorno, fascia, ordine, rid))

    if errori:
        return 0, errori

    fatte = 0
    for parametri in da_scrivere:
        fatte += execute(RACE_PROGRAM_UPDATE_SQL, parametri)
    _svuota_cache()
    return fatte, []


def elimina_gara(race_id: int) -> tuple[bool, str]:
    """Soft delete, ma solo se la gara e' vuota.

    Con dei tempi dentro, cancellare la gara li porterebbe via tutti in un
    colpo solo senza che si veda: meglio dire quanti sono e lasciare che si
    tolgano da Inserisci tempi, uno per uno e con gli occhi aperti.
    """
    iscritti = iscritti_gara(int(race_id))
    if not iscritti.empty:
        return False, (f"La gara ha {len(iscritti)} iscritti: togli prima i "
                       "tempi da Inserisci tempi, poi la elimini.")
    execute(RACE_DEACTIVATE_SQL, (_user_id(), int(race_id)))
    _svuota_cache()
    return True, "Gara eliminata."


# ══════════════════════════════════════════════════════════════════
# Clonazione di una manifestazione
# ══════════════════════════════════════════════════════════════════

def clona_manifestazione(dati: dict, gare: list[dict]) -> tuple[int, int]:
    """
    Crea la manifestazione e ci riattacca le gare scelte.

    Si copia solo la struttura: nessun risultato viene duplicato, perche' i
    tempi appartengono all'edizione in cui sono stati nuotati. Restituisce
    l'id nuovo e quante gare sono state create; le righe senza specialita' o
    senza vasca valida vengono saltate, non fanno fallire tutto.
    """
    nuovo_id = crea_manifestazione(dati)
    if nuovo_id < 0:
        return -1, 0
    fatte = 0
    for g in gare:
        evento = _intero(g.get("race_event_id"))
        vasca = _intero(g.get("pool_length"))
        if not evento or vasca not in VASCHE:
            continue
        riga = {"nome": (g.get("nome") or "").strip(),
                "pool_length": vasca, "race_event_id": evento}
        if not riga["nome"]:
            continue
        if _inserisci_gara(nuovo_id, riga) > 0:
            fatte += 1
    _svuota_cache()
    return nuovo_id, fatte


# ══════════════════════════════════════════════════════════════════
# Tempi degli atleti in gara
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=60, show_spinner=False)
def iscritti_gara(race_id: int) -> pd.DataFrame:
    df = query_df(RACE_ENTRIES_SQL, (int(race_id),))
    for c in ("entry_id", "athlete_id", "time_sec", "fin_score"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


# 29.45 · 1:02.35 · 1:01:02.35, con la virgola al posto del punto se capita
_TEMPO_RE = re.compile(r"^(?:(\d{1,2}):)?(?:(\d{1,2}):)?(\d{1,2})(?:[.,](\d{1,3}))?$")


def tempo_da_testo(testo: str | None) -> tuple[_dt.time | None, str | None]:
    """Testo digitato -> time di Postgres. Ritorna (valore, errore).

    Vuoto e' un valore buono: vuol dire iscritto senza tempo (non partito,
    ritirato o squalificato), che a database esiste gia' in 136 righe.
    """
    testo = (testo or "").strip()
    if not testo:
        return None, None
    m = _TEMPO_RE.match(testo)
    if not m:
        return None, (f"Tempo non valido: \"{testo}\". Usa 29.45, 1:02.35 "
                      "oppure 1:01:02.35.")
    a, b, sec, cent = m.groups()
    # Un solo gruppo prima dei secondi sono i minuti, due sono ore e minuti.
    ore, minuti = (int(a), int(b)) if b is not None else (0, int(a or 0))
    sec = int(sec)
    micro = int((cent or "0").ljust(3, "0")) * 1000
    if minuti > 59 or sec > 59:
        return None, f"Tempo non valido: \"{testo}\". Minuti e secondi vanno da 0 a 59."
    if ore > 23:
        return None, f"Tempo non valido: \"{testo}\"."
    if (ore, minuti, sec, micro) == (0, 0, 0, 0):
        return None, "Un tempo di zero non esiste: lascia vuoto se non c'e'."
    return _dt.time(ore, minuti, sec, micro), None


def tempo_in_testo(secondi) -> str:
    """Secondi -> testo editabile, senza le virgolette del formato a video."""
    if secondi is None or pd.isna(secondi):
        return ""
    s = float(secondi)
    ore, resto = int(s // 3600), s % 3600
    minuti, sec = int(resto // 60), resto % 60
    if ore:
        return f"{ore}:{minuti:02d}:{sec:05.2f}"
    if minuti:
        return f"{minuti}:{sec:05.2f}"
    return f"{sec:.2f}"


def _pulisci_punti(valore) -> tuple[int | None, str | None]:
    if valore is None or (isinstance(valore, float) and pd.isna(valore)):
        return None, None
    testo = str(valore).strip()
    if not testo:
        return None, None
    try:
        n = int(float(testo))
    except ValueError:
        return None, f"Punteggio non valido: \"{testo}\"."
    if n < 0 or n > PUNTI_MAX:
        return None, f"Punteggio fuori scala: {n}."
    return n, None


def salva_tempi(race_id: int, righe: list[dict],
                originali: list[dict]) -> tuple[dict, list[str]]:
    """Scrive la griglia dei tempi di una gara.

    righe: quello che si vede adesso, una voce per riga con athlete_id,
    tempo (testo), punti, categoria e entry_id (None se la riga e' nuova).
    originali: com'era prima, per capire cosa e' cambiato.

    Prima si controlla tutto, poi si scrive: se una riga sola e' sbagliata
    non parte nessuna query, se no si resterebbe a meta' strada.
    """
    errori: list[str] = []
    pronte: list[dict] = []
    visti: set[int] = set()

    for i, r in enumerate(righe, start=1):
        aid = r.get("athlete_id")
        if aid is None or (isinstance(aid, float) and pd.isna(aid)):
            errori.append(f"Riga {i}: manca l'atleta.")
            continue
        aid = int(aid)
        if aid in visti:
            errori.append(f"Riga {i}: l'atleta e' gia' in questa gara.")
            continue
        visti.add(aid)

        tempo, err = tempo_da_testo(r.get("tempo"))
        if err:
            errori.append(f"Riga {i}: {err}")
        punti, err_p = _pulisci_punti(r.get("punti"))
        if err_p:
            errori.append(f"Riga {i}: {err_p}")
        categoria = (str(r.get("categoria") or "").strip() or None)
        if categoria:
            categoria = categoria[:MAX_CATEGORIA]

        pronte.append({"entry_id": r.get("entry_id"), "athlete_id": aid,
                       "tempo": tempo, "punti": punti, "categoria": categoria})

    if errori:
        return {}, errori

    prima = {int(o["entry_id"]): o for o in originali
             if o.get("entry_id") is not None}
    conteggi = {"inseriti": 0, "modificati": 0, "eliminati": 0}
    rimaste: set[int] = set()

    for r in pronte:
        eid = r["entry_id"]
        if eid is None or (isinstance(eid, float) and pd.isna(eid)):
            execute(ENTRY_INSERT_SQL, (int(race_id), r["athlete_id"], r["tempo"],
                                       r["punti"], r["categoria"], _user_id()))
            conteggi["inseriti"] += 1
            continue
        eid = int(eid)
        rimaste.add(eid)
        vecchia = prima.get(eid)
        nuova = (r["athlete_id"], r["tempo"], r["punti"], r["categoria"])
        if vecchia is not None:
            tempo_vecchio, _ = tempo_da_testo(vecchia.get("tempo"))
            punti_vecchi, _ = _pulisci_punti(vecchia.get("punti"))
            cat_vecchia = (str(vecchia.get("categoria") or "").strip() or None)
            if nuova == (int(vecchia["athlete_id"]), tempo_vecchio,
                         punti_vecchi, cat_vecchia):
                continue          # niente da scrivere, la riga e' uguale
        execute(ENTRY_UPDATE_SQL, (r["athlete_id"], r["tempo"], r["punti"],
                                   r["categoria"], _user_id(), eid))
        conteggi["modificati"] += 1

    for eid in prima:
        if eid not in rimaste:
            execute(ENTRY_DEACTIVATE_SQL, (_user_id(), eid))
            conteggi["eliminati"] += 1

    _svuota_cache()
    return conteggi, []


# ══════════════════════════════════════════════════════════════════
# Iscrizioni alle gare
# ══════════════════════════════════════════════════════════════════
# L'iscrizione e' la riga di athlete_races con entry_time valorizzato e
# final_time ancora vuoto: quando la gara e' stata nuotata, Inserisci tempi
# scrive il risultato sulla riga che c'e' gia'.
#
# Tutti i controlli stanno qui e non nelle pagine: la finestra temporale, il
# limite di gare e la proprieta' dell'iscrizione si rileggono dal database
# prima di ogni scrittura. Un bottone disabilitato a video non e' una
# garanzia di niente.

# Quanti giorni prima dell'apertura ufficiale la squadra raccoglie le
# adesioni. Vale sia per il bottone in Agenda sia per la scrittura: la
# regola e' una sola, e sta anche nelle query (vedi queries.FINESTRA_APERTA).
GIORNI_ANTICIPO = 30

# Quanti giorni prima della chiusura ufficiale l'atleta smette di poter
# scrivere. L'ultimo giorno resta alla squadra per portare le adesioni sul
# portale federale: dal giorno di close_registration_date in poi non si
# iscrive e non si modifica piu' niente, si guarda. Vale per Iscriviti, per
# Modifica e per il bottone in Agenda, e la stessa condizione sta in SQL.
GIORNI_CODA = 1


def ultimo_giorno_utile(chiusura) -> _dt.date | None:
    """L'ultimo giorno in cui l'atleta puo' ancora scrivere."""
    quando = _data_pura(chiusura)
    return None if quando is None else quando - _dt.timedelta(days=GIORNI_CODA)


def primo_giorno_utile(apertura) -> _dt.date | None:
    """Il primo giorno in cui si raccolgono le adesioni."""
    quando = _data_pura(apertura)
    return None if quando is None else quando - _dt.timedelta(days=GIORNI_ANTICIPO)


def giorno_sollecito(apertura) -> _dt.date | None:
    """
    La data entro cui l'atleta deve aver dato le sue gare: il giorno prima
    dell'**apertura ufficiale**.

    Non e' il limite tecnico, che e' `ultimo_giorno_utile()` e cade molto
    piu' tardi: e' il giorno in cui gli allenatori devono avere le adesioni
    in mano per portarle sul portale federale. E' la data che conta per chi
    nuota, ed e' quella scritta in grande sia nella fascia dell'Agenda sia
    nella pagina Iscriviti. Sta qui una volta sola perche' le due pagine non
    possano dire due date diverse.
    """
    quando = _data_pura(apertura)
    return None if quando is None else quando - _dt.timedelta(days=GIORNI_CODA)


def stato_finestra(apertura, chiusura,
                   oggi: _dt.date | None = None) -> tuple[bool, str]:
    """
    (si puo' scrivere, perche' no), decisa sulle due date della
    manifestazione.

    La usa l'interfaccia per disegnare bottoni e messaggi: Agenda, le due
    pagine di iscrizione e la lista. Il controllo vero lo rifa' comunque
    `salva_iscrizioni`, che rilegge la finestra a database prima di scrivere.
    Sta qui una volta sola perche' prima ogni pagina se la riscriveva, e una
    riscrittura che resta indietro e' un bottone che promette quello che poi
    il server rifiuta.
    """
    oggi = oggi or _dt.date.today()
    da, a = primo_giorno_utile(apertura), ultimo_giorno_utile(chiusura)
    if da is None or a is None:
        return False, "Date di iscrizione non ancora registrate"
    if a < da:
        return False, "Le date di iscrizione non sono coerenti"
    if oggi < da:
        return False, f"Si parte il {da.strftime('%d/%m/%Y')}"
    if oggi > a:
        return False, f"Chiuse il {a.strftime('%d/%m/%Y')}"
    return True, ""


@st.cache_data(ttl=60, show_spinner=False)
def conteggi_gestione() -> dict:
    """I numeri dell'indice Gestione in una query sola.

    Con quattro letture separate i riquadri comparivano a scaglioni, uno per
    ogni risposta del database: la pagina sembrava rotta.
    """
    df = query_df(GESTIONE_CONTEGGI_SQL)
    if df.empty:
        return {}
    return {k: int(v or 0) for k, v in df.iloc[0].to_dict().items()}


@st.cache_data(ttl=60, show_spinner=False)
def manifestazioni_iscrivibili() -> pd.DataFrame:
    """Manifestazioni con le iscrizioni aperte oggi, estremi compresi."""
    df = query_df(SIGNUP_MEETS_SQL)
    for c in ("comp_id", "max_gare", "n_gare"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def finestra_iscrizioni(comp_id: int) -> dict:
    """Stato della finestra, riletto a database. Niente cache: e' il
    controllo che decide se una scrittura puo' partire."""
    df = query_df(SIGNUP_WINDOW_SQL, (int(comp_id),))
    if df.empty:
        return {"esiste": False, "aperta": False}
    r = df.iloc[0].to_dict()
    r["esiste"] = True
    r["aperta"] = bool(r.get("aperta"))
    massimo = r.get("max_gare")
    # Limite non valorizzato (o zero) vuol dire nessun limite dichiarato.
    r["max_gare"] = (None if massimo is None or pd.isna(massimo)
                     or int(massimo) <= 0 else int(massimo))
    return r


def motivo_chiusura(finestra: dict) -> str:
    """Frase da mostrare quando non si puo' scrivere."""
    if not finestra.get("esiste"):
        return "Manifestazione non trovata o non piu' attiva."
    apertura, chiusura = finestra.get("apertura"), finestra.get("chiusura")
    if apertura is None or chiusura is None:
        return ("Per questa manifestazione non sono state registrate le date "
                "di apertura e chiusura iscrizioni: chiedi all'amministratore.")
    oggi = _dt.date.today()
    anticipo = (_data_pura(finestra.get("anticipo"))
                or primo_giorno_utile(apertura))
    ultimo = (_data_pura(finestra.get("ultimo_giorno"))
              or ultimo_giorno_utile(chiusura))
    if anticipo is not None and oggi < anticipo:
        return (f"Si raccolgono le iscrizioni dal {anticipo.strftime('%d/%m/%Y')}, "
                f"{GIORNI_ANTICIPO} giorni prima dell'apertura ufficiale del "
                f"{apertura.strftime('%d/%m/%Y')}.")
    if ultimo is not None and oggi > ultimo:
        return (f"Il termine era il {ultimo.strftime('%d/%m/%Y')}, il giorno "
                f"prima della chiusura ufficiale del "
                f"{chiusura.strftime('%d/%m/%Y')}: l'ultimo giorno serve alla "
                "squadra per portare le adesioni sul portale federale. Per "
                "una correzione adesso serve l'amministratore.")
    return "Iscrizioni non disponibili."


@st.cache_data(ttl=60, show_spinner=False)
def gare_iscrizione(comp_id: int, athlete_id: int) -> pd.DataFrame:
    """Gare della manifestazione con la mia iscrizione e il mio personale.

    Il personale arriva dalla query: stessa specialita' e stessa vasca, solo
    gare individuali gia' nuotate.
    """
    df = query_df(SIGNUP_RACES_SQL, (int(athlete_id), int(athlete_id),
                                     int(comp_id)))
    for c in ("race_id", "pool_length", "dist_num", "entry_id", "entry_sec",
              "time_sec", "pb_sec", "session", "race_order"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if "race_date" in df.columns:
        df["race_date"] = pd.to_datetime(df["race_date"], errors="coerce")
    return df


@st.cache_data(ttl=60, show_spinner=False)
def iscrizioni_manifestazione(comp_id: int) -> pd.DataFrame:
    """Tutte le iscrizioni di una manifestazione, per allenatori e admin."""
    df = query_df(COMP_ENTRIES_ADMIN_SQL, (int(comp_id),))
    for c in ("entry_id", "athlete_id", "fin_code", "birth_year", "race_id",
              "pool_length", "dist_num", "entry_sec", "time_sec",
              "session", "race_order"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if "race_date" in df.columns:
        df["race_date"] = pd.to_datetime(df["race_date"], errors="coerce")
    return df


# ══════════════════════════════════════════════════════════════════
# Le iscrizioni gestite dallo staff
# ══════════════════════════════════════════════════════════════════
# In Gestione > Iscrizioni gare la tabella si lavora come un foglio di
# calcolo: si cambia la gara (l'atleta aveva chiesto i 100 e intendeva i
# 200), si corregge il tempo d'iscrizione, si aggiunge chi ha dato
# l'adesione a voce o a finestra chiusa, si toglie chi ha dato forfait. Tre
# colonne piu' il cestino e il + della griglia.
#
# Cambiare gara o atleta SPOSTA la riga invece di cancellarne una e crearne
# un'altra, cosi' si porta dietro la sua storia: da quando esiste, chi
# l'ha creata, e l'eventuale tempo gia' registrato. Togliere e' un soft
# delete come in tutta l'app, e rimettere in tabella la stessa coppia
# atleta-gara riattiva la riga di prima invece di accumularne una seconda.
#
# Due cose non si fanno da qui, e il rifiuto e' esplicito:
#   - togliere un'iscrizione che ha gia' il tempo di gara;
#   - intestare a un altro atleta una riga che ha gia' il tempo di gara.
# Quelli sono risultati, e si toccano da Inserisci tempi. Spostare di gara
# una riga che ha gia' il tempo invece si puo', ed e' voluto: e' il modo di
# rimettere a posto un tempo caricato sulla gara sbagliata.
#
# Come salva_tempi: prima si controlla tutto il lotto, poi si scrive. Se una
# riga e' sbagliata non parte nessuna query, se no si resta a meta' strada
# con meta' correzioni applicate e l'altra meta' no.


def _stato_iscrizioni_manif(comp_id: int) -> dict[int, dict]:
    """
    Tutte le iscrizioni della manifestazione, cancellate comprese, rilette
    a database e senza passare da nessuna cache.

    Le righe morte servono per riattivare invece di inserire: chi chiama si
    divide le due cose guardando is_deleted.
    """
    df = query_df(COMP_ENTRIES_STATE_SQL, (int(comp_id),))
    if df.empty:
        return {}
    return {int(r["entry_id"]): r for r in df.to_dict("records")}


def _atleti_scrivibili() -> dict[int, str]:
    """
    athlete_id -> nome, per i soli atleti attivi in anagrafica.

    Serve a dare un messaggio decente quando in tabella finisce qualcuno
    che non c'e' (o che e' stato disattivato nel frattempo). La guardia che
    conta sta comunque nella WHERE delle query di scrittura: qui si fa
    anche il controllo su is_athlete, che a database non e' un vincolo ma
    in squadra sì, perche' un dirigente non si iscrive alle gare.
    """
    df = elenco_atleti()
    if df.empty:
        return {}
    vivi = df[(df["is_deleted"] == False)                          # noqa: E712
              & (df["is_athlete"].astype(bool))]
    return {int(r["athlete_id"]):
            (f'{str(r.get("last_name") or "").strip()} '
             f'{str(r.get("first_name") or "").strip()}').strip().title()
            for r in vivi.to_dict("records")}


# I tre conteggi che salva_iscrizioni_staff torna sempre, anche a zero: la
# pagina ci costruisce il messaggio, e con le chiavi garantite non deve
# indovinare quali ci sono. E' condiviso, quindi si copia prima di usarlo.
ESITO_VUOTO = {"modificate": 0, "inserite": 0, "tolte": 0}


def salva_iscrizioni_staff(comp_id: int, righe: list[dict],
                           originali: list[dict]) -> tuple[dict, list[str]]:
    """
    Applica quello che lo staff ha fatto nella tabella delle iscrizioni.

    righe: una voce per riga della griglia, con athlete_id e race_id scelti
    nelle tendine, tempo (testo) ed entry_id, che e' None sulle righe
    aggiunte. Su una riga che esiste gia' l'athlete_id si puo' anche non
    passare: vuol dire che resta intestata a chi ce l'ha adesso.

    originali: com'era la tabella quando la pagina l'ha disegnata. Serve a
    due cose: scrivere solo quello che e' cambiato davvero, e sapere quali
    righe sono state TOLTE, cioe' quelle che c'erano e non tornano indietro.

    Attenzione a `originali`: deve essere la tabella **come si vede**,
    filtri compresi. Se arrivassero tutte le iscrizioni della
    manifestazione, quelle che il filtro nasconde sembrerebbero cancellate.

    Torna ({modificate, inserite, tolte}, errori). Se un controllo non
    passa non parte nessuna query.
    """
    errori: list[str] = []
    tutte = _stato_iscrizioni_manif(int(comp_id))
    stato = {eid: r for eid, r in tutte.items() if not r.get("is_deleted")}

    # Coppia gara-atleta -> riga morta, per riattivare invece di inserire.
    # Se per la stessa coppia ce n'e' piu' d'una si tiene la piu' vecchia.
    morte: dict[tuple[int, int], int] = {}
    for eid in sorted(tutte):
        r = tutte[eid]
        if r.get("is_deleted"):
            morte.setdefault((int(r["race_id"]), int(r["athlete_id"])), eid)

    gare = gare_manifestazione(int(comp_id))
    if gare.empty:
        return {}, ["Questa manifestazione non ha gare: il programma si "
                    "compila in Anagrafica manifestazioni."]
    valide = set(gare["race_id"].dropna().astype(int))
    nomi_gara = {int(r["race_id"]): str(r.get("name") or r.get("etichetta")
                                        or r["race_id"])
                 for r in gare.to_dict("records")}
    squadra = _atleti_scrivibili()

    prima = {int(o["entry_id"]): o for o in originali
             if o.get("entry_id") is not None}

    pronte: list[dict] = []        # righe che esistono: si aggiornano
    nuove: list[dict] = []         # righe aggiunte in tabella: si inseriscono
    viste: set[int] = set()

    for i, r in enumerate(righe, start=1):
        eid = _intero(r.get("entry_id"))
        attuale = stato.get(eid) if eid is not None else None
        if eid is not None and attuale is None:
            errori.append(
                "Una delle iscrizioni non c'e' piu' a database: qualcuno "
                "l'ha tolta mentre eri su questa pagina. Ricarica.")
            continue
        if eid is not None:
            if eid in viste:
                errori.append("La stessa iscrizione compare due volte nella "
                              "tabella: ricarica la pagina.")
                continue
            viste.add(eid)

        aid = _intero(r.get("athlete_id"))
        if aid is None and attuale is not None:
            aid = int(attuale["athlete_id"])   # riga che esiste: resta sua
        rid = _intero(r.get("race_id"))

        # Il nome serve nei messaggi: su una riga che esiste e' quello a
        # database, su una aggiunta quello appena scelto nella tendina, e
        # se manca anche quello si cita il numero di riga.
        chi = (str(attuale.get("atleta") or "").title() if attuale
               else squadra.get(aid) or f"Riga {i}")

        if aid is None:
            errori.append(f"{chi}: manca l'atleta.")
            continue
        # Su una riga che esiste l'atleta di adesso puo' essere stato
        # disattivato in anagrafica dopo l'iscrizione: non e' colpa di chi
        # sta salvando, e finche' non lo cambia la riga resta dov'e'.
        if aid not in squadra and not (attuale is not None
                                       and aid == int(attuale["athlete_id"])):
            errori.append(f"{chi}: non e' fra gli atleti attivi "
                          "dell'anagrafica.")
            continue
        if rid is None:
            errori.append(f"{chi}: manca la gara.")
            continue
        if rid not in valide:
            errori.append(f"{chi}: la gara scelta non e' di questa "
                          "manifestazione.")
            continue

        tempo, err = tempo_da_testo(r.get("tempo"))
        if err:
            errori.append(f"{chi}: {err}")
            continue

        if attuale is None:
            nuove.append({"athlete_id": aid, "race_id": rid, "tempo": tempo,
                          "chi": chi})
            continue

        if (aid != int(attuale["athlete_id"])
                and attuale.get("final_time") is not None):
            errori.append(
                f"{chi}: c'e' gia' il tempo di gara, l'iscrizione non si "
                "puo' intestare a un altro atleta. Il risultato si corregge "
                "da Inserisci tempi.")
            continue

        pronte.append({"entry_id": eid, "race_id": rid, "athlete_id": aid,
                       "tempo": tempo, "chi": chi, "attuale": attuale})

    # Le righe che c'erano in tabella e non tornano indietro: tolte col
    # cestino. Si guarda `prima`, cioe' quello che la pagina mostrava: le
    # iscrizioni nascoste da un filtro non sono in quell'elenco e quindi
    # non possono sembrare cancellate.
    tolte: list[dict] = []
    for eid in sorted(prima):
        if eid in viste:
            continue
        attuale = stato.get(eid)
        if attuale is None:
            continue                  # l'ha gia' tolta qualcun altro
        chi = str(attuale.get("atleta") or "").title()
        if attuale.get("final_time") is not None:
            errori.append(
                f"{chi}: c'e' gia' il tempo di gara, l'iscrizione non si "
                "puo' togliere. Il risultato si cancella da Inserisci "
                "tempi.")
            continue
        tolte.append({"entry_id": eid, "chi": chi})

    via = {t["entry_id"] for t in tolte}

    # Il doppione si cerca sulla fotografia di COME RESTEREBBE la
    # manifestazione, non solo sulle righe toccate: chi sposta Rossi sui 100
    # dove Rossi c'e' gia' da prima non vede la collisione nella tabella,
    # perche' l'altra riga e' rimasta ferma ed e' magari filtrata via.
    # La chiave e' la stessa dell'indice unico parziale a database.
    modificate = {p["entry_id"]: p for p in pronte}
    dopo: dict[tuple[int, int], list[str]] = {}
    for eid, riga_db in stato.items():
        if eid in via:
            continue                  # sta per sparire: non occupa niente
        p = modificate.get(eid)
        if p is not None:
            chiave = (p["race_id"], p["athlete_id"])
            nome = p["chi"]
        else:
            chiave = (int(riga_db["race_id"]), int(riga_db["athlete_id"]))
            nome = str(riga_db.get("atleta") or "").title()
        dopo.setdefault(chiave, []).append(nome)
    for n in nuove:
        dopo.setdefault((n["race_id"], n["athlete_id"]), []).append(n["chi"])

    for (rid, _aid), nomi in sorted(dopo.items()):
        if len(nomi) > 1:
            errori.append(
                f"{nomi[0]} finirebbe {len(nomi)} volte in "
                f"{nomi_gara.get(rid, rid)}: un atleta puo' stare una volta "
                "sola nella stessa gara.")

    if errori:
        return {}, sorted(set(errori))

    # Solo le righe che cambiano davvero: riscrivere quelle uguali sporca
    # last_modification_user_id per niente.
    da_scrivere = []
    for p in pronte:
        vecchia = prima.get(p["entry_id"])
        if vecchia is not None:
            tempo_vecchio, _ = tempo_da_testo(vecchia.get("tempo"))
            aid_vecchio = _intero(vecchia.get("athlete_id"))
            if aid_vecchio is None:
                aid_vecchio = int(p["attuale"]["athlete_id"])
            if (p["race_id"] == _intero(vecchia.get("race_id"))
                    and p["athlete_id"] == aid_vecchio
                    and p["tempo"] == tempo_vecchio):
                continue
        da_scrivere.append(p)

    if not (da_scrivere or nuove or tolte):
        return dict(ESITO_VUOTO), []

    # L'ordine degli spostamenti si calcola PRIMA di scrivere qualunque
    # cosa: se non si riesce a trovarlo, il database deve restare com'era e
    # non a meta' strada. La fotografia di partenza e' quella senza le
    # righe che stiamo per togliere, perche' le cancellazioni vanno per
    # prime e liberano i posti.
    vivi = {eid: r for eid, r in stato.items() if eid not in via}
    ordinate: list[tuple[dict, int, int, object]] = []
    if da_scrivere:
        ordinate, errore_ordine = _ordina_spostamenti(da_scrivere, vivi,
                                                      valide)
        if errore_ordine:
            return {}, [errore_ordine]

    conteggi = dict(ESITO_VUOTO)

    # 1. Le cancellazioni, che liberano le coppie gara-atleta su cui
    #    possono dover arrivare gli spostamenti e gli inserimenti.
    for t in tolte:
        if execute(ENTRY_DEACTIVATE_SQL, (_user_id(), t["entry_id"])):
            conteggi["tolte"] += 1

    # 2. Gli spostamenti, nell'ordine in cui si possono scrivere davvero.
    for p, race_id, athlete_id, tempo in ordinate:
        toccate_ora = execute(ENTRY_MOVE_SQL,
                              (race_id, athlete_id, tempo, _user_id(),
                               p["entry_id"], race_id, athlete_id))
        if not toccate_ora:
            errori.append(
                f"{p['chi']}: la riga non e' stata aggiornata. La gara "
                "scelta non risulta di questa manifestazione, oppure "
                "l'atleta non e' piu' in anagrafica.")
            continue
        if race_id == p["race_id"] and athlete_id == p["athlete_id"]:
            conteggi["modificate"] += 1

    # 3. Gli inserimenti, per ultimi: occupano i posti, non ne liberano.
    for n in nuove:
        vecchia = morte.get((n["race_id"], n["athlete_id"]))
        if vecchia is not None:
            # C'era e l'avevano tolta: si rimette in piedi quella riga
            # invece di accumularne una seconda sulla stessa gara.
            toccate_ora = execute(ENTRY_REACTIVATE_SQL,
                                  (n["tempo"], _user_id(), int(vecchia)))
        else:
            toccate_ora = execute(STAFF_ENTRY_INSERT_SQL,
                                  (n["tempo"], _user_id(), n["race_id"],
                                   int(comp_id), n["athlete_id"]))
        if not toccate_ora:
            errori.append(
                f"{n['chi']}: l'iscrizione non e' stata aggiunta. Controlla "
                f"che {nomi_gara.get(n['race_id'], n['race_id'])} sia di "
                "questa manifestazione, che l'atleta sia in anagrafica e "
                "che non ci sia gia' una riga con il tempo di gara.")
            continue
        conteggi["inserite"] += 1

    _svuota_cache()
    return conteggi, errori


def _ordina_spostamenti(da_scrivere: list[dict], stato: dict[int, dict],
                        valide: set[int]) -> tuple[list, str | None]:
    """
    Mette gli spostamenti nell'ordine in cui si possono scrivere davvero.

    Il problema: lo stato finale puo' essere validissimo e lo stesso una
    singola UPDATE puo' sbattere contro l'indice unico parziale, perche' le
    righe si spostano una alla volta. Caso tipico, e tutt'altro che raro:
    un atleta ha chiesto 50 e 100 invertiti, si scambiano le due gare, e la
    prima UPDATE trova l'altra riga ancora ferma dove deve arrivare. Vale
    allo stesso modo per gli atleti: due righe della stessa gara intestate
    l'una all'altro sono lo stesso scambio visto per l'altro verso.

    Si scrive quindi per gradi: a ogni giro si fanno partire gli spostamenti
    la cui destinazione e' libera *in quel momento*. Questo scioglie da solo
    tutte le catene (A va dove nessuno sta, B va nel posto che A ha appena
    lasciato, e cosi' via).

    Quello che resta dopo un giro senza progressi e' un ciclo chiuso, cioe'
    uno scambio. Li' si rompe il cerchio parcheggiando una riga su una gara
    della manifestazione dove quell'atleta non c'e': un giro in piu', e poi
    la catena si scioglie come le altre. Se una gara libera non esiste si
    torna indietro con un messaggio, invece di lasciare le cose a meta'.

    `stato` e' la fotografia su cui si ragiona, cancellazioni di questo
    salvataggio gia' sottratte, e le righe dentro vengono aggiornate mano a
    mano per seguire le scritture.

    Torna (elenco di (riga, race_id, athlete_id, tempo) nell'ordine di
    scrittura, errore). Il parcheggio compare due volte: una per andarci,
    una per uscirne.
    """
    # Dove sta adesso ogni atleta: chiave dell'indice -> entry_id.
    posto: dict[tuple[int, int], int] = {
        (int(r["race_id"]), int(r["athlete_id"])): int(eid)
        for eid, r in stato.items()}

    rimasti = {p["entry_id"]: p for p in da_scrivere}
    ordine: list[tuple[dict, int, int, object]] = []
    gia_parcheggiate: set[int] = set()

    def _libera(p: dict) -> bool:
        chi_ce = posto.get((p["race_id"], p["athlete_id"]))
        return chi_ce is None or chi_ce == p["entry_id"]

    def _sposta(p: dict, gara: int, atleta: int, tempo) -> None:
        attuale = stato[p["entry_id"]]
        posto.pop((int(attuale["race_id"]), int(attuale["athlete_id"])), None)
        posto[(gara, atleta)] = p["entry_id"]
        attuale["race_id"] = gara        # la copia locale segue le scritture
        attuale["athlete_id"] = atleta
        ordine.append((p, gara, atleta, tempo))

    while rimasti:
        pronti = [p for p in rimasti.values() if _libera(p)]
        if pronti:
            for p in pronti:
                _sposta(p, p["race_id"], p["athlete_id"], p["tempo"])
                rimasti.pop(p["entry_id"])
            continue

        # Nessuno puo' muoversi: e' un ciclo chiuso, cioe' uno scambio. Si
        # rompe il cerchio parcheggiando una riga su una gara della
        # manifestazione dove quell'atleta non c'e' e dove nessuno degli
        # spostamenti in sospeso deve arrivare. Al giro dopo la catena si
        # scioglie da sola, e la riga parcheggiata arriva a destinazione
        # come tutte le altre: resta in `rimasti` apposta.
        #
        # Al parcheggio la riga ci va gia' intestata all'atleta di arrivo:
        # e' quella la coppia che deve risultare libera, perche' e' quella
        # che l'indice unico guarda dopo la prima scrittura.
        mete = {q["race_id"] for q in rimasti.values()}
        scelto = parcheggio = None
        for p in rimasti.values():
            if p["entry_id"] in gia_parcheggiate:
                continue              # una volta a testa, se no si gira a vuoto
            for rid in sorted(valide):
                if rid in mete or posto.get((rid, p["athlete_id"])) is not None:
                    continue
                scelto, parcheggio = p, rid
                break
            if scelto is not None:
                break
        if scelto is None:
            nomi = sorted({q["chi"] for q in rimasti.values()})
            return [], (
                f"Lo scambio per {', '.join(nomi)} non si puo' fare in un "
                "colpo solo: non c'e' una gara libera da cui passare. "
                "Sposta prima una delle due iscrizioni su un'altra gara e "
                "salva, poi fai il resto; oppure togli una delle due righe, "
                "salva, e rimettila dopo.")
        # Al parcheggio ci si va con il tempo che la riga ha gia': quello
        # buono lo scrive il passaggio finale.
        _sposta(scelto, parcheggio, scelto["athlete_id"],
                stato[scelto["entry_id"]]["entry_time"])
        gia_parcheggiate.add(scelto["entry_id"])

    return ordine, None


@st.cache_data(ttl=60, show_spinner=False)
def mie_iscrizioni(athlete_id: int) -> pd.DataFrame:
    """Le mie iscrizioni alle manifestazioni non ancora concluse."""
    df = query_df(MY_SIGNUPS_SQL, (int(athlete_id),))
    for c in ("entry_id", "comp_id", "pool_length", "entry_sec", "time_sec",
              "session", "race_order"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    if "race_date" in df.columns:
        df["race_date"] = pd.to_datetime(df["race_date"], errors="coerce")
    return df


def mie_manifestazioni(athlete_id: int) -> pd.DataFrame:
    """
    Una riga per manifestazione in cui l'atleta ha almeno un'iscrizione.

    L'ordine arriva dalla query: prima quelle da nuotare, dalla piu' vicina,
    poi lo storico dalla piu' recente. Serve a tre posti (l'indice delle
    iscrizioni, la pagina Modifica e la lista), quindi sta qui e non in
    pagina: contate in tre modi diversi, i numeri non tornavano.
    """
    mie = mie_iscrizioni(int(athlete_id))
    if mie.empty:
        return mie
    mie = mie.copy()
    mie["start_date"] = pd.to_datetime(mie["start_date"], errors="coerce")
    quante = mie.groupby("comp_id", sort=False).size()
    teste = mie.drop_duplicates(subset="comp_id").copy()
    colonne = [c for c in ("comp_id", "manifestazione", "start_date",
                           "chiusura", "ultimo_giorno", "aperta", "futura")
               if c in teste.columns]
    teste = teste[colonne]
    teste["gare"] = teste["comp_id"].map(quante).astype(int)
    return teste


def conta_individuali(athlete_id: int, comp_id: int) -> int:
    df = query_df(SIGNUP_COUNT_SQL, (int(athlete_id), int(comp_id)))
    return 0 if df.empty else int(df.iloc[0]["individuali"] or 0)


def _iscrizione_di(entry_id: int) -> dict | None:
    """Una riga di iscrizione per id, con il suo proprietario.

    Non la usa piu' il salvataggio, che adesso rilegge tutta la
    manifestazione con _stato_a_database: resta per chi deve controllare una
    riga sola, per esempio prima di toccarla da una pagina di servizio.
    """
    df = query_df(ENTRY_OWNER_SQL, (int(entry_id),))
    return None if df.empty else df.iloc[0].to_dict()


def _stato_a_database(athlete_id: int, comp_id: int) -> dict[int, dict]:
    """
    Le righe che l'atleta ha davvero in quella manifestazione, adesso.

    Niente cache: `gare_iscrizione` ne ha uno da 60 secondi, giusto per la
    pagina ma pessimo per decidere se inserire o aggiornare. Fra il momento
    in cui la pagina ha letto le gare e il momento in cui si salva puo'
    essere entrata una riga da un'altra scheda del browser, da un altro
    dispositivo o da Inserisci tempi, e allora l'inserimento sbatterebbe
    contro l'indice unico.

    Restituisce race_id -> riga, con la riga attiva che ha la precedenza su
    quella cancellata (l'ORDER BY mette le attive per prime).
    """
    df = query_df(ENTRY_STATE_SQL, (int(athlete_id), int(comp_id)))
    stato: dict[int, dict] = {}
    if df.empty:
        return stato
    for r in df.to_dict("records"):
        stato.setdefault(int(r["race_id"]), r)
    return stato


def salva_iscrizioni(athlete_id: int, comp_id: int,
                     scelte: list[dict]) -> tuple[dict, list[str]]:
    """Allinea le iscrizioni dell'atleta a quello che ha scelto in pagina.

    scelte: una voce per gara con race_id, iscritto (bool), tempo (testo) e
    l'entry_id se l'iscrizione c'e' gia'.

    Controlla tutto prima di scrivere: finestra aperta, gare che appartengono
    davvero a questa manifestazione, limite delle individuali, formato dei
    tempi, e che ogni riga toccata sia dell'atleta e non porti gia' un
    risultato. Se qualcosa non torna non parte nessuna query.
    """
    errori: list[str] = []
    finestra = finestra_iscrizioni(int(comp_id))
    if not finestra.get("aperta"):
        return {}, [motivo_chiusura(finestra)]

    # Le gare vere di questa manifestazione, rilette a database: cosi' un
    # race_id arrivato da un widget manomesso non passa.
    vere = gare_iscrizione(int(comp_id), int(athlete_id))
    if vere.empty:
        return {}, ["Questa manifestazione non ha gare."]
    mappa = {int(r["race_id"]): r for r in vere.to_dict("records")}

    volute: list[dict] = []
    for s in scelte:
        rid = s.get("race_id")
        if rid is None or int(rid) not in mappa:
            errori.append("Gara non valida per questa manifestazione.")
            continue
        gara = mappa[int(rid)]
        if not s.get("iscritto"):
            continue
        relay = bool(gara.get("is_relay"))
        # Nelle staffette l'atleta da' la disponibilita': la squadra e il
        # tempo li decide l'allenatore, qui non si scrive nessun tempo.
        tempo, err = (None, None) if relay else tempo_da_testo(s.get("tempo"))
        if err:
            errori.append(f"{gara['etichetta']}: {err}")
        # Campo lasciato vuoto: vale il personale, che e' il tempo che la
        # segreteria metterebbe comunque sul modulo.
        if not relay and tempo is None and not err:
            pb = gara.get("pb_sec")
            if pb is not None and not pd.isna(pb):
                tempo, _ = tempo_da_testo(tempo_in_testo(pb))
        volute.append({"race_id": int(rid), "relay": relay, "tempo": tempo,
                       "entry_id": s.get("entry_id")})

    massimo = finestra.get("max_gare")
    individuali = sum(1 for v in volute if not v["relay"])
    if massimo is not None and individuali > massimo:
        errori.append(f"Puoi iscriverti al massimo a {massimo} gare "
                      f"individuali: ne hai scelte {individuali}. Le "
                      "staffette non contano.")

    # Lo stato vero, riletto adesso e senza cache: e' questo che decide fra
    # inserire, aggiornare e riattivare, non l'entry_id che arriva dalla
    # pagina. La pagina puo' avere in mano una fotografia vecchia di un
    # minuto, e intanto la riga puo' essere nata altrove.
    stato = _stato_a_database(int(athlete_id), int(comp_id))
    presenti = {rid: r for rid, r in stato.items() if not r["is_deleted"]}
    tenute = {v["race_id"] for v in volute}

    for rid, r in presenti.items():
        if rid in tenute:
            continue
        if r.get("final_time") is not None:
            nome = mappa.get(rid, {}).get("etichetta", f"gara {rid}")
            errori.append(f"{nome}: c'e' gia' il tempo di gara, "
                          "l'iscrizione non si puo' togliere. Chiedi "
                          "all'amministratore.")

    if errori:
        return {}, errori

    conteggi = {"inserite": 0, "aggiornate": 0, "tolte": 0}

    try:
        for v in volute:
            riga = stato.get(v["race_id"])

            if riga is None:
                # Nessuna traccia: si inserisce. L'ON CONFLICT dentro la
                # query fa da rete se la riga nasce proprio adesso da
                # un'altra parte: aggiorna il tempo invece di fallire.
                execute(SIGNUP_INSERT_SQL, (v["race_id"], int(athlete_id),
                                            v["tempo"], _user_id()))
                conteggi["inserite"] += 1
                continue

            if riga["is_deleted"]:
                # Si era tolto e ci ripensa: si rimette in piedi la riga
                # vecchia invece di crearne un'altra sulla stessa gara.
                execute(ENTRY_REACTIVATE_SQL, (v["tempo"], _user_id(),
                                               int(riga["entry_id"])))
                conteggi["inserite"] += 1
                continue

            if riga.get("final_time") is not None:
                continue                  # c'e' gia' il risultato
            if riga.get("entry_time") == v["tempo"]:
                continue                  # niente da cambiare
            execute(SIGNUP_UPDATE_SQL, (v["tempo"], _user_id(),
                                        int(riga["entry_id"])))
            conteggi["aggiornate"] += 1

        for rid, r in presenti.items():
            if rid in tenute or r.get("final_time") is not None:
                continue
            execute(ENTRY_DEACTIVATE_SQL, (_user_id(), int(r["entry_id"])))
            conteggi["tolte"] += 1
    except Exception:
        # Qualunque cosa vada storta a database, l'atleta non deve vedere un
        # traceback: le scritture vanno una per volta e in autocommit,
        # quindi quelle gia' passate restano e basta rifare il salvataggio.
        _svuota_cache()
        return {}, ["Non sono riuscito a salvare tutto: riapri la pagina e "
                    "controlla le tue iscrizioni prima di riprovare."]

    _svuota_cache()
    return conteggi, []


# ══════════════════════════════════════════════════════════════════
# Registro accessi
# ══════════════════════════════════════════════════════════════════

def svuota_registro() -> int:
    """
    Cancella davvero le righe del registro accessi e restituisce quante ne
    ha tolte. Qui la cancellazione fisica ci sta: un log si svuota, non si
    disattiva, e tenere righe morte in giro non aiuterebbe nessuno.
    """
    return int(execute(ACCESS_LOG_DELETE_SQL) or 0)


# ══════════════════════════════════════════════════════════════════
# Preferiti
# ══════════════════════════════════════════════════════════════════
# La stella accanto a un atleta, legata a chi l'ha messa. Prima stava solo
# in `st.session_state` e quindi durava quanto la sessione: su Community
# Cloud l'app va in pausa da sola e al risveglio i preferiti erano spariti.
# Adesso la riga sta su `athlete_favorites` e segue l'atleta su qualunque
# dispositivo.

PREFERITI_VUOTI = ["athlete_id", "full_name", "inattivo", "da_quando"]


def _tabella_assente(err: Exception) -> bool:
    """
    True se l'errore e' "questa tabella non esiste" (SQLSTATE 42P01).

    Serve a non far cadere mezza app quando il codice arriva a destinazione
    prima della sua tabella: il deploy su Community Cloud parte da un push,
    la migrazione la si lancia a mano, e fra i due c'e' una finestra. In
    quella finestra i preferiti devono spegnersi, non buttare giu' il
    Profilo e la Scheda atleta, che la stella la disegnano tutte e due.
    """
    return (getattr(err, "sqlstate", None) == "42P01"
            or type(err).__name__ == "UndefinedTable")


@st.cache_data(ttl=300, show_spinner=False)
def preferiti_di(athlete_id: int) -> pd.DataFrame:
    """
    I preferiti di un atleta, in ordine alfabetico e gia' con i nomi.

    Cachata perche' la stella si disegna in piu' punti della stessa pagina
    (il selettore, l'elenco, la testata della scheda) e sarebbe una lettura
    per ognuno. Ogni scrittura svuota il cache, quindi la stella cambia
    colore subito.

    Senza la tabella torna vuota: l'app resta in piedi e la stella non fa
    niente. Qualunque altro errore passa, perche' nasconderlo vorrebbe dire
    mostrare "nessun preferito" a chi invece ne ha.
    """
    try:
        df = query_df(FAVORITES_SQL, (int(athlete_id),))
    except Exception as err:
        if _tabella_assente(err):
            return pd.DataFrame(columns=PREFERITI_VUOTI)
        raise
    if not df.empty:
        df["athlete_id"] = pd.to_numeric(df["athlete_id"], errors="coerce")
    return df


def aggiungi_preferito(athlete_id: int, preferito_id: int) -> bool:
    """Mette la stella. Ripetere l'operazione non e' un errore.

    Torna False se la tabella non c'e' ancora, cosi' la pagina puo' dirlo
    invece di far finta che sia andata."""
    try:
        execute(FAVORITE_INSERT_SQL, (int(athlete_id), int(preferito_id),
                                      _user_id()))
    except Exception as err:
        if _tabella_assente(err):
            return False
        raise
    preferiti_di.clear()
    return True


def togli_preferito(athlete_id: int, preferito_id: int) -> bool:
    """Toglie la stella. Se non c'era, non succede niente."""
    try:
        execute(FAVORITE_DELETE_SQL, (int(athlete_id), int(preferito_id)))
    except Exception as err:
        if _tabella_assente(err):
            return False
        raise
    preferiti_di.clear()
    return True


# ══════════════════════════════════════════════════════════════════
# Il sollecito della pre-iscrizione
# ══════════════════════════════════════════════════════════════════
# Due date diverse, e non è una svista.
#
# Il **limite tecnico** è il giorno prima della chiusura ufficiale: oltre
# quello `salva_iscrizioni` non scrive più, ed è la regola di
# `queries.FINESTRA_APERTA`.
#
# Il **sollecito** è il giorno prima dell'apertura ufficiale, ed è una
# scadenza della squadra, non del portale: il giorno in cui si apre il
# portale federale gli allenatori devono già avere le adesioni in mano per
# portarcele. Chi si pre-iscrive dopo può ancora farlo dall'app, ma rischia
# di arrivare quando l'iscrizione vera è già stata mandata.
#
# Il sollecito avvisa e basta: non blocca niente e non entra in nessun
# controllo di scrittura.

GIORNI_SOLLECITO_ROSSO = 3   # da qui in giù la fascia diventa rossa

# Quante scadenze far vedere in cima all'Agenda. A stagione piena capita di
# averne tre aperte insieme, e sono tre decisioni diverse da prendere; oltre
# la terza si smette, se no la pagina diventa una colonna di avvisi e il
# calendario finisce sotto l'orizzonte del telefono.
MAX_SOLLECITI = 3


def _conta_mie(athlete_id: int | None) -> dict[int, int]:
    """comp_id -> quante gare ho già scelto lì dentro."""
    if athlete_id is None:
        return {}
    righe = mie_iscrizioni(int(athlete_id))
    if righe.empty or "comp_id" not in righe.columns:
        return {}
    righe = righe[righe["comp_id"].notna()]
    if righe.empty:
        return {}
    return {int(k): int(v)
            for k, v in righe.groupby("comp_id").size().items()}


def solleciti(athlete_id: int | None, oggi: _dt.date | None = None,
              quanti: int = MAX_SOLLECITI) -> list[dict]:
    """
    Le pre-iscrizioni aperte oggi, dalla più urgente. Lista vuota se non
    ce n'è nessuna.

    **L'ordine lo decide la scadenza della pre-iscrizione, non la data
    della gara.** Le due cose non vanno sempre nello stesso verso: una gara
    più lontana può aprire le iscrizioni prima, e ordinando per data della
    gara finirebbe in cima quella che non si può più fare, nascondendo
    quella che scade domani. In fascia si legge la scadenza, quindi è la
    scadenza che deve dare l'ordine.

    In fondo vanno quelle su cui non c'è più niente da decidere: dove le
    gare le ho già date (resta solo da sapere fino a quando posso
    cambiarle) e dove la scadenza è passata (si può ancora scrivere fino al
    limite tecnico, ma l'iscrizione vera può essere già partita). Restano a
    video come promemoria, sotto a quelle che chiedono una risposta.

    Ogni voce porta anche quante gare l'atleta ha già scelto lì dentro,
    perché a chi si è già pre-iscritto non si fa la predica: gli si dice
    solo fino a quando può cambiare idea.
    """
    aperte = manifestazioni_iscrivibili()
    if aperte.empty:
        return []

    oggi = oggi or _dt.date.today()
    mie_per_manif = _conta_mie(athlete_id)

    fuori: list[dict] = []
    for r in aperte.to_dict("records"):
        apertura = _data_pura(r.get("apertura"))
        if apertura is None:
            continue          # senza apertura non si inventa una scadenza
        comp_id = _intero(r.get("comp_id"))
        if comp_id is None:
            continue
        sollecito = giorno_sollecito(apertura)
        mie = mie_per_manif.get(comp_id, 0)
        scaduto = oggi > sollecito
        fuori.append({
            "comp_id": comp_id,
            "nome": str(r.get("nome") or "Manifestazione"),
            # I due link viaggiano con la voce perche' in fascia il nome
            # della manifestazione e' cliccabile, come sulla scheda
            # dell'agenda. Stessi nomi di campo della query e della scheda:
            # un vocabolario solo, se no la stessa cosa finisce con due nomi.
            "website_link": str(r.get("website_link") or "").strip() or None,
            "pdf_link": str(r.get("pdf_link") or "").strip() or None,
            "start_date": _data_pura(r.get("start_date")),
            "apertura": apertura,
            "sollecito": sollecito,
            "ultimo_giorno": (_data_pura(r.get("ultimo_giorno"))
                              or ultimo_giorno_utile(r.get("chiusura"))),
            "giorni": (sollecito - oggi).days,
            "scaduto": scaduto,
            "mie_gare": mie,
            # Chiede una risposta: le gare non le ho date e sono ancora in
            # tempo. E' questo che porta la voce in cima.
            "da_fare": not (mie or scaduto),
        })

    fuori.sort(key=lambda s: (0 if s["da_fare"] else 1, s["sollecito"],
                              s["start_date"] or _dt.date.max))
    return fuori[:quanti] if quanti else fuori


def prossimo_sollecito(athlete_id: int | None,
                       oggi: _dt.date | None = None) -> dict | None:
    """La pre-iscrizione più urgente, o None se non ce n'è nessuna."""
    tutti = solleciti(athlete_id, oggi=oggi, quanti=1)
    return tutti[0] if tutti else None



# ══════════════════════════════════════════════════════════════════
# Circuito Aquasport: caricamento di una giornata
# ══════════════════════════════════════════════════════════════════
# Il flusso sta in views/aquasport_admin.py: si legge il file, si aggancia
# all'anagrafica, si guarda l'anteprima e poi si scrive qui. La scrittura
# sostituisce in blocco le righe di quella giornata e tocca solo la tabella
# aquasport_risultati: athlete_races e fin_score restano come sono.

@st.cache_data(ttl=60, show_spinner=False)
def anagrafica_aquasport() -> pd.DataFrame:
    """Tutti gli atleti, attivi e no, per agganciare le righe del file."""
    df = query_df(AQUASPORT_ANAGRAFICA_SQL)
    for c in ("athlete_id", "birth_year", "fin_code"):
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


def righe_aquasport(comp_id: int) -> list[dict]:
    """Le righe gia' caricate per una giornata, rilette senza cache: e' il
    confronto che decide se c'e' qualcosa da scrivere."""
    if query_df(AQUASPORT_TABELLA_SQL).empty:
        return []
    df = query_df(AQUASPORT_RISULTATI_SQL, ([int(comp_id)],))
    return aquasport.righe_da_db(df)


def carica_aquasport(comp_id: int, righe: list[dict]) -> dict:
    """Scrive le righe di una giornata al posto di quelle che c'erano.

    Ripetibile: se il contenuto e' identico a quello gia' caricato (stesse
    partenze, stessi punti, stessi agganci, in qualunque ordine) non scrive
    niente e lo dice. Altrimenti una sola istruzione toglie le vecchie e
    mette le nuove: o tutto o niente.

    Restituisce {"invariata": bool, "tolte": n, "inserite": n}.
    """
    if not righe:
        raise ValueError("Nessuna riga da caricare.")
    if query_df(AQUASPORT_TABELLA_SQL).empty:
        raise RuntimeError("La tabella aquasport_risultati non c'e' ancora: "
                           "lancia la migrazione prima di caricare.")
    if aquasport.impronta(righe_aquasport(comp_id)) == aquasport.impronta(righe):
        return {"invariata": True, "tolte": 0, "inserite": 0}
    esito = execute(AQUASPORT_SOSTITUISCI_SQL,
                    (int(comp_id), _user_id(), int(comp_id),
                     json.dumps(aquasport.per_sql(righe))),
                    returning=True) or {}
    _svuota_cache()
    return {"invariata": False, "tolte": int(esito.get("tolte") or 0),
            "inserite": int(esito.get("inserite") or 0)}
