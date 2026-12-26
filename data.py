"""
data.py — caricamento dati e piccole elaborazioni.

Regole che valgono per tutte le funzioni qui dentro:
  - il cast dei tipi si fa DENTRO la funzione cachata (psycopg restituisce
    Decimal, e mutare un DataFrame dopo il cache manda in segfault pyarrow);
  - chi consuma questi DataFrame lavora sempre su .copy().
"""
from __future__ import annotations

import pandas as pd
import streamlit as st

import aquasport
import season as season_mod
from db import query_df
from queries import (
    ACCESS_LOG_SQL, ACCESS_LOG_STATS_SQL, COMPETITION_HISTORY_SQL,
    COMPETITION_RESULTS_SQL, AGENDA_SQL, ALLTIME_PB_SQL, ALL_ATHLETES_SQL, ATHLETES_SQL, CLUB_RANKING_SQL, COMPARE_PB_SQL,
    FIN_LEADERBOARD_SQL, FREQUENCY_SQL, PB_SQL, RACES_SQL, RANKING_SQL,
    SEASONS_SQL, SEASON_META_SQL, SPLITS_BY_EVENT_SQL, SPLITS_SQL, TREND_SQL,
    ATHLETE_CERTIFICATE_SQL, con_fin,
    AQUASPORT_CARICATE_SQL, AQUASPORT_CLUB_SQL, AQUASPORT_GIORNATE_SQL,
    AQUASPORT_RISULTATI_SQL, AQUASPORT_TABELLA_SQL, MY_COMPETITIONS_SQL,
    COMPLEANNI_SQL,
)

TTL = 3600

# L'Agenda e' l'eccezione, e il motivo vale la riga in piu'. Tutto il resto
# qui dentro e' storico: un risultato del 2019 fra un'ora e' uguale a
# adesso, e un'ora di cache non si vede. Il calendario no: e' l'unica
# pagina che dice cosa c'e' da fare adesso, e lo staff lo cambia mentre la
# gente la guarda. Con un'ora di cache una manifestazione tolta dal
# calendario resta a video per un'ora, e il bottone Iscriviti continua a
# portarci dentro. Peggio ancora se la riga is_deleted la si scrive
# direttamente a database: li' non passa da `crud`, quindi nessuno svuota
# le cache e l'unica cosa che la fa sparire e' lo scadere del TTL.
TTL_AGENDA = 60


def _num(df: pd.DataFrame, cols) -> pd.DataFrame:
    for c in cols:
        if c in df.columns:
            df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


# ══════════════════════════════════════════════════════════════════
# Anagrafica e stagioni
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=TTL, show_spinner=False)
def load_seasons() -> list[int]:
    df = query_df(SEASONS_SQL)
    if df.empty:
        return [season_mod.current_season_year()]
    return [int(v) for v in df["season_start_year"].tolist()]


@st.cache_data(ttl=TTL, show_spinner=False)
def load_athletes(season_year: int) -> pd.DataFrame:
    start, end = season_mod.bounds(season_year)
    df = query_df(ATHLETES_SQL, (season_mod.category_year(season_year), start, end))
    return _num(df, ("age", "birth_year", "master_cat", "fin_code", "athlete_id"))


@st.cache_data(ttl=TTL, show_spinner=False)
def load_all_athletes(season_year: int) -> pd.DataFrame:
    df = query_df(ALL_ATHLETES_SQL, (season_mod.category_year(season_year),))
    return _num(df, ("age", "birth_year", "master_cat", "fin_code", "athlete_id"))


# ══════════════════════════════════════════════════════════════════
# Scheda atleta
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=TTL, show_spinner=False)
def load_report(athlete_id: int, season_year: int,
                solo_fin: bool | None = None) -> dict:
    curr_start, curr_end = season_mod.bounds(season_year)
    # In modalita' "tutte le stagioni" non esiste una stagione precedente:
    # previous_bounds restituisce un intervallo vuoto e i PB di confronto
    # risultano nulli, che e' esattamente quello che vogliamo mostrare.
    prev_start, prev_end = season_mod.previous_bounds(season_year)

    meta = query_df(con_fin(SEASON_META_SQL, solo_fin),
                    (athlete_id, curr_start, curr_end))
    meta = _num(meta, ("total_races", "total_competitions", "distinct_events",
                       "avg_fin_score", "best_fin_score"))

    pb = query_df(con_fin(PB_SQL, solo_fin), (
        curr_start, curr_end,
        prev_start, prev_end,
        curr_start, curr_end,
        athlete_id,
        curr_start, curr_end,
    ))
    pb = _num(pb, ("pb_curr_sec", "pb_prev_sec", "pb_alltime_sec",
                   "pool_length", "swims_curr", "swims_total"))

    ranking = query_df(con_fin(RANKING_SQL, solo_fin),
                       (curr_start, curr_end, athlete_id))
    ranking = _num(ranking, ("pb_sec", "rank_club", "n_club", "pool_length"))

    freq = query_df(con_fin(FREQUENCY_SQL, solo_fin),
                    (athlete_id, curr_start, curr_end))
    freq = _num(freq, ("races", "events"))

    trend = query_df(con_fin(TREND_SQL, solo_fin), (athlete_id,))
    trend = _num(trend, ("time_sec", "pool_length", "fin_score", "season_start_year"))
    if not trend.empty:
        trend["season_label"] = trend["season_start_year"].apply(
            lambda y: season_mod.short_label(int(y)) if pd.notna(y) else "—")

    return dict(meta=meta, pb=pb, ranking=ranking, freq=freq, trend=trend)


# ══════════════════════════════════════════════════════════════════
# Gare e passaggi
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=TTL, show_spinner=False)
def load_races(athlete_id: int, season_year: int,
               solo_fin: bool | None = None) -> pd.DataFrame:
    start, end = season_mod.bounds(season_year)
    df = query_df(con_fin(RACES_SQL, solo_fin), (athlete_id, start, end))
    return _num(df, ("time_sec", "pool_length", "fin_score", "n_split",
                     "athlete_race_id", "comp_id"))


@st.cache_data(ttl=TTL, show_spinner=False)
def load_alltime_pb(athlete_id: int,
                    solo_fin: bool | None = None) -> pd.DataFrame:
    """Personale di sempre per specialita' e vasca, per il badge PB."""
    df = query_df(con_fin(ALLTIME_PB_SQL, solo_fin), (athlete_id,))
    return _num(df, ("pb_alltime_sec", "pool_length"))


@st.cache_data(ttl=TTL, show_spinner=False)
def load_splits(athlete_race_id: int) -> pd.DataFrame:
    df = query_df(SPLITS_SQL, (athlete_race_id,))
    return _num(df, ("seg_sec",))


@st.cache_data(ttl=TTL, show_spinner=False)
def load_splits_by_event(athlete_id: int, stroke: str, distance: str,
                         pool_length: int) -> pd.DataFrame:
    df = query_df(SPLITS_BY_EVENT_SQL, (athlete_id, stroke, distance, int(pool_length)))
    return _num(df, ("time_sec", "seg_sec", "athlete_race_id"))


def split_table(seg_secs: list[float], distance: str | int,
                pool_length: int | None) -> tuple[pd.DataFrame, str | None]:
    """
    Trasforma i tempi di frazione in una tabella leggibile.

    A DB i parziali sono tempi di FRAZIONE (la somma fa il tempo finale) e la
    granularita' e' quasi sempre ogni 50 m, anche in vasca da 25. Qui deduco i
    metri per frazione e restituisco anche un avviso quando i parziali sono
    irregolari o incompleti, invece di etichettare distanze inventate.

    Ritorna (DataFrame, avviso|None).
    """
    seg = [float(s) for s in seg_secs if s is not None]
    if not seg:
        return pd.DataFrame(), None

    n = len(seg)
    try:
        dist_m = int(distance)
    except (TypeError, ValueError):
        dist_m = None

    warn = None
    seg_m = None
    if dist_m and dist_m % n == 0:
        seg_m = dist_m // n
        # un passaggio piu' corto della vasca non ha senso
        if pool_length and seg_m < int(pool_length):
            seg_m, warn = None, "Parziali non allineati alla lunghezza della vasca."
    elif dist_m:
        warn = "Parziali irregolari: le frazioni non dividono la distanza di gara."

    # Frazioni molto sbilanciate = passaggi mancanti (capita nei dati FIN)
    if seg_m and n > 1 and max(seg) > 2.2 * min(seg):
        seg_m, warn = None, ("Parziali incompleti: alcune frazioni sembrano "
                             "accorpate, le distanze non sono affidabili.")

    cum, tot = [], 0.0
    for s in seg:
        tot += s
        cum.append(tot)

    df = pd.DataFrame({
        "frazione": range(1, n + 1),
        "seg_sec": seg,
        "cum_sec": cum,
    })
    df["metri"] = [(i + 1) * seg_m for i in range(n)] if seg_m else [None] * n
    df["etichetta"] = (df["metri"].apply(lambda m: f"{int(m)} m")
                       if seg_m else df["frazione"].apply(lambda i: f"Fraz. {i}"))
    df["delta"] = df["seg_sec"].diff()
    if seg_m:
        df["pace_50"] = df["seg_sec"] * 50.0 / seg_m
    else:
        df["pace_50"] = None
    return df, warn


# ══════════════════════════════════════════════════════════════════
# Confronti e classifiche
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=TTL, show_spinner=False)
def load_compare(athlete_ids: tuple[int, ...], season_year: int,
                 solo_fin: bool | None = None) -> pd.DataFrame:
    if not athlete_ids:
        return pd.DataFrame()
    start, end = season_mod.bounds(season_year)
    df = query_df(con_fin(COMPARE_PB_SQL, solo_fin),
                  (list(athlete_ids), start, end))
    return _num(df, ("pb_sec", "fin_score", "pool_length", "athlete_id"))


@st.cache_data(ttl=TTL, show_spinner=False)
def load_club_ranking(season_year: int,
                      solo_fin: bool | None = None) -> pd.DataFrame:
    """
    Miglior tempo di ogni atleta per specialita', vasca e stagione, con la
    categoria master di QUELLA stagione: un 50 stile del 2019 vale nella
    categoria di allora. La banda (20, 25, 30...) serve al filtro, che deve
    valere per maschi e femmine insieme; 0 e' il giovanile.
    """
    start, end = season_mod.bounds(season_year)
    df = query_df(con_fin(CLUB_RANKING_SQL, solo_fin), (start, end))
    df = _num(df, ("pb_sec", "pool_length", "athlete_id", "birth_year",
                   "stagione"))
    if df.empty:
        return df
    bande, categorie = [], []
    for anno, stagione, sesso in zip(df["birth_year"], df["stagione"], df["sex"]):
        if pd.isna(anno) or pd.isna(stagione):
            bande.append(pd.NA)
            categorie.append("—")
            continue
        banda = season_mod.master_band(int(anno), int(stagione))
        bande.append(banda if banda >= 20 else 0)
        categorie.append(season_mod.master_category(int(anno), int(stagione), sesso))
    df["banda"] = pd.array(bande, dtype="Int64")
    df["categoria"] = categorie
    return df


@st.cache_data(ttl=TTL, show_spinner=False)
def load_fin_leaderboard(season_year: int,
                         solo_fin: bool | None = None) -> pd.DataFrame:
    start, end = season_mod.bounds(season_year)
    df = query_df(con_fin(FIN_LEADERBOARD_SQL, solo_fin), (start, end))
    return _num(df, ("fin_score", "pool_length", "time_sec", "athlete_id"))


# ══════════════════════════════════════════════════════════════════
# Agenda manifestazioni
# ══════════════════════════════════════════════════════════════════

@st.cache_data(ttl=TTL, show_spinner=False)
def load_competition_results(comp_id: int) -> pd.DataFrame:
    """Gare, iscritti e tempi dei nostri in una manifestazione, gia' ordinati.

    Dentro ci sono anche le staffette e gli iscritti senza tempo: l'ordine
    arriva dalla query, qui si convertono solo i numeri.
    """
    df = query_df(COMPETITION_RESULTS_SQL, (int(comp_id),))
    df = _num(df, ("pool_length", "athlete_id", "birth_year", "time_sec",
                   "fin_score", "dist_num", "race_id", "session", "race_order"))
    if "race_date" in df.columns:
        df["race_date"] = pd.to_datetime(df["race_date"], errors="coerce")
    return df


# ══════════════════════════════════════════════════════════════════
# Personali, migliori recenti e primi tempi
# ══════════════════════════════════════════════════════════════════
# Di ogni tempo di una manifestazione si dice se e' il primo in quella gara
# e vasca, un personale o il migliore delle ultime stagioni. Una cosa sola
# per tempo, la piu' forte: un primo tempo e' per forza anche un personale,
# e un personale e' per forza il migliore delle ultime stagioni, quindi
# segnarle tutte sarebbe rumore.

PRIMO, PB, RECENTE = "primo", "pb", "recente"

# Quante stagioni fanno il "recente": quella della manifestazione e le due
# prima. Si contano stagioni e non mesi, vedi season.inizio_stagioni().
STAGIONI_RECENTI = 3


def _centesimi(secondi) -> int | None:
    """Secondi in centesimi interi, o None.

    I confronti si fanno sugli interi e non sui float: un tempo e' fatto di
    centesimi, e due 60.72 arrivati per strade diverse dal database possono
    non essere lo stesso float. E' la stessa scelta del calcolatore.
    """
    if secondi is None:
        return None
    try:
        if pd.isna(secondi):
            return None
    except (TypeError, ValueError):
        pass
    return int(round(float(secondi) * 100))


def _conta(n) -> int:
    """Un conteggio, con None e NaN che valgono zero.

    A database COUNT() non torna mai un nullo, ma un NaN e' "vero" per
    Python (`nan or 0` da' nan) e int(nan) solleva: meglio non dipendere da
    come arriva il numero.
    """
    try:
        return 0 if n is None or pd.isna(n) else int(n)
    except (TypeError, ValueError):
        return 0


def esito_tempo(tempo, best_prima, n_prima, best_recente,
                n_recente) -> str | None:
    """
    Che cosa e' un tempo rispetto allo storico dell'atleta in quella gara e
    vasca: PRIMO, PB, RECENTE o None.

    `best_prima` e `n_prima` sono il miglior tempo e quanti tempi c'erano in
    tutte le manifestazioni precedenti; `best_recente` e `n_recente` lo
    stesso, ma solo nelle ultime STAGIONI_RECENTI stagioni.

    Le regole, nell'ordine in cui si applicano:
      - nessun tempo prima: e' il primo;
      - piu' veloce di tutti i tempi precedenti: personale. Serve un tempo
        strettamente migliore, un pari non e' un miglioramento;
      - piu' veloce di tutti i tempi delle ultime stagioni: miglior tempo
        recente. Vale anche per chi eguaglia il personale, se il personale
        e' piu' vecchio della finestra e nella finestra non c'era di meglio;
      - nelle ultime stagioni non c'era nessun tempo: niente, perche' non
        c'era niente da battere. E' il caso di chi torna su una gara dopo
        anni, ed e' una scelta voluta, non una dimenticanza: il miglior
        tempo recente sarebbe vero alla lettera solo perche' e' l'unico.
    """
    t = _centesimi(tempo)
    if t is None:
        return None
    if not _conta(n_prima):
        return PRIMO
    meglio = _centesimi(best_prima)
    if meglio is not None and t < meglio:
        return PB
    if not _conta(n_recente):
        return None
    meglio_recente = _centesimi(best_recente)
    if meglio_recente is not None and t < meglio_recente:
        return RECENTE
    return None


@st.cache_data(ttl=TTL, show_spinner=False)
def load_primati(comp_id: int, inizio,
                 solo_fin: bool | None = None) -> dict[tuple[int, int], str]:
    """
    (race_id, athlete_id) -> PRIMO, PB o RECENTE, per i tempi di una
    manifestazione che meritano un segno. Chi non ne merita non c'e'.

    `inizio` e' la data di inizio della manifestazione: da li' si ricava la
    finestra delle ultime stagioni. `solo_fin` e' quello del filtro FIN, e
    vale sullo storico come in Scheda atleta, cosi' il personale di qui e
    quello della scheda dicono sempre la stessa cosa.

    Stesso TTL dei risultati, apposta: le due letture si riempiono insieme
    e si svuotano insieme quando `crud` scrive un tempo, quindi non capita
    di vedere un tempo senza il suo segno o un segno senza il suo tempo.
    """
    da = season_mod.inizio_stagioni(pd.Timestamp(inizio).date(),
                                    STAGIONI_RECENTI)
    df = query_df(con_fin(COMPETITION_HISTORY_SQL, solo_fin),
                  (int(comp_id), da, da))
    if df.empty:
        return {}
    df = _num(df, ("race_id", "athlete_id", "time_sec", "best_prima",
                   "n_prima", "best_recente", "n_recente"))
    fuori: dict[tuple[int, int], str] = {}
    for r in df.to_dict("records"):
        esito = esito_tempo(r["time_sec"], r["best_prima"], r["n_prima"],
                            r["best_recente"], r["n_recente"])
        if esito:
            fuori[(int(r["race_id"]), int(r["athlete_id"]))] = esito
    return fuori


@st.cache_data(ttl=TTL_AGENDA, show_spinner=False)
def load_agenda(season_year: int) -> pd.DataFrame:
    """Manifestazioni del periodo, con quante gare e atleti nostri c'erano.

    TTL corto, non quello di tutti gli altri: vedi TTL_AGENDA in cima.
    Le manifestazioni disattivate non ci sono gia' a monte, se le toglie
    la WHERE di AGENDA_SQL; quello che si accorcia qui e' il tempo in cui
    una riga appena tolta resta a video.
    """
    start, end = season_mod.bounds(season_year)
    df = query_df(AGENDA_SQL, (start, end))
    return _num(df, ("comp_id", "nostre_gare", "nostri_atleti"))


@st.cache_data(ttl=TTL_AGENDA, show_spinner=False)
def load_mie_manifestazioni(athlete_id: int) -> dict[int, int]:
    """comp_id -> quante righe ha l'atleta in quella manifestazione,
    iscrizioni e tempi insieme. TTL dell'Agenda: dopo un Salva la cache la
    svuota comunque crud."""
    df = query_df(MY_COMPETITIONS_SQL, (int(athlete_id),))
    if df.empty:
        return {}
    return {int(r["comp_id"]): int(r["mie_gare"] or 0)
            for r in df.to_dict("records")}


@st.cache_data(ttl=TTL, show_spinner=False)
def load_compleanni() -> pd.DataFrame:
    """Membri attivi con la data di nascita, per gli auguri in Agenda.

    Torna tutti, non solo i festeggiati di oggi: cosi' la cache non deve
    sapere che giorno e', e a mezzanotte gli auguri cambiano da soli.
    """
    df = query_df(COMPLEANNI_SQL)
    if "birth_date" in df.columns:
        df["birth_date"] = pd.to_datetime(df["birth_date"], errors="coerce")
    return _num(df, ("athlete_id",))


def scadenza_certificato(athlete_id: int):
    """Scadenza del certificato medico di un atleta, o None.

    Niente cache: e' un dato che l'amministratore cambia e che l'atleta
    deve vedere aggiornato subito, ed e' una riga sola.
    """
    df = query_df(ATHLETE_CERTIFICATE_SQL, (int(athlete_id),))
    if df.empty:
        return None
    v = df.iloc[0]["scadenza"]
    return None if v is None or pd.isna(v) else pd.to_datetime(v).date()


# ══════════════════════════════════════════════════════════════════
# Registro accessi
# ══════════════════════════════════════════════════════════════════
# Niente cache qui: il registro lo guarda solo l'amministratore, e quando
# lo guarda vuole vedere l'ultimo accesso, non quello di un'ora fa.

def load_access_log(limite: int = 500) -> pd.DataFrame:
    return query_df(ACCESS_LOG_SQL, (int(limite),))


def access_log_stats() -> dict:
    df = query_df(ACCESS_LOG_STATS_SQL)
    return df.iloc[0].to_dict() if not df.empty else {}


# ══════════════════════════════════════════════════════════════════
# Circuito Aquasport
# ══════════════════════════════════════════════════════════════════
# Le righe cambiano solo quando l'amministratore carica una giornata, e la
# pagina di caricamento svuota il cache: l'ora di TTL non si vede mai.
# L'eccezione e' la domanda "la tabella c'e'?", che ha il TTL corto: la
# migrazione si lancia a mano e la sezione deve accorgersene da sola.

COLONNE_AQUASPORT = [
    "id", "competition_id", "riga", "gara", "fase", "sesso", "is_relay",
    "posizione_ufficiale", "atleta", "anno", "categoria", "societa",
    "tempo_sec", "esito", "pos_assoluta", "punti_assoluta", "pos_categoria",
    "punti_categoria", "athlete_id", "nome_anagrafica", "fin_code",
]


@st.cache_data(ttl=60, show_spinner=False)
def aquasport_pronta() -> bool:
    """La tabella aquasport_risultati esiste? Lo dice il catalogo."""
    return not query_df(AQUASPORT_TABELLA_SQL).empty


@st.cache_data(ttl=TTL, show_spinner=False)
def load_aquasport_giornate() -> pd.DataFrame:
    """Tutte le giornate del circuito, di tutte le stagioni, con quante
    righe ha ognuna a database e la stagione a cui appartiene."""
    caricate = (query_df(AQUASPORT_CARICATE_SQL) if aquasport_pronta()
                else pd.DataFrame())
    if caricate.empty:
        caricate = pd.DataFrame(columns=["comp_id", "righe", "caricata_utc"])
    caricate = _num(caricate, ("comp_id", "righe"))
    ids = [int(c) for c in caricate["comp_id"].dropna()]
    df = query_df(AQUASPORT_GIORNATE_SQL, (aquasport.NOME_GIORNATA, ids))
    if df.empty:
        return pd.DataFrame(columns=["comp_id", "start_date", "end_date",
                                     "nome", "website_link", "pdf_link",
                                     "vasca", "righe", "caricata_utc",
                                     "stagione"])
    df = _num(df, ("comp_id", "vasca"))
    df = df.merge(caricate, on="comp_id", how="left")
    df["righe"] = pd.to_numeric(df["righe"], errors="coerce").fillna(0).astype(int)
    df["start_date"] = pd.to_datetime(df["start_date"])
    df["stagione"] = df["start_date"].map(aquasport.stagione)
    return df


@st.cache_data(ttl=TTL, show_spinner=False)
def load_aquasport_risultati(comp_ids: tuple[int, ...]) -> pd.DataFrame:
    """Le partenze delle giornate indicate, gia' coi tipi giusti."""
    if not comp_ids or not aquasport_pronta():
        return pd.DataFrame(columns=COLONNE_AQUASPORT)
    df = query_df(AQUASPORT_RISULTATI_SQL, ([int(c) for c in comp_ids],))
    if df.empty:
        return pd.DataFrame(columns=COLONNE_AQUASPORT)
    df = _num(df, ("id", "competition_id", "riga", "posizione_ufficiale",
                   "anno", "tempo_sec", "pos_assoluta", "punti_assoluta",
                   "pos_categoria", "punti_categoria", "athlete_id",
                   "fin_code"))
    df["is_relay"] = df["is_relay"].fillna(False).astype(bool)
    return df


@st.cache_data(ttl=TTL, show_spinner=False)
def load_club() -> str | None:
    """Il nome della nostra societa' in anagrafica (vedi AQUASPORT_CLUB_SQL)."""
    df = query_df(AQUASPORT_CLUB_SQL)
    return None if df.empty else str(df.iloc[0]["name"]).strip()
