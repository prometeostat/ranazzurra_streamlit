"""
queries.py — SQL parametrizzato.

Tutte le query prendono i confini di stagione come parametri: niente piu'
date hardcoded, la stagione si sceglie a runtime (vedi season.py).

Convenzioni del DB da tenere a mente:
  - athletes.last_name ha spazi in coda su meta' anagrafica -> btrim() ovunque
  - split_times contiene TEMPI DI FRAZIONE, non cumulati (verificato: la somma
    coincide col final_time nel 98% delle gare). L'ordine e' quello di id.
  - athlete_races non ha la posizione in gara e il DB contiene solo i nostri
    tesserati: le classifiche sono interne alla squadra, il confronto con gli
    avversari passa dal punteggio FIN.
  - competitions.is_fin distingue le manifestazioni ufficiali FIN dal resto
    (circuito Aquasport, traversate, gare sociali): vedi con_fin() qui sotto.
"""


# ══════════════════════════════════════════════════════════════════
# Filtro gare ufficiali
# ══════════════════════════════════════════════════════════════════

def con_fin(sql: str, solo_fin: bool | None = None) -> str:
    """Accende il filtro sulle manifestazioni ufficiali dentro una query.

    Le query che portano tempi hanno il marcatore /*FIN*/ attaccato alla JOIN
    su competitions; qui dentro diventa una condizione vera. Il valore non
    arriva come parametro perche' e' un booleano scelto da noi fra tre casi
    (None = tutte, True = solo FIN, False = solo non FIN): se fosse un %s
    andrebbe infilato nell'ordine giusto in dieci query diverse, che e' il
    modo migliore per sbagliare. Niente di quello che scrive l'utente finisce
    in questa stringa.

    Il filtro va messo nella SQL e non applicato dopo sul DataFrame: molte
    query tengono gia' solo la riga migliore per atleta (DISTINCT ON, MIN),
    quindi scartare le righe a valle lascerebbe un buco invece del miglior
    tempo utile.
    """
    if solo_fin is None:
        return sql
    return sql.replace("/*FIN*/",
                       "AND co.is_fin = " + ("TRUE" if solo_fin else "FALSE"))


def senza_federnuoto(sql: str) -> str:
    """
    Toglie `competitions.id_federnuoto` dalla query, lasciando la colonna
    vuota.

    Serve nella finestra fra il push e la migrazione. Il deploy su Community
    Cloud parte da un `git push`, l'`ALTER TABLE` lo si lancia a mano, e fra
    i due c'e' un buco: in quel buco una query che nomina una colonna che
    non esiste non restituisce un valore nullo, fallisce tutta. Siccome
    `elenco_manifestazioni()` la usano l'Anagrafica manifestazioni,
    Iscrizioni gare e Inserisci tempi, cadrebbero tre pagine che con l'ID
    FederNuoto non c'entrano niente. E' gia' successo con i preferiti.

    Qui la colonna diventa un NULL e tutto il resto continua a funzionare:
    il codice non si vede e non si puo' scrivere, che e' esattamente quello
    che e' vero finche' la colonna non c'e'.
    """
    return sql.replace("co.id_federnuoto /*FEDERNUOTO*/", "NULL::varchar")


# Esiste la colonna? Una domanda sola, che si fa al catalogo e non alla
# tabella: non tocca i dati e non si porta dietro un errore da intercettare.
COLONNA_FEDERNUOTO_SQL = """
SELECT 1
FROM information_schema.columns
WHERE table_schema = 'public'
  AND table_name   = 'competitions'
  AND column_name  = 'id_federnuoto'
"""


# ══════════════════════════════════════════════════════════════════
# Ordine di programma
# ══════════════════════════════════════════════════════════════════
# Le gare di una manifestazione si susseguono per giornata e per fascia
# oraria: races.race_date dice il giorno, races.session la fascia (1 mattino,
# 2 pomeriggio, 3 sera) e races.race_order il numero di programma dentro la
# fascia. Tutte e tre sono nullable e sulle 2.964 gare dello storico sono
# vuote: NULLS LAST le manda in fondo, dove le query ricadono sull'ordine di
# sempre (staffette dopo, stile, distanza, vasca, nome). Il frammento sta
# qui una volta sola perche' lo usano la pagina gare, le iscrizioni e i
# risultati di manifestazione, e devono ordinare tutte allo stesso modo.
# Richiede l'alias r su races.
ORDINE_PROGRAMMA = ("r.race_date NULLS LAST, r.session NULLS LAST, "
                    "r.race_order NULLS LAST")

# Etichette delle fasce, per le query che le mostrano gia' pronte.
SESSIONE_LABEL = """
    CASE r.session WHEN 1 THEN 'Mattino' WHEN 2 THEN 'Pomeriggio'
                   WHEN 3 THEN 'Sera' END
"""


# ══════════════════════════════════════════════════════════════════
# Finestra delle iscrizioni
# ══════════════════════════════════════════════════════════════════
# Una regola sola, scritta qui una volta: l'atleta scrive dai GIORNI_ANTICIPO
# giorni prima dell'apertura ufficiale fino al giorno PRIMA della chiusura,
# estremi compresi. L'ultimo giorno resta alla squadra per portare le adesioni
# sul portale federale, quindi dal giorno di `close_registration_date` in poi
# non si iscrive e non si modifica piu' niente: si guarda.
# Vale per tutte e tre le porte (Iscriviti, Modifica, il bottone in Agenda) e
# per il controllo lato server, che e' la stessa condizione riletta prima di
# scrivere. I numeri stanno anche in `crud.GIORNI_ANTICIPO` e
# `crud.GIORNI_CODA`, che li usano per i messaggi: cambiandoli qui vanno
# cambiati anche la'.
# Richiede l'alias co su competitions.
FINESTRA_APERTA = """
    (co.open_registration_date IS NOT NULL
     AND co.close_registration_date IS NOT NULL
     AND CURRENT_DATE BETWEEN (co.open_registration_date - INTERVAL '30 days')
                          AND (co.close_registration_date - INTERVAL '1 day'))
"""

# Primo e ultimo giorno in cui l'atleta puo' scrivere, per i messaggi a video.
PRIMO_GIORNO = "(co.open_registration_date - INTERVAL '30 days')::date"
ULTIMO_GIORNO = "(co.close_registration_date - INTERVAL '1 day')::date"


# ══════════════════════════════════════════════════════════════════
# Anagrafica
# ══════════════════════════════════════════════════════════════════

# %s: season_end_year, season_start, season_end
ATHLETES_SQL = """
SELECT
    a.id                                        AS athlete_id,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
    btrim(a.first_name)                         AS first_name,
    btrim(a.last_name)                          AS last_name,
    EXTRACT(YEAR FROM AGE(a.birth_date))::int   AS age,
    EXTRACT(YEAR FROM a.birth_date)::int        AS birth_year,
    CASE WHEN a.sex THEN 'M' ELSE 'F' END       AS sex,
    (%s - EXTRACT(YEAR FROM a.birth_date)::int) / 5 * 5 AS master_cat,
    a.fin_code,
    btrim(co_s.name)                            AS team
FROM athletes a
LEFT JOIN companies co_s ON co_s.id = a.company_id AND co_s.is_deleted = FALSE
WHERE a.is_deleted = FALSE
  AND a.is_athlete = TRUE
  AND EXISTS (
    SELECT 1 FROM athlete_races ar
    JOIN races r        ON r.id  = ar.race_id        AND r.is_deleted  = FALSE
    JOIN competitions c ON c.id  = r.competition_id  AND c.is_deleted  = FALSE
    JOIN race_events re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
    WHERE ar.athlete_id  = a.id
      AND ar.is_deleted  = FALSE
      AND ar.final_time IS NOT NULL
      AND re.is_relay    = FALSE
      AND c.start_date BETWEEN %s AND %s
  )
ORDER BY btrim(a.last_name), btrim(a.first_name)
"""

# Tutti gli atleti in anagrafica, anche senza gare in stagione.
# %s: season_end_year
ALL_ATHLETES_SQL = """
SELECT
    a.id                                        AS athlete_id,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
    btrim(a.first_name)                         AS first_name,
    btrim(a.last_name)                          AS last_name,
    EXTRACT(YEAR FROM AGE(a.birth_date))::int   AS age,
    EXTRACT(YEAR FROM a.birth_date)::int        AS birth_year,
    CASE WHEN a.sex THEN 'M' ELSE 'F' END       AS sex,
    (%s - EXTRACT(YEAR FROM a.birth_date)::int) / 5 * 5 AS master_cat,
    a.fin_code,
    btrim(co_s.name)                            AS team,
    a.is_deleted,
    a.is_staff
FROM athletes a
LEFT JOIN companies co_s ON co_s.id = a.company_id AND co_s.is_deleted = FALSE
WHERE a.is_athlete = TRUE
ORDER BY btrim(a.last_name), btrim(a.first_name)
"""

# Scadenza del certificato medico di UN atleta, per il Profilo. Query
# mirata invece di una colonna in piu' negli elenchi: chi guarda il proprio
# profilo legge dal database solo la propria riga.
# %s: athlete_id
ATHLETE_CERTIFICATE_SQL = """
SELECT a.medical_certificate_expiry AS scadenza
FROM athletes a
WHERE a.id = %s
"""

# Verifica credenziali: codice FIN + data di nascita.
# %s: fin_code, birth_date
AUTH_BY_FIN_SQL = """
SELECT
    a.id                                        AS athlete_id,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
    a.fin_code,
    a.is_deleted
FROM athletes a
WHERE a.fin_code = %s
  AND a.birth_date = %s
LIMIT 1
"""

# Mapping email -> atleta, per il login OIDC.
# %s: email (minuscola)
AUTH_BY_EMAIL_SQL = """
SELECT
    a.id                                        AS athlete_id,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
    a.fin_code
FROM athletes a
WHERE lower(btrim(a.email)) = %s
  AND a.is_deleted = FALSE
LIMIT 1
"""

# ══════════════════════════════════════════════════════════════════
# Scheda atleta
# ══════════════════════════════════════════════════════════════════

# %s: athlete_id, season_start, season_end
SEASON_META_SQL = """
SELECT
    COUNT(ar.id)                                 AS total_races,
    COUNT(DISTINCT r.competition_id)             AS total_competitions,
    COUNT(DISTINCT re.id)                        AS distinct_events,
    MAX(co.start_date)                           AS last_competition,
    AVG(ar.fin_score)::float                     AS avg_fin_score,
    MAX(ar.fin_score)                            AS best_fin_score
FROM athlete_races ar
JOIN races        r  ON r.id  = ar.race_id       AND r.is_deleted = FALSE
JOIN competitions co ON co.id = r.competition_id  AND co.is_deleted = FALSE /*FIN*/
JOIN race_events  re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
WHERE ar.athlete_id  = %s
  AND ar.is_deleted  = FALSE
  AND ar.final_time IS NOT NULL
  AND re.is_relay    = FALSE
  AND co.start_date BETWEEN %s AND %s
"""

# %s: curr_start, curr_end, prev_start, prev_end, curr_start, curr_end,
#     athlete_id, curr_start, curr_end
PB_SQL = """
SELECT
    s.name                                                  AS stroke,
    d.type                                                  AS distance,
    r.pool_length,
    s.name || ' ' || d.type || 'm'                          AS event_label,

    MIN(CASE WHEN co.start_date BETWEEN %s AND %s
             THEN EXTRACT(EPOCH FROM ar.final_time) END)::float  AS pb_curr_sec,

    MIN(CASE WHEN co.start_date BETWEEN %s AND %s
             THEN EXTRACT(EPOCH FROM ar.final_time) END)::float  AS pb_prev_sec,

    MIN(EXTRACT(EPOCH FROM ar.final_time))::float            AS pb_alltime_sec,

    COUNT(CASE WHEN co.start_date BETWEEN %s AND %s
               THEN ar.id END)                               AS swims_curr,

    COUNT(ar.id)                                             AS swims_total
FROM athlete_races ar
JOIN races        r  ON r.id  = ar.race_id       AND r.is_deleted = FALSE
JOIN competitions co ON co.id = r.competition_id  AND co.is_deleted = FALSE /*FIN*/
JOIN race_events  re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
JOIN strokes      s  ON s.id  = re.stroke_id      AND s.is_deleted  = FALSE
JOIN distances    d  ON d.id  = re.distance_id    AND d.is_deleted  = FALSE
WHERE ar.athlete_id  = %s
  AND ar.is_deleted  = FALSE
  AND ar.final_time IS NOT NULL
  AND re.is_relay    = FALSE
GROUP BY s.name, d.type, r.pool_length
HAVING MIN(CASE WHEN co.start_date BETWEEN %s AND %s
                THEN EXTRACT(EPOCH FROM ar.final_time) END) IS NOT NULL
ORDER BY s.name, CAST(d.type AS int), r.pool_length
"""

# %s: season_start, season_end, athlete_id
RANKING_SQL = """
WITH ranked AS (
    SELECT
        a.id                                          AS athlete_id,
        btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
        CASE WHEN a.sex THEN 'M' ELSE 'F' END        AS sex,
        s.name                                        AS stroke,
        d.type                                        AS distance,
        r.pool_length,
        MIN(EXTRACT(EPOCH FROM ar.final_time))::float AS pb_sec,
        TO_CHAR(MIN(ar.final_time), 'MI:SS.MS')       AS pb_fmt,
        RANK() OVER (
            PARTITION BY a.sex, s.name, d.type, r.pool_length
            ORDER BY MIN(EXTRACT(EPOCH FROM ar.final_time))
        )                                             AS rank_club,
        COUNT(*) OVER (
            PARTITION BY a.sex, s.name, d.type, r.pool_length
        )                                             AS n_club
    FROM athletes a
    JOIN athlete_races ar ON ar.athlete_id = a.id       AND ar.is_deleted = FALSE
    JOIN races         r  ON r.id = ar.race_id          AND r.is_deleted  = FALSE
    JOIN competitions  co ON co.id = r.competition_id   AND co.is_deleted = FALSE /*FIN*/
    JOIN race_events   re ON re.id = r.race_event_id    AND re.is_deleted = FALSE
    JOIN strokes       s  ON s.id  = re.stroke_id       AND s.is_deleted  = FALSE
    JOIN distances     d  ON d.id  = re.distance_id     AND d.is_deleted  = FALSE
    WHERE a.is_deleted   = FALSE
      AND ar.is_deleted  = FALSE
      AND ar.final_time IS NOT NULL
      AND re.is_relay    = FALSE
      AND co.start_date BETWEEN %s AND %s
    GROUP BY a.id, a.last_name, a.first_name, a.sex,
             s.name, d.type, r.pool_length
)
SELECT * FROM ranked
WHERE athlete_id = %s
ORDER BY stroke, CAST(distance AS int), pool_length
"""

# %s: athlete_id, season_start, season_end
FREQUENCY_SQL = """
SELECT
    co.start_date                           AS comp_date,
    co.id                                   AS comp_id,
    COUNT(ar.id)                            AS races,
    COUNT(DISTINCT re.id)                   AS events,
    STRING_AGG(DISTINCT s.name, ', '
               ORDER BY s.name)             AS strokes_swum
FROM athlete_races ar
JOIN races        r  ON r.id  = ar.race_id       AND r.is_deleted = FALSE
JOIN competitions co ON co.id = r.competition_id  AND co.is_deleted = FALSE /*FIN*/
JOIN race_events  re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
JOIN strokes      s  ON s.id  = re.stroke_id      AND s.is_deleted  = FALSE
WHERE ar.athlete_id  = %s
  AND ar.is_deleted  = FALSE
  AND ar.final_time IS NOT NULL
  AND re.is_relay    = FALSE
  AND co.start_date BETWEEN %s AND %s
GROUP BY co.start_date, co.id
ORDER BY co.start_date
"""

# Trend completo, tutte le stagioni. %s: athlete_id
TREND_SQL = """
SELECT
    co.start_date                            AS comp_date,
    s.name || ' ' || d.type || 'm'           AS event_label,
    r.pool_length,
    EXTRACT(EPOCH FROM ar.final_time)::float AS time_sec,
    TO_CHAR(ar.final_time, 'MI:SS.MS')       AS time_fmt,
    ar.fin_score,
    CASE WHEN EXTRACT(MONTH FROM co.start_date) >= 9
         THEN EXTRACT(YEAR FROM co.start_date)::int
         ELSE EXTRACT(YEAR FROM co.start_date)::int - 1
    END                                      AS season_start_year
FROM athlete_races ar
JOIN races        r  ON r.id  = ar.race_id       AND r.is_deleted = FALSE
JOIN competitions co ON co.id = r.competition_id  AND co.is_deleted = FALSE /*FIN*/
JOIN race_events  re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
JOIN strokes      s  ON s.id  = re.stroke_id      AND s.is_deleted  = FALSE
JOIN distances    d  ON d.id  = re.distance_id    AND d.is_deleted  = FALSE
WHERE ar.athlete_id  = %s
  AND ar.is_deleted  = FALSE
  AND ar.final_time IS NOT NULL
  AND re.is_relay    = FALSE
ORDER BY event_label, r.pool_length, co.start_date
"""

# ══════════════════════════════════════════════════════════════════
# Gare e passaggi
# ══════════════════════════════════════════════════════════════════

# Elenco gare di un atleta in stagione. %s: athlete_id, season_start, season_end
RACES_SQL = """
SELECT
    ar.id                                    AS athlete_race_id,
    co.id                                    AS comp_id,
    co.start_date                            AS comp_date,
    co.type                                  AS comp_type,
    co.website_link,
    co.timing,
    co.is_fin,
    s.name                                   AS stroke,
    d.type                                   AS distance,
    r.pool_length,
    s.name || ' ' || d.type || 'm'           AS event_label,
    EXTRACT(EPOCH FROM ar.final_time)::float AS time_sec,
    ar.fin_score,
    ar."group"                               AS category,
    (SELECT COUNT(*) FROM split_times st
      WHERE st.athlete_race_id = ar.id AND st.is_deleted = FALSE) AS n_split
FROM athlete_races ar
JOIN races        r  ON r.id  = ar.race_id       AND r.is_deleted = FALSE
JOIN competitions co ON co.id = r.competition_id  AND co.is_deleted = FALSE /*FIN*/
JOIN race_events  re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
JOIN strokes      s  ON s.id  = re.stroke_id      AND s.is_deleted  = FALSE
JOIN distances    d  ON d.id  = re.distance_id    AND d.is_deleted  = FALSE
WHERE ar.athlete_id  = %s
  AND ar.is_deleted  = FALSE
  AND ar.final_time IS NOT NULL
  AND re.is_relay    = FALSE
  AND co.start_date BETWEEN %s AND %s
ORDER BY co.start_date DESC, s.name, CAST(d.type AS int)
"""

# Parziali di una gara. %s: athlete_race_id
SPLITS_SQL = """
SELECT
    st.id,
    EXTRACT(EPOCH FROM st."time")::float AS seg_sec
FROM split_times st
WHERE st.athlete_race_id = %s
  AND st.is_deleted = FALSE
ORDER BY st.id
"""

# Tutte le gare con parziali di un atleta su una specialita', per confrontare
# le curve dei passaggi. %s: athlete_id, stroke, distance, pool_length
SPLITS_BY_EVENT_SQL = """
SELECT
    ar.id                                    AS athlete_race_id,
    co.start_date                            AS comp_date,
    EXTRACT(EPOCH FROM ar.final_time)::float AS time_sec,
    st.id                                    AS split_id,
    EXTRACT(EPOCH FROM st."time")::float     AS seg_sec
FROM athlete_races ar
JOIN races        r  ON r.id  = ar.race_id       AND r.is_deleted = FALSE
JOIN competitions co ON co.id = r.competition_id  AND co.is_deleted = FALSE
JOIN race_events  re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
JOIN strokes      s  ON s.id  = re.stroke_id      AND s.is_deleted  = FALSE
JOIN distances    d  ON d.id  = re.distance_id    AND d.is_deleted  = FALSE
JOIN split_times  st ON st.athlete_race_id = ar.id AND st.is_deleted = FALSE
WHERE ar.athlete_id  = %s
  AND ar.is_deleted  = FALSE
  AND ar.final_time IS NOT NULL
  AND s.name = %s
  AND d.type = %s
  AND r.pool_length = %s
ORDER BY co.start_date, st.id
"""

# Personali di sempre per specialita'. %s: athlete_id
ALLTIME_PB_SQL = """
SELECT
    s.name                                        AS stroke,
    d.type                                        AS distance,
    r.pool_length,
    MIN(EXTRACT(EPOCH FROM ar.final_time))::float AS pb_alltime_sec,
    MIN(co.start_date)                            AS prima_gara
FROM athlete_races ar
JOIN races        r  ON r.id  = ar.race_id       AND r.is_deleted = FALSE
JOIN competitions co ON co.id = r.competition_id  AND co.is_deleted = FALSE /*FIN*/
JOIN race_events  re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
JOIN strokes      s  ON s.id  = re.stroke_id      AND s.is_deleted  = FALSE
JOIN distances    d  ON d.id  = re.distance_id    AND d.is_deleted  = FALSE
WHERE ar.athlete_id  = %s
  AND ar.is_deleted  = FALSE
  AND ar.final_time IS NOT NULL
  AND re.is_relay    = FALSE
GROUP BY s.name, d.type, r.pool_length
"""

# ══════════════════════════════════════════════════════════════════
# Confronto e classifiche di squadra
# ══════════════════════════════════════════════════════════════════

# Personali di piu' atleti nello stesso intervallo, con la gara in cui sono
# stati fatti: serve alla pagina Confronta, che sotto al tempo scrive data,
# punteggio FIN e manifestazione. DISTINCT ON tiene la riga piu' veloce di
# ogni atleta/specialita'/vasca; a parita' di tempo vince la piu' vecchia,
# come per il badge PB della scheda.
# %s: lista athlete_id, season_start, season_end
COMPARE_PB_SQL = """
SELECT * FROM (
    SELECT DISTINCT ON (a.id, s.name, d.type, r.pool_length)
        a.id                                          AS athlete_id,
        btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
        CASE WHEN a.sex THEN 'M' ELSE 'F' END         AS sex,
        s.name                                        AS stroke,
        d.type                                        AS distance,
        r.pool_length,
        s.name || ' ' || d.type || 'm'                AS event_label,
        EXTRACT(EPOCH FROM ar.final_time)::float      AS pb_sec,
        ar.fin_score                                  AS fin_score,
        co.start_date                                 AS comp_date,
        co."type"                                     AS comp_name,
        co.is_fin,
        co.pdf_link,
        co.website_link
    FROM athletes a
    JOIN athlete_races ar ON ar.athlete_id = a.id      AND ar.is_deleted = FALSE
    JOIN races         r  ON r.id = ar.race_id         AND r.is_deleted  = FALSE
    JOIN competitions  co ON co.id = r.competition_id  AND co.is_deleted = FALSE /*FIN*/
    JOIN race_events   re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
    JOIN strokes       s  ON s.id  = re.stroke_id      AND s.is_deleted  = FALSE
    JOIN distances     d  ON d.id  = re.distance_id    AND d.is_deleted  = FALSE
    WHERE a.id = ANY(%s)
      AND ar.is_deleted  = FALSE
      AND ar.final_time IS NOT NULL
      AND re.is_relay    = FALSE
      AND co.start_date BETWEEN %s AND %s
    ORDER BY a.id, s.name, d.type, r.pool_length,
             EXTRACT(EPOCH FROM ar.final_time), co.start_date
) t
ORDER BY stroke, CAST(distance AS int), pool_length, pb_sec
"""

# Classifica di squadra: il miglior tempo di ogni atleta per specialita',
# vasca E STAGIONE. Ci sono dentro anche gli atleti non piu' attivi: il
# tempo resta un tempo della squadra, e chi ha smesso non sparisce dagli
# archivi. Nessun rischio di doppioni, in anagrafica non ci sono omonimi
# fra attivi e disattivati.
# La stagione serve perche' la categoria master cambia di anno in anno: un tempo del 2019 vale nella categoria di allora, non in
# quella di oggi. Chi filtra per categoria deve poter partire dalla riga
# giusta, e il filtro "tutte" si limita a prendere il minimo su tutte.
# La stagione si ricava dalla data: da settembre in poi e' quella che apre.
# %s: season_start, season_end
CLUB_RANKING_SQL = """
SELECT * FROM (
    SELECT DISTINCT ON (a.id, s.name, d.type, r.pool_length,
                        (CASE WHEN EXTRACT(MONTH FROM co.start_date) >= 9
                              THEN EXTRACT(YEAR FROM co.start_date)
                              ELSE EXTRACT(YEAR FROM co.start_date) - 1 END))
        a.id                                          AS athlete_id,
        btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
        CASE WHEN a.sex THEN 'M' ELSE 'F' END         AS sex,
        EXTRACT(YEAR FROM a.birth_date)::int          AS birth_year,
        s.name                                        AS stroke,
        d.type                                        AS distance,
        r.pool_length,
        s.name || ' ' || d.type || 'm'                AS event_label,
        (CASE WHEN EXTRACT(MONTH FROM co.start_date) >= 9
              THEN EXTRACT(YEAR FROM co.start_date)
              ELSE EXTRACT(YEAR FROM co.start_date) - 1 END)::int AS stagione,
        EXTRACT(EPOCH FROM ar.final_time)::float      AS pb_sec,
        co.start_date                                 AS comp_date,
        co."type"                                     AS comp_name,
        co.pdf_link,
        co.website_link,
        a.is_deleted                                  AS atleta_inattivo
    FROM athletes a
    JOIN athlete_races ar ON ar.athlete_id = a.id      AND ar.is_deleted = FALSE
    JOIN races         r  ON r.id = ar.race_id         AND r.is_deleted  = FALSE
    JOIN competitions  co ON co.id = r.competition_id  AND co.is_deleted = FALSE /*FIN*/
    JOIN race_events   re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
    JOIN strokes       s  ON s.id  = re.stroke_id      AND s.is_deleted  = FALSE
    JOIN distances     d  ON d.id  = re.distance_id    AND d.is_deleted  = FALSE
    WHERE ar.is_deleted  = FALSE
      AND ar.final_time IS NOT NULL
      AND re.is_relay    = FALSE
      AND co.start_date BETWEEN %s AND %s
    ORDER BY a.id, s.name, d.type, r.pool_length,
             (CASE WHEN EXTRACT(MONTH FROM co.start_date) >= 9
                   THEN EXTRACT(YEAR FROM co.start_date)
                   ELSE EXTRACT(YEAR FROM co.start_date) - 1 END),
             EXTRACT(EPOCH FROM ar.final_time), co.start_date
) t
ORDER BY stroke, CAST(distance AS int), pool_length, pb_sec
"""

# Punteggi FIN migliori della squadra in stagione.
# %s: season_start, season_end
FIN_LEADERBOARD_SQL = """
SELECT
    a.id                                          AS athlete_id,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
    CASE WHEN a.sex THEN 'M' ELSE 'F' END         AS sex,
    s.name || ' ' || d.type || 'm'                AS event_label,
    r.pool_length,
    ar.fin_score,
    co.start_date                                 AS comp_date,
    EXTRACT(EPOCH FROM ar.final_time)::float      AS time_sec
FROM athletes a
JOIN athlete_races ar ON ar.athlete_id = a.id      AND ar.is_deleted = FALSE
JOIN races         r  ON r.id = ar.race_id         AND r.is_deleted  = FALSE
JOIN competitions  co ON co.id = r.competition_id  AND co.is_deleted = FALSE /*FIN*/
JOIN race_events   re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
JOIN strokes       s  ON s.id  = re.stroke_id      AND s.is_deleted  = FALSE
JOIN distances     d  ON d.id  = re.distance_id    AND d.is_deleted  = FALSE
WHERE a.is_deleted   = FALSE
  AND ar.is_deleted  = FALSE
  AND ar.fin_score IS NOT NULL
  AND re.is_relay    = FALSE
  AND co.start_date BETWEEN %s AND %s
ORDER BY ar.fin_score DESC
"""

# Stagioni disponibili a DB, per popolare il selettore.
SEASONS_SQL = """
SELECT DISTINCT
    CASE WHEN EXTRACT(MONTH FROM co.start_date) >= 9
         THEN EXTRACT(YEAR FROM co.start_date)::int
         ELSE EXTRACT(YEAR FROM co.start_date)::int - 1
    END AS season_start_year,
    COUNT(*) AS races
FROM athlete_races ar
JOIN races        r  ON r.id  = ar.race_id       AND r.is_deleted = FALSE
JOIN competitions co ON co.id = r.competition_id  AND co.is_deleted = FALSE
WHERE ar.is_deleted = FALSE
  AND ar.final_time IS NOT NULL
GROUP BY 1
ORDER BY 1 DESC
"""

# ══════════════════════════════════════════════════════════════════
# Anagrafica atleti (CRUD)
# ══════════════════════════════════════════════════════════════════
# Note sullo schema, verificate sul DB:
#   - creation_user_id e' NOT NULL con FK su users: gli inserimenti usano
#     l'utente tecnico (1 = system, 2 = devsupport), configurabile nei secrets
#   - sex e' un bool NOT NULL: TRUE = maschile
#   - is_deleted NON si cancella mai fisicamente, e' il flag "Attivo" al
#     contrario: TRUE significa atleta inattivo
#   - fin_code non ha vincolo di unicita' a DB, il controllo lo fa l'app

ATHLETES_ADMIN_SQL = """
SELECT
    a.id                        AS athlete_id,
    a.fin_code,
    btrim(a.first_name)         AS first_name,
    btrim(a.last_name)          AS last_name,
    a.sex,
    a.birth_date,
    a.email,
    a.is_deleted,
    a.is_athlete,
    a.is_staff,
    a.medical_certificate_expiry AS certificato,
    a.company_id,
    btrim(co_s.name)            AS team,
    (SELECT COUNT(*) FROM athlete_races ar
      WHERE ar.athlete_id = a.id AND ar.is_deleted = FALSE) AS n_gare
FROM athletes a
LEFT JOIN companies co_s ON co_s.id = a.company_id AND co_s.is_deleted = FALSE
ORDER BY btrim(a.last_name), btrim(a.first_name)
"""

# %s: fin_code, first_name, last_name, sex, birth_date, email, company_id,
#     user_id, is_athlete, is_staff, is_deleted, certificato
ATHLETE_INSERT_SQL = """
INSERT INTO athletes
    (fin_code, first_name, last_name, sex, birth_date, email,
     company_id, creation_user_id, is_athlete, is_staff, is_deleted,
     medical_certificate_expiry)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
RETURNING id
"""

# %s: fin_code, first_name, last_name, sex, birth_date, email, is_athlete,
#     is_staff, certificato, user_id, athlete_id
ATHLETE_UPDATE_SQL = """
UPDATE athletes SET
    fin_code   = %s,
    first_name = %s,
    last_name  = %s,
    sex        = %s,
    birth_date = %s,
    email      = %s,
    is_athlete = %s,
    is_staff   = %s,
    medical_certificate_expiry = %s,
    last_modification_user_id = %s,
    last_modification_utc_date_time = (now() AT TIME ZONE 'utc')
WHERE id = %s
"""

# Soft delete. %s: user_id, athlete_id
ATHLETE_DEACTIVATE_SQL = """
UPDATE athletes SET
    is_deleted = TRUE,
    deletion_user_id = %s,
    deletion_utc_date_time = (now() AT TIME ZONE 'utc')
WHERE id = %s
"""

# Riattivazione. %s: user_id, athlete_id
ATHLETE_REACTIVATE_SQL = """
UPDATE athletes SET
    is_deleted = FALSE,
    deletion_user_id = NULL,
    deletion_utc_date_time = NULL,
    last_modification_user_id = %s,
    last_modification_utc_date_time = (now() AT TIME ZONE 'utc')
WHERE id = %s
"""

# Controllo duplicati sul codice FIN. %s: fin_code, athlete_id da escludere
ATHLETE_FIN_TAKEN_SQL = """
SELECT a.id, btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name
FROM athletes a
WHERE a.fin_code = %s AND a.id <> %s
LIMIT 1
"""

# Societa' per la tendina del form
COMPANIES_SQL = """
SELECT c.id AS company_id, btrim(c.name) AS name
FROM companies c
WHERE c.is_deleted = FALSE AND c.name IS NOT NULL
ORDER BY btrim(c.name)
"""

# ══════════════════════════════════════════════════════════════════
# Manifestazioni: agenda e anagrafica
# ══════════════════════════════════════════════════════════════════
# competitions.type e' il nome della manifestazione. A DB ci sono solo le
# manifestazioni dove abbiamo gareggiato, quindi l'agenda del futuro si
# popola a mano dall'anagrafica finche' lo scraper non prende i calendari.

# %s: season_start, season_end
AGENDA_SQL = """
WITH nostre AS (
    SELECT r.competition_id,
           COUNT(ar.id)                       AS nostre_gare,
           COUNT(DISTINCT ar.athlete_id)      AS nostri_atleti,
           STRING_AGG(DISTINCT r.pool_length::text, '/'
                      ORDER BY r.pool_length::text) AS vasche
    FROM races r
    JOIN athlete_races ar ON ar.race_id = r.id AND ar.is_deleted = FALSE
    WHERE r.is_deleted = FALSE
    GROUP BY r.competition_id
)
SELECT
    co.id                       AS comp_id,
    co.start_date,
    co.end_date,
    co."type"                   AS nome,
    co.timing,
    co.website_link,
    co.pdf_link,
    co.open_registration_date,
    co.close_registration_date,
    co.max_races_per_athlete,
    co.is_fin,
    btrim(org.name)             AS organizzatore,
    COALESCE(n.nostre_gare, 0)  AS nostre_gare,
    COALESCE(n.nostri_atleti, 0) AS nostri_atleti,
    n.vasche
FROM competitions co
LEFT JOIN nostre n   ON n.competition_id = co.id
LEFT JOIN companies org ON org.id = co.organizer_company_id AND org.is_deleted = FALSE
WHERE co.is_deleted = FALSE
  AND co.start_date BETWEEN %s AND %s
ORDER BY co.start_date DESC
"""

# Le manifestazioni in cui c'e' l'atleta, iscritto o con il tempo: una riga
# per manifestazione. Serve ai pallini del calendario dell'Agenda (pieno se
# ci sei, vuoto se no) e alle parole dei riassunti. Niente filtro di date:
# il calendario va dal 2003 a oggi e oltre, e le righe sono poche.
# %s: athlete_id
MY_COMPETITIONS_SQL = """
SELECT
    r.competition_id         AS comp_id,
    COUNT(*)                 AS mie_gare,
    COUNT(ar.final_time)     AS miei_tempi
FROM athlete_races ar
JOIN races r ON r.id = ar.race_id AND r.is_deleted = FALSE
WHERE ar.athlete_id = %s AND ar.is_deleted = FALSE
GROUP BY r.competition_id
"""

# I membri attivi della squadra con la data di nascita, atleti e staff
# insieme: servono agli auguri di compleanno in cima all'Agenda. Il giorno
# lo sceglie Python, sull'ora italiana: il server del database e' in GMT.
COMPLEANNI_SQL = """
SELECT
    a.id                    AS athlete_id,
    btrim(a.first_name)     AS first_name,
    btrim(a.last_name)      AS last_name,
    a.birth_date
FROM athletes a
WHERE a.is_deleted = FALSE
  AND a.birth_date IS NOT NULL
"""

# Anagrafica completa, comprese le disattivate.
COMPETITIONS_ADMIN_SQL = """
SELECT
    co.id                       AS comp_id,
    co."type"                   AS nome,
    co.start_date,
    co.end_date,
    co.open_registration_date,
    co.close_registration_date,
    co.timing,
    co.website_link,
    co.pdf_link,
    co.max_races_per_athlete,
    co.is_fin,
    -- L'alias e' esplicito anche se la colonna si chiama gia' cosi':
    -- senza_federnuoto() la sostituisce con un NULL, e un NULL senza nome
    -- arriverebbe a pandas come "?column?", facendo sparire la colonna dal
    -- DataFrame proprio nel caso in cui serve che ci resti, vuota.
    co.id_federnuoto /*FEDERNUOTO*/ AS id_federnuoto,
    co.organizer_company_id,
    btrim(org.name)             AS organizzatore,
    co.is_deleted,
    (SELECT COUNT(*) FROM races r
      WHERE r.competition_id = co.id AND r.is_deleted = FALSE) AS n_gare
FROM competitions co
LEFT JOIN companies org ON org.id = co.organizer_company_id
ORDER BY co.start_date DESC
"""

# `id_federnuoto` e' il codice con cui la FIN identifica la manifestazione
# sul portale federale (per il 9° Trofeo Citta' di Belluno e' 150103).
# Nullable: lo storico non ce l'ha e le gare non federali non ce l'hanno per
# niente. Sta a database come varchar e non come intero, a differenza di
# athletes.fin_code: e' un identificativo di un altro sistema, e un codice
# con uno zero davanti letto come numero lo perde per strada.
#
#   ALTER TABLE public.competitions
#       ADD COLUMN id_federnuoto varchar(20) NULL;
#
# Serve all'Excel di Gestione > Iscrizioni gare, che lo mette nella prima
# colonna di ogni riga.

# %s: nome, start, end, apertura, chiusura, timing, sito, pdf, max_gare,
#     is_fin, id_federnuoto, organizer_company_id, user_id   (13)
COMPETITION_INSERT_SQL = """
INSERT INTO competitions
    ("type", start_date, end_date, open_registration_date,
     close_registration_date, timing, website_link, pdf_link,
     max_races_per_athlete, is_fin, id_federnuoto, organizer_company_id,
     creation_user_id, is_deleted)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, FALSE)
RETURNING id
"""

# %s: nome, start, end, apertura, chiusura, timing, sito, pdf, max_gare,
#     is_fin, id_federnuoto, organizer_company_id, user_id, comp_id   (14)
COMPETITION_UPDATE_SQL = """
UPDATE competitions SET
    "type"                  = %s,
    start_date              = %s,
    end_date                = %s,
    open_registration_date  = %s,
    close_registration_date = %s,
    timing                  = %s,
    website_link            = %s,
    pdf_link                = %s,
    max_races_per_athlete   = %s,
    is_fin                  = %s,
    id_federnuoto           = %s,
    organizer_company_id    = %s,
    last_modification_user_id = %s
WHERE id = %s
"""

# %s: user_id, comp_id
COMPETITION_DEACTIVATE_SQL = """
UPDATE competitions SET is_deleted = TRUE, deletion_user_id = %s WHERE id = %s
"""

# %s: user_id, comp_id
COMPETITION_REACTIVATE_SQL = """
UPDATE competitions SET is_deleted = FALSE, deletion_user_id = NULL,
       last_modification_user_id = %s
WHERE id = %s
"""

# Valori di cronometraggio gia' usati, per la tendina del form
TIMINGS_SQL = """
SELECT DISTINCT btrim(timing) AS timing
FROM competitions
WHERE timing IS NOT NULL AND btrim(timing) <> ''
ORDER BY 1
"""


# ══════════════════════════════════════════════════════════════════
# Gare di una manifestazione e tempi degli atleti (CRUD)
# ══════════════════════════════════════════════════════════════════
# Note sullo schema, verificate sul DB:
#   - la specialita' sta in race_events (stroke + distance + is_relay): sono
#     32 combinazioni gia' pronte e l'app si limita a proporle, non ne crea
#     di nuove;
#   - races tiene il nome ufficiale della gara (varchar 200, es. "50 Dorso -
#     Assoluti Maschi") e la vasca; la stessa specialita' compare piu' volte
#     nella stessa manifestazione quando maschi e femmine gareggiano separati;
#   - races e athlete_races NON hanno le colonne *_utc_date_time di modifica
#     e cancellazione, che invece athletes e competitions hanno: qui si
#     scrivono solo last_modification_user_id e deletion_user_id;
#   - athlete_races."group" (varchar 100) e' la categoria scritta sui
#     risultati, final_time e fin_score possono essere nulli (iscritto non
#     partito, ritirato o squalificato);
#   - un atleta compare una volta sola per gara, staffette comprese
#     (verificato: zero doppioni a database).

# Le 32 specialita' disponibili, per la tendina.
RACE_EVENTS_SQL = """
SELECT
    re.id                                AS race_event_id,
    s.name                               AS stroke,
    d.type                               AS distance,
    re.is_relay,
    CASE WHEN re.is_relay
         THEN 'Staffetta ' || d.type || ' ' || s.name
         ELSE d.type || ' ' || s.name END AS etichetta,
    CASE WHEN d.type ~ '^[0-9]+$' THEN (d.type)::int
         WHEN d.type ~ '^[0-9]+x[0-9]+$' THEN (split_part(d.type, 'x', 2))::int
         ELSE 999999 END                 AS dist_num
FROM race_events re
JOIN strokes   s ON s.id = re.stroke_id   AND s.is_deleted = FALSE
JOIN distances d ON d.id = re.distance_id AND d.is_deleted = FALSE
WHERE re.is_deleted = FALSE
ORDER BY re.is_relay, s.name, dist_num
"""

# Gare di una manifestazione, con quanti iscritti hanno. %s: comp_id
COMP_RACES_SQL = """
SELECT
    r.id                                 AS race_id,
    r.name,
    r.pool_length,
    r.race_event_id,
    r.race_date,
    r.session,
    r.race_order,
    s.name                               AS stroke,
    d.type                               AS distance,
    re.is_relay,
    CASE WHEN re.is_relay
         THEN 'Staffetta ' || d.type || ' ' || s.name
         ELSE d.type || ' ' || s.name END AS etichetta,
    CASE WHEN d.type ~ '^[0-9]+$' THEN (d.type)::int
         WHEN d.type ~ '^[0-9]+x[0-9]+$' THEN (split_part(d.type, 'x', 2))::int
         ELSE 999999 END                 AS dist_num,
    (SELECT COUNT(*) FROM athlete_races ar
      WHERE ar.race_id = r.id AND ar.is_deleted = FALSE)        AS iscritti,
    (SELECT COUNT(*) FROM athlete_races ar
      WHERE ar.race_id = r.id AND ar.is_deleted = FALSE
        AND ar.final_time IS NOT NULL)                          AS con_tempo
FROM races r
JOIN race_events re ON re.id = r.race_event_id AND re.is_deleted = FALSE
JOIN strokes     s  ON s.id  = re.stroke_id    AND s.is_deleted  = FALSE
JOIN distances   d  ON d.id  = re.distance_id  AND d.is_deleted  = FALSE
WHERE r.competition_id = %s AND r.is_deleted = FALSE
ORDER BY """ + ORDINE_PROGRAMMA + """, re.is_relay, s.name, dist_num,
         r.pool_length, r.name
"""

# %s: nome, vasca, comp_id, race_event_id, giornata, sessione, ordine, user_id
RACE_INSERT_SQL = """
INSERT INTO races
    (name, pool_length, competition_id, race_event_id,
     race_date, session, race_order, creation_user_id, is_deleted)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, FALSE)
RETURNING id
"""

# %s: nome, vasca, race_event_id, giornata, sessione, ordine, race_id
# Attenzione: races NON ha le colonne di ultima modifica. Lo schema le
# prevede su athletes, athlete_races e competitions, ma qui ci sono solo
# creation_* e deletion_user_id (le posizioni intermedie di
# information_schema sono vuote: le colonne non esistono proprio). Chi
# modifica una gara quindi non viene tracciato: aggiungere
# last_modification_user_id sarebbe una modifica di schema a parte.
RACE_UPDATE_SQL = """
UPDATE races SET
    name          = %s,
    pool_length   = %s,
    race_event_id = %s,
    race_date     = %s,
    session       = %s,
    race_order    = %s
WHERE id = %s
"""

# Solo il programma, per il salvataggio in blocco dalla griglia.
# %s: giornata, sessione, ordine, race_id
RACE_PROGRAM_UPDATE_SQL = """
UPDATE races SET
    race_date  = %s,
    session    = %s,
    race_order = %s
WHERE id = %s
"""

# Soft delete, come ovunque. %s: user_id, race_id
RACE_DEACTIVATE_SQL = """
UPDATE races SET is_deleted = TRUE, deletion_user_id = %s WHERE id = %s
"""

# Iscritti di una gara, con il tempo in secondi per la griglia. %s: race_id
RACE_ENTRIES_SQL = """
SELECT
    ar.id                                    AS entry_id,
    ar.athlete_id,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
    a.is_deleted                             AS atleta_inattivo,
    EXTRACT(EPOCH FROM ar.final_time)::float AS time_sec,
    ar.fin_score,
    ar."group"                               AS categoria
FROM athlete_races ar
JOIN athletes a ON a.id = ar.athlete_id
WHERE ar.race_id = %s AND ar.is_deleted = FALSE
ORDER BY EXTRACT(EPOCH FROM ar.final_time) NULLS LAST,
         btrim(a.last_name), btrim(a.first_name)
"""

# %s: race_id, athlete_id, final_time, fin_score, group, user_id
ENTRY_INSERT_SQL = """
INSERT INTO athlete_races
    (race_id, athlete_id, final_time, fin_score, "group", creation_user_id,
     is_deleted)
VALUES (%s, %s, %s, %s, %s, %s, FALSE)
RETURNING id
"""

# %s: athlete_id, final_time, fin_score, group, user_id, entry_id
ENTRY_UPDATE_SQL = """
UPDATE athlete_races SET
    athlete_id = %s,
    final_time = %s,
    fin_score  = %s,
    "group"    = %s,
    last_modification_user_id = %s
WHERE id = %s
"""

# Soft delete. %s: user_id, entry_id
ENTRY_DEACTIVATE_SQL = """
UPDATE athlete_races SET is_deleted = TRUE, deletion_user_id = %s WHERE id = %s
"""


# ══════════════════════════════════════════════════════════════════
# Iscrizioni alle gare
# ══════════════════════════════════════════════════════════════════
# L'iscrizione e' la stessa riga del risultato: athlete_races con
# entry_time valorizzato e final_time ancora vuoto. Quando la gara e' stata
# nuotata, l'amministratore scrive il tempo da Inserisci tempi sulla riga
# che c'e' gia'. Un indice unico parziale su (race_id, athlete_id) dove
# is_deleted = FALSE impedisce il doppione a database, non solo nell'app.

# Manifestazioni su cui l'atleta puo' scrivere oggi: la finestra e' quella di
# FINESTRA_APERTA, dai 30 giorni prima dell'apertura ufficiale al giorno
# prima della chiusura.
SIGNUP_MEETS_SQL = """
SELECT
    co.id                       AS comp_id,
    co."type"                   AS nome,
    co.start_date,
    co.end_date,
    co.open_registration_date   AS apertura,
    co.close_registration_date  AS chiusura,
    """ + ULTIMO_GIORNO + """   AS ultimo_giorno,
    co.max_races_per_athlete    AS max_gare,
    co.is_fin,
    co.website_link,
    co.pdf_link,
    btrim(org.name)             AS organizzatore,
    (SELECT COUNT(*) FROM races r
      WHERE r.competition_id = co.id AND r.is_deleted = FALSE) AS n_gare
FROM competitions co
LEFT JOIN companies org ON org.id = co.organizer_company_id
                       AND org.is_deleted = FALSE
WHERE co.is_deleted = FALSE
  AND """ + FINESTRA_APERTA + """
ORDER BY co.start_date
"""

# Finestra di una singola manifestazione, riletta a database prima di ogni
# scrittura: il bottone disabilitato nell'interfaccia non e' una garanzia.
# %s: comp_id
SIGNUP_WINDOW_SQL = """
SELECT
    co.id                       AS comp_id,
    co."type"                   AS nome,
    co.start_date,
    co.open_registration_date   AS apertura,
    co.close_registration_date  AS chiusura,
    """ + PRIMO_GIORNO + """    AS anticipo,
    """ + ULTIMO_GIORNO + """   AS ultimo_giorno,
    co.max_races_per_athlete    AS max_gare,
    """ + FINESTRA_APERTA + """ AS aperta
FROM competitions co
WHERE co.id = %s AND co.is_deleted = FALSE
"""

# Gare di una manifestazione viste dall'atleta: la sua eventuale iscrizione
# e il suo personale sulla stessa specialita' E STESSA VASCA. Il personale
# esce dal LATERAL, che per ogni gara guarda solo le prove individuali gia'
# nuotate: un 50 stile in vasca da 25 non ha niente da dire su un 50 stile
# in vasca da 50.
# %s: athlete_id (iscrizione), athlete_id (personale), comp_id
SIGNUP_RACES_SQL = """
SELECT
    r.id                                     AS race_id,
    r.name,
    r.pool_length,
    r.race_date,
    r.session,
    r.race_order,
    """ + SESSIONE_LABEL + """             AS sessione,
    re.is_relay,
    s.name                                   AS stroke,
    d.type                                   AS distance,
    CASE WHEN re.is_relay
         THEN 'Staffetta ' || d.type || ' ' || s.name
         ELSE d.type || ' ' || s.name END    AS etichetta,
    CASE WHEN d.type ~ '^[0-9]+$' THEN (d.type)::int
         WHEN d.type ~ '^[0-9]+x[0-9]+$' THEN (split_part(d.type, 'x', 2))::int
         ELSE 999999 END                     AS dist_num,
    mia.id                                   AS entry_id,
    EXTRACT(EPOCH FROM mia.entry_time)::float AS entry_sec,
    EXTRACT(EPOCH FROM mia.final_time)::float AS time_sec,
    pb.pb_sec
FROM races r
JOIN race_events re ON re.id = r.race_event_id AND re.is_deleted = FALSE
JOIN strokes     s  ON s.id  = re.stroke_id    AND s.is_deleted  = FALSE
JOIN distances   d  ON d.id  = re.distance_id  AND d.is_deleted  = FALSE
LEFT JOIN athlete_races mia ON mia.race_id    = r.id
                           AND mia.athlete_id = %s
                           AND mia.is_deleted = FALSE
LEFT JOIN LATERAL (
    SELECT MIN(EXTRACT(EPOCH FROM ar2.final_time))::float AS pb_sec
    FROM athlete_races ar2
    JOIN races        r2  ON r2.id  = ar2.race_id        AND r2.is_deleted  = FALSE
    JOIN competitions co2 ON co2.id = r2.competition_id  AND co2.is_deleted = FALSE
    JOIN race_events  re2 ON re2.id = r2.race_event_id   AND re2.is_deleted = FALSE
    WHERE ar2.athlete_id   = %s
      AND ar2.is_deleted   = FALSE
      AND ar2.final_time IS NOT NULL
      AND re2.is_relay     = FALSE
      AND re2.stroke_id    = re.stroke_id
      AND re2.distance_id  = re.distance_id
      AND r2.pool_length   = r.pool_length
) pb ON TRUE
WHERE r.competition_id = %s AND r.is_deleted = FALSE
ORDER BY """ + ORDINE_PROGRAMMA + """, re.is_relay, s.name, dist_num,
         r.pool_length, r.name
"""

# Quante gare INDIVIDUALI ha gia' in quella manifestazione: le staffette
# non contano nel limite, e si riconoscono da race_events.is_relay.
# %s: athlete_id, comp_id
SIGNUP_COUNT_SQL = """
SELECT COUNT(*) AS individuali
FROM athlete_races ar
JOIN races       r  ON r.id  = ar.race_id       AND r.is_deleted  = FALSE
JOIN race_events re ON re.id = r.race_event_id  AND re.is_deleted = FALSE
WHERE ar.athlete_id = %s
  AND ar.is_deleted = FALSE
  AND r.competition_id = %s
  AND re.is_relay = FALSE
"""

# Di chi e' questa iscrizione e in che stato: serve al controllo lato
# server prima di modificarla o toglierla. %s: entry_id
ENTRY_OWNER_SQL = """
SELECT
    ar.id              AS entry_id,
    ar.athlete_id,
    ar.final_time,
    ar.entry_time,
    r.competition_id,
    re.is_relay
FROM athlete_races ar
JOIN races       r  ON r.id  = ar.race_id       AND r.is_deleted  = FALSE
JOIN race_events re ON re.id = r.race_event_id  AND re.is_deleted = FALSE
WHERE ar.id = %s AND ar.is_deleted = FALSE
"""

# %s: race_id, athlete_id, entry_time, user_id
SIGNUP_INSERT_SQL = """
INSERT INTO athlete_races
    (race_id, athlete_id, entry_time, creation_user_id, is_deleted)
VALUES (%s, %s, %s, %s, FALSE)
ON CONFLICT (race_id, athlete_id) WHERE is_deleted = FALSE
DO UPDATE SET entry_time = EXCLUDED.entry_time,
              last_modification_user_id = EXCLUDED.creation_user_id
WHERE athlete_races.final_time IS NULL
RETURNING id
"""

# Stato vero delle iscrizioni di un atleta in una manifestazione, cancellate
# comprese: e' la rilettura su cui si decide fra inserire, aggiornare e
# riattivare. Non passa da nessun cache, apposta: fra il momento in cui la
# pagina ha letto le gare e il momento in cui si salva puo' essere entrata
# una riga da un'altra sessione o da Inserisci tempi.
# %s: athlete_id, comp_id
ENTRY_STATE_SQL = """
SELECT
    ar.id          AS entry_id,
    ar.race_id,
    ar.is_deleted,
    ar.entry_time,
    ar.final_time
FROM athlete_races ar
JOIN races r ON r.id = ar.race_id AND r.is_deleted = FALSE
WHERE ar.athlete_id = %s AND r.competition_id = %s
ORDER BY ar.is_deleted, ar.id
"""

# Rimette in piedi un'iscrizione tolta prima, invece di crearne una nuova:
# l'indice unico parziale accetterebbe anche l'inserimento, ma cosi' non si
# accumulano righe morte sulla stessa gara.
# %s: entry_time, user_id, entry_id
ENTRY_REACTIVATE_SQL = """
UPDATE athlete_races SET
    is_deleted = FALSE,
    deletion_user_id = NULL,
    entry_time = %s,
    last_modification_user_id = %s
WHERE id = %s
"""

# %s: entry_time, user_id, entry_id
# athlete_races ha last_modification_user_id ma non la data: niente
# last_modification_utc_date_time, che su questa tabella non esiste.
SIGNUP_UPDATE_SQL = """
UPDATE athlete_races SET
    entry_time = %s,
    last_modification_user_id = %s
WHERE id = %s
"""

# Correzione dallo staff: sposta un'iscrizione su un'altra gara e/o la
# intesta a un altro atleta e/o cambia il tempo, in una botta sola. La usa
# Gestione > Iscrizioni gare, dove la tabella si modifica come un foglio di
# calcolo.
#
# Lo spostamento resta dentro la manifestazione, e il vincolo sta qui nella
# WHERE e non solo in Python: la gara di destinazione deve appartenere alla
# stessa manifestazione di quella di partenza. Cosi' una pagina rimasta
# aperta su una manifestazione e salvata dopo averne scelta un'altra non
# puo' spostare un'iscrizione dove capita. Stesso discorso per l'atleta, con
# una differenza: esistere deve sempre, essere ancora attivo glielo si
# chiede solo se l'atleta CAMBIA. Se no non si potrebbe piu' correggere il
# tempo alla riga di chi ha lasciato la squadra nel frattempo, che e' una
# cosa normale e non ha niente a che vedere con questa guardia. Se una
# delle condizioni non regge l'UPDATE tocca zero righe e chi chiama se ne
# accorge dal conteggio.
#
# Il doppione lo blocca comunque l'indice unico parziale su
# (race_id, athlete_id) WHERE is_deleted = FALSE, ma crud lo controlla
# prima: un messaggio che dice chi e in quale gara vale piu' di un errore
# di vincolo risalito dal driver.
# %s: race_id nuovo, athlete_id nuovo, entry_time, user_id, entry_id,
#     race_id nuovo, athlete_id nuovo
ENTRY_MOVE_SQL = """
UPDATE athlete_races ar SET
    race_id    = %s,
    athlete_id = %s,
    entry_time = %s,
    last_modification_user_id = %s
FROM races vecchia, races nuova, athletes nuovo
WHERE ar.id = %s
  AND vecchia.id = ar.race_id
  AND nuova.id   = %s
  AND nuova.is_deleted = FALSE
  AND nuova.competition_id = vecchia.competition_id
  AND nuovo.id = %s
  AND (nuovo.is_deleted = FALSE OR nuovo.id = ar.athlete_id)
"""

# Iscrizione aggiunta dallo staff direttamente in tabella. Non e' la stessa
# di SIGNUP_INSERT_SQL, che usa l'atleta per se' e si fida della finestra
# controllata prima: qui chi scrive e' un terzo, quindi la gara deve
# risultare di QUESTA manifestazione e l'atleta deve esistere e non essere
# disattivato, e i due controlli stanno nella WHERE e non solo in Python.
#
# L'ON CONFLICT fa da rete se la riga nasce nello stesso momento da
# un'altra parte (l'atleta che si iscrive mentre l'allenatore salva):
# invece di fallire aggiorna il tempo, ma solo se il risultato non c'e'
# ancora. Se il conflitto cade su una riga che ha gia' final_time la UPDATE
# non scatta, l'INSERT tocca zero righe e chi chiama lo vede dal conteggio.
#
# I due cast nella SELECT non sono un vezzo: in un INSERT ... SELECT il
# parametro sta nella lista del select, e di un NULL senza tipo Postgres puo'
# non riuscire a dedurre la colonna d'arrivo. Con VALUES, come fa
# SIGNUP_INSERT_SQL, non servirebbero. Il commento sta qui fuori e non
# dentro la stringa: un `--` in mezzo a una query sopravvive solo finche'
# qualcuno non la schiaccia su una riga sola, e da li' in poi si mangia
# tutto il resto.
# %s: entry_time, user_id, race_id, comp_id, athlete_id
STAFF_ENTRY_INSERT_SQL = """
INSERT INTO athlete_races
    (race_id, athlete_id, entry_time, creation_user_id, is_deleted)
SELECT r.id, a.id, %s::time, %s::int, FALSE
FROM races r, athletes a
WHERE r.id = %s
  AND r.is_deleted = FALSE
  AND r.competition_id = %s
  AND a.id = %s
  AND a.is_deleted = FALSE
ON CONFLICT (race_id, athlete_id) WHERE is_deleted = FALSE
DO UPDATE SET entry_time = EXCLUDED.entry_time,
              last_modification_user_id = EXCLUDED.creation_user_id
WHERE athlete_races.final_time IS NULL
RETURNING id
"""

# Stato vero di tutte le iscrizioni di una manifestazione, riletto subito
# prima di scrivere: fra il momento in cui la pagina ha disegnato la tabella
# e quello del salvataggio puo' essere entrata una riga da un'altra
# sessione, dall'atleta o da Inserisci tempi. Niente cache, apposta.
#
# Ci sono anche le righe cancellate, con la loro is_deleted: servono per
# riattivare invece di inserire quando lo staff rimette in tabella
# un'iscrizione che era stata tolta. Chi legge si divide le due cose da se'.
# %s: comp_id
COMP_ENTRIES_STATE_SQL = """
SELECT
    ar.id          AS entry_id,
    ar.race_id,
    ar.athlete_id,
    ar.entry_time,
    ar.final_time,
    ar.is_deleted,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS atleta,
    r.name                                           AS gara,
    re.is_relay
FROM athlete_races ar
JOIN races       r  ON r.id  = ar.race_id       AND r.is_deleted  = FALSE
JOIN race_events re ON re.id = r.race_event_id  AND re.is_deleted = FALSE
JOIN athletes    a  ON a.id  = ar.athlete_id
WHERE r.competition_id = %s
ORDER BY ar.is_deleted, ar.id
"""

# Le mie iscrizioni: le manifestazioni in programma piu' quelle passate per
# cui mi ero iscritto davvero (entry_time valorizzato). Le righe senza
# entry_time di gare gia' nuotate sono risultati caricati dall'admin, non
# iscrizioni mie, e qui non c'entrano. %s: athlete_id
MY_SIGNUPS_SQL = """
SELECT
    ar.id                                    AS entry_id,
    co.id                                    AS comp_id,
    co."type"                                AS manifestazione,
    co.start_date,
    co.close_registration_date               AS chiusura,
    """ + ULTIMO_GIORNO + """                AS ultimo_giorno,
    """ + FINESTRA_APERTA + """              AS aperta,
    COALESCE(co.start_date >= CURRENT_DATE, FALSE) AS futura,
    r.name                                   AS gara,
    re.is_relay,
    r.pool_length,
    r.race_date,
    r.session,
    r.race_order,
    """ + SESSIONE_LABEL + """            AS sessione,
    CASE WHEN re.is_relay
         THEN 'Staffetta ' || d.type || ' ' || s.name
         ELSE d.type || ' ' || s.name END    AS etichetta,
    EXTRACT(EPOCH FROM ar.entry_time)::float AS entry_sec,
    EXTRACT(EPOCH FROM ar.final_time)::float AS time_sec
FROM athlete_races ar
JOIN races       r  ON r.id  = ar.race_id       AND r.is_deleted  = FALSE
JOIN competitions co ON co.id = r.competition_id AND co.is_deleted = FALSE
JOIN race_events re ON re.id = r.race_event_id  AND re.is_deleted = FALSE
JOIN strokes     s  ON s.id  = re.stroke_id     AND s.is_deleted  = FALSE
JOIN distances   d  ON d.id  = re.distance_id   AND d.is_deleted  = FALSE
WHERE ar.athlete_id = %s
  AND ar.is_deleted = FALSE
  AND (co.start_date >= CURRENT_DATE OR ar.entry_time IS NOT NULL)
-- Prima quello che c'e' da nuotare, dalla gara piu' vicina; poi lo storico,
-- dalla piu' recente. Il CASE tiene insieme i due ordini opposti: sulle
-- future da' la data (crescente), sulle passate e' NULL per tutte e quindi
-- si passa alla chiave dopo, che e' la data decrescente.
ORDER BY COALESCE(co.start_date >= CURRENT_DATE, FALSE) DESC,
         CASE WHEN co.start_date >= CURRENT_DATE THEN co.start_date END,
         co.start_date DESC,
         """ + ORDINE_PROGRAMMA + """,
         re.is_relay, s.name, r.name
"""

# Tutte le iscrizioni di una manifestazione, per il pannello Gestione e per
# l'esportazione. %s: comp_id
COMP_ENTRIES_ADMIN_SQL = """
SELECT
    ar.id                                    AS entry_id,
    a.id                                     AS athlete_id,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS atleta,
    a.fin_code,
    CASE WHEN a.sex THEN 'M' ELSE 'F' END    AS sesso,
    EXTRACT(YEAR FROM a.birth_date)::int     AS birth_year,
    a.is_deleted                             AS atleta_inattivo,
    a.medical_certificate_expiry             AS certificato,
    r.id                                     AS race_id,
    r.name                                   AS gara,
    s.name                                   AS stroke,
    d.type                                   AS distance,
    re.is_relay,
    r.pool_length,
    r.race_date,
    r.session,
    r.race_order,
    """ + SESSIONE_LABEL + """            AS sessione,
    CASE WHEN re.is_relay
         THEN 'Staffetta ' || d.type || ' ' || s.name
         ELSE d.type || ' ' || s.name END    AS etichetta,
    CASE WHEN d.type ~ '^[0-9]+$' THEN (d.type)::int
         WHEN d.type ~ '^[0-9]+x[0-9]+$' THEN (split_part(d.type, 'x', 2))::int
         ELSE 999999 END                     AS dist_num,
    EXTRACT(EPOCH FROM ar.entry_time)::float AS entry_sec,
    EXTRACT(EPOCH FROM ar.final_time)::float AS time_sec,
    ar.creation_utc_date_time                AS iscritto_il
FROM athlete_races ar
JOIN races       r  ON r.id  = ar.race_id       AND r.is_deleted  = FALSE
JOIN race_events re ON re.id = r.race_event_id  AND re.is_deleted = FALSE
JOIN strokes     s  ON s.id  = re.stroke_id     AND s.is_deleted  = FALSE
JOIN distances   d  ON d.id  = re.distance_id   AND d.is_deleted  = FALSE
JOIN athletes    a  ON a.id  = ar.athlete_id
WHERE r.competition_id = %s AND ar.is_deleted = FALSE
-- Prima il programma, poi l'atleta: questa tabella si legge a bordo vasca,
-- dove si segue l'ordine delle gare. Le gare senza programma finiscono in
-- fondo e li' ricadono sull'ordine di sempre.
ORDER BY """ + ORDINE_PROGRAMMA + """,
         re.is_relay, s.name, dist_num, r.pool_length,
         btrim(a.last_name), btrim(a.first_name)
"""


# Numeri della pagina Gestione in un giro solo: con quattro query separate
# i riquadri comparivano a scaglioni, uno ogni risposta del database.
GESTIONE_CONTEGGI_SQL = """
SELECT
    (SELECT COUNT(*) FROM athletes a
      WHERE a.is_deleted = FALSE AND a.is_athlete) AS atleti,
    (SELECT COUNT(*) FROM athletes a
      WHERE a.is_deleted = FALSE AND a.is_staff)   AS staff,
    (SELECT COUNT(*) FROM competitions co
      WHERE co.is_deleted = FALSE)                 AS manifestazioni,
    (SELECT COUNT(*) FROM competitions co
      WHERE co.is_deleted = FALSE
        AND """ + FINESTRA_APERTA + """)           AS iscrivibili,
    (SELECT COUNT(*) FROM access_log)              AS accessi
"""


# ══════════════════════════════════════════════════════════════════
# Registro accessi
# ══════════════════════════════════════════════════════════════════

# La tabella access_log tiene una riga per evento: entrata, uscita,
# tentativo fallito, svuotamento del registro. Segue le convenzioni dello
# schema (id seriale, creation_utc_date_time in UTC, creation_user_id), ma
# niente is_deleted: un registro si svuota, non si disattiva.
#
#   CREATE TABLE access_log (
#       id                     serial PRIMARY KEY,
#       creation_utc_date_time timestamp NOT NULL DEFAULT (now() AT TIME ZONE 'utc'),
#       creation_user_id       integer NOT NULL,
#       event_type             varchar(20) NOT NULL,
#       athlete_id             integer,
#       full_name              varchar(200),
#       fin_code               integer,
#       user_role              varchar(20),
#       via                    varchar(20),
#       note                   varchar(300)
#   );
#   CREATE INDEX ix_access_log_when ON access_log (creation_utc_date_time DESC);
#
# Nessuna foreign key su athlete_id: un log deve sopravvivere a tutto,
# anche a una riga di anagrafica che sparisce.

# %s: creation_user_id, event_type, athlete_id, full_name, fin_code,
#     user_role, via, note
ACCESS_LOG_INSERT_SQL = """
INSERT INTO access_log (creation_user_id, event_type, athlete_id, full_name,
                        fin_code, user_role, via, note)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
"""

# Le date si girano in ora locale qui, cosi' la pagina non deve pensarci.
# %s: limite
ACCESS_LOG_SQL = """
SELECT
    id,
    (creation_utc_date_time AT TIME ZONE 'UTC' AT TIME ZONE 'Europe/Rome') AS quando,
    event_type, athlete_id, full_name, fin_code, user_role, via, note
FROM access_log
ORDER BY creation_utc_date_time DESC, id DESC
LIMIT %s
"""

ACCESS_LOG_STATS_SQL = """
SELECT
    count(*)                                                              AS righe,
    min(creation_utc_date_time AT TIME ZONE 'UTC' AT TIME ZONE 'Europe/Rome') AS dal,
    max(creation_utc_date_time AT TIME ZONE 'UTC' AT TIME ZONE 'Europe/Rome') AS al,
    count(*) FILTER (WHERE event_type = 'ACCESSO')                        AS accessi,
    count(*) FILTER (WHERE event_type = 'FALLITO')                        AS falliti
FROM access_log
"""

ACCESS_LOG_DELETE_SQL = "DELETE FROM access_log"


# ══════════════════════════════════════════════════════════════════
# Credenziali degli atleti (accesso con e-mail e password)
# ══════════════════════════════════════════════════════════════════

# L'e-mail resta una sola, quella di athletes: qui ci sono solo le
# credenziali, una riga per atleta.
#
#   CREATE TABLE athlete_credentials (
#       athlete_id                      integer PRIMARY KEY REFERENCES athletes(id),
#       creation_utc_date_time          timestamp NOT NULL DEFAULT (now() AT TIME ZONE 'utc'),
#       creation_user_id                integer NOT NULL,
#       last_modification_utc_date_time timestamp,
#       last_modification_user_id       integer,
#       password_hash                   varchar(300) NOT NULL,
#       must_change                     boolean NOT NULL DEFAULT false,
#       failed_attempts                 integer NOT NULL DEFAULT 0,
#       locked_until_utc                timestamp,
#       last_login_utc                  timestamp,
#       is_enabled                      boolean NOT NULL DEFAULT true
#   );
#   CREATE UNIQUE INDEX ux_athletes_email_attivi ON athletes (lower(btrim(email)))
#       WHERE is_deleted = FALSE AND email IS NOT NULL AND btrim(email) <> '';

# Login. %s: email normalizzata (minuscola, senza spazi)
LOGIN_BY_EMAIL_SQL = """
SELECT
    a.id                                            AS athlete_id,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
    a.fin_code,
    btrim(a.email)                                  AS email,
    a.is_staff,
    a.is_athlete,
    c.password_hash,
    c.must_change,
    c.failed_attempts,
    c.is_enabled,
    (c.locked_until_utc > (now() AT TIME ZONE 'utc')) AS bloccato,
    (c.locked_until_utc AT TIME ZONE 'UTC' AT TIME ZONE 'Europe/Rome') AS bloccato_fino
FROM athletes a
LEFT JOIN athlete_credentials c ON c.athlete_id = a.id
WHERE a.is_deleted = FALSE
  AND lower(btrim(a.email)) = %s
LIMIT 1
"""

# Primo accesso: ci si riconosce con e-mail e data di nascita, che sono a
# database per tutti. Il codice FIN no, sette tesserati non ce l'hanno.
# %s: email normalizzata, data di nascita
ATHLETE_BY_EMAIL_BIRTH_SQL = """
SELECT a.id                                            AS athlete_id,
       btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
       a.fin_code,
       a.is_staff,
       (c.athlete_id IS NOT NULL)                      AS ha_password
FROM athletes a
LEFT JOIN athlete_credentials c ON c.athlete_id = a.id
WHERE a.is_deleted = FALSE
  AND lower(btrim(a.email)) = %s
  AND a.birth_date = %s
LIMIT 1
"""

# Crea o sostituisce la password. %s: athlete_id, user_id, hash, must_change,
#                                    user_id (per la modifica)
CREDENTIALS_UPSERT_SQL = """
INSERT INTO athlete_credentials (athlete_id, creation_user_id, password_hash,
                                 must_change, is_enabled)
VALUES (%s, %s, %s, %s, TRUE)
ON CONFLICT (athlete_id) DO UPDATE SET
    password_hash                   = EXCLUDED.password_hash,
    must_change                     = EXCLUDED.must_change,
    is_enabled                      = TRUE,
    failed_attempts                 = 0,
    locked_until_utc                = NULL,
    last_modification_utc_date_time = (now() AT TIME ZONE 'utc'),
    last_modification_user_id       = %s
"""

# %s: athlete_id
CREDENTIALS_OK_SQL = """
UPDATE athlete_credentials
   SET failed_attempts  = 0,
       locked_until_utc = NULL,
       last_login_utc   = (now() AT TIME ZONE 'utc')
 WHERE athlete_id = %s
"""

# Tentativo sbagliato: conta e, superata la soglia, blocca per qualche minuto.
# %s: soglia, minuti, athlete_id
CREDENTIALS_FAIL_SQL = """
UPDATE athlete_credentials
   SET failed_attempts  = failed_attempts + 1,
       locked_until_utc = CASE WHEN failed_attempts + 1 >= %s
                               THEN (now() AT TIME ZONE 'utc') + make_interval(mins => %s)
                               ELSE locked_until_utc END
 WHERE athlete_id = %s
RETURNING failed_attempts,
          (locked_until_utc AT TIME ZONE 'UTC' AT TIME ZONE 'Europe/Rome') AS bloccato_fino
"""

# %s: athlete_id
CREDENTIALS_DELETE_SQL = "DELETE FROM athlete_credentials WHERE athlete_id = %s"

# %s: is_enabled, user_id, athlete_id
CREDENTIALS_ENABLE_SQL = """
UPDATE athlete_credentials
   SET is_enabled                      = %s,
       failed_attempts                 = 0,
       locked_until_utc                = NULL,
       last_modification_utc_date_time = (now() AT TIME ZONE 'utc'),
       last_modification_user_id       = %s
 WHERE athlete_id = %s
"""

# Stato per l'anagrafica. %s: athlete_id
CREDENTIALS_STATE_SQL = """
SELECT c.athlete_id, c.must_change, c.failed_attempts, c.is_enabled,
       (c.locked_until_utc > (now() AT TIME ZONE 'utc'))                  AS bloccato,
       (c.locked_until_utc AT TIME ZONE 'UTC' AT TIME ZONE 'Europe/Rome') AS bloccato_fino,
       (c.last_login_utc   AT TIME ZONE 'UTC' AT TIME ZONE 'Europe/Rome') AS ultimo_accesso,
       (c.creation_utc_date_time AT TIME ZONE 'UTC' AT TIME ZONE 'Europe/Rome') AS creata_il
FROM athlete_credentials c
WHERE c.athlete_id = %s
"""

# Quante credenziali attive ci sono, per il riepilogo in Gestione.
CREDENTIALS_COUNT_SQL = """
SELECT count(*)                                  AS con_password,
       count(*) FILTER (WHERE is_enabled)        AS abilitate,
       count(*) FILTER (WHERE must_change)       AS da_cambiare
FROM athlete_credentials
"""


# ══════════════════════════════════════════════════════════════════
# Risultati di una manifestazione
# ══════════════════════════════════════════════════════════════════

# Tutte le nostre gare di una manifestazione, con gli iscritti e i tempi.
# Ci sono anche le staffette (una riga per frazionista, tutte con il tempo
# della squadra) e gli iscritti senza tempo, che in un elenco di gara sono
# un'informazione: squalificato, ritirato o non partito.
# L'ordine: prima le individuali, poi le staffette; dentro ogni gruppo per
# stile e distanza, e dentro la gara dal tempo migliore. La distanza va
# ordinata a numero, ma "4x50" non e' un numero: il CASE tiene separati i
# due casi, cosi' il cast non vede mai una stringa con la x.
# %s: comp_id
COMPETITION_RESULTS_SQL = """
SELECT
    s.name                                           AS stroke,
    d.type                                           AS distance,
    re.is_relay,
    CASE WHEN d.type ~ '^[0-9]+$' THEN (d.type)::int
         WHEN d.type ~ '^[0-9]+x[0-9]+$' THEN (split_part(d.type, 'x', 2))::int
         ELSE 999999 END                             AS dist_num,
    r.pool_length,
    r.id                                             AS race_id,
    r.name                                           AS gara,
    r.race_date,
    r.session,
    r.race_order,
    """ + SESSIONE_LABEL + """                     AS sessione,
    a.id                                             AS athlete_id,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
    CASE WHEN a.sex THEN 'M' ELSE 'F' END            AS sex,
    EXTRACT(YEAR FROM a.birth_date)::int             AS birth_year,
    EXTRACT(EPOCH FROM ar.final_time)::float         AS time_sec,
    ar.fin_score,
    co.start_date                                    AS comp_date,
    co.is_fin
FROM athlete_races ar
JOIN races        r  ON r.id  = ar.race_id        AND r.is_deleted = FALSE
JOIN competitions co ON co.id = r.competition_id  AND co.is_deleted = FALSE
JOIN race_events  re ON re.id = r.race_event_id   AND re.is_deleted = FALSE
JOIN strokes      s  ON s.id  = re.stroke_id      AND s.is_deleted  = FALSE
JOIN distances    d  ON d.id  = re.distance_id    AND d.is_deleted  = FALSE
JOIN athletes     a  ON a.id  = ar.athlete_id
WHERE r.competition_id = %s
  AND ar.is_deleted   = FALSE
ORDER BY """ + ORDINE_PROGRAMMA + """, re.is_relay, s.name, dist_num,
         r.pool_length,
         EXTRACT(EPOCH FROM ar.final_time) NULLS LAST,
         btrim(a.last_name), btrim(a.first_name)
"""

# Lo storico che serve a dire, di ogni tempo di una manifestazione, se e' un
# personale, il migliore delle ultime stagioni o il primo in quella gara. La
# query non decide niente: porta i numeri, e la regola la applica
# data.esito_tempo(), che cosi' si prova senza database.
#
# Per ogni tempo individuale della manifestazione (`qui`) si guarda lo
# storico dello stesso atleta nella stessa gara e vasca (`storia`), nelle
# manifestazioni iniziate PRIMA di questa: la condizione sulla data esclude
# gia' la manifestazione stessa, anche quando dura piu' giorni, perche' la
# data che conta e' l'inizio della manifestazione e non quello della gara.
#
# "Stessa gara" vuol dire stessi nome dello stile, distanza e vasca: e' la
# chiave di PB_SQL e ALLTIME_PB_SQL, presa uguale apposta, cosi' il personale
# che si vede qui non puo' contraddire quello della Scheda atleta. Per lo
# stesso motivo il marcatore /*FIN*/ sta sulla JOIN dello storico e solo li':
# con il filtro FIN acceso contano solo le manifestazioni ufficiali, come in
# Scheda. La manifestazione stessa ha un alias suo (`questa`), cosi' il
# filtro non la tocca.
#
# Staffette escluse: il tempo e' della squadra, non dell'atleta.
# %s: comp_id, inizio della finestra recente, inizio della finestra recente
COMPETITION_HISTORY_SQL = """
WITH qui AS (
    SELECT
        r.id                                     AS race_id,
        ar.athlete_id,
        s.name                                   AS stroke,
        d.type                                   AS distance,
        r.pool_length,
        EXTRACT(EPOCH FROM ar.final_time)::float AS time_sec,
        questa.start_date
    FROM athlete_races ar
    JOIN races        r      ON r.id = ar.race_id
                            AND r.is_deleted = FALSE
    JOIN competitions questa ON questa.id = r.competition_id
                            AND questa.is_deleted = FALSE
    JOIN race_events  re     ON re.id = r.race_event_id
                            AND re.is_deleted = FALSE
    JOIN strokes      s      ON s.id = re.stroke_id  AND s.is_deleted = FALSE
    JOIN distances    d      ON d.id = re.distance_id AND d.is_deleted = FALSE
    WHERE r.competition_id = %s
      AND ar.is_deleted   = FALSE
      AND ar.final_time  IS NOT NULL
      AND re.is_relay     = FALSE
),
storia AS (
    SELECT
        ar.athlete_id,
        s.name                                   AS stroke,
        d.type                                   AS distance,
        r.pool_length,
        co.start_date,
        EXTRACT(EPOCH FROM ar.final_time)::float AS time_sec
    FROM athlete_races ar
    JOIN races        r  ON r.id  = ar.race_id       AND r.is_deleted = FALSE
    JOIN competitions co ON co.id = r.competition_id AND co.is_deleted = FALSE /*FIN*/
    JOIN race_events  re ON re.id = r.race_event_id  AND re.is_deleted = FALSE
    JOIN strokes      s  ON s.id  = re.stroke_id     AND s.is_deleted  = FALSE
    JOIN distances    d  ON d.id  = re.distance_id   AND d.is_deleted  = FALSE
    WHERE ar.is_deleted   = FALSE
      AND ar.final_time  IS NOT NULL
      AND re.is_relay     = FALSE
      AND ar.athlete_id IN (SELECT athlete_id FROM qui)
)
SELECT
    q.race_id,
    q.athlete_id,
    q.time_sec,
    MIN(st.time_sec)                                    AS best_prima,
    COUNT(st.time_sec)                                  AS n_prima,
    MIN(st.time_sec)   FILTER (WHERE st.start_date >= %s::date) AS best_recente,
    COUNT(st.time_sec) FILTER (WHERE st.start_date >= %s::date) AS n_recente
FROM qui q
LEFT JOIN storia st
       ON st.athlete_id  = q.athlete_id
      AND st.stroke      = q.stroke
      AND st.distance    = q.distance
      AND st.pool_length = q.pool_length
      AND st.start_date  < q.start_date
GROUP BY q.race_id, q.athlete_id, q.time_sec
"""


# ══════════════════════════════════════════════════════════════════
# Preferiti
# ══════════════════════════════════════════════════════════════════
# La stella accanto a un atleta. Prima viveva solo in `st.session_state`,
# quindi spariva a ogni nuova sessione: su Community Cloud basta che l'app
# vada in pausa. Adesso sta a database, legata a chi l'ha messa.
#
#   CREATE TABLE athlete_favorites (
#       athlete_id             integer NOT NULL REFERENCES athletes(id),
#       favorite_athlete_id    integer NOT NULL REFERENCES athletes(id),
#       creation_utc_date_time timestamp NOT NULL DEFAULT (now() AT TIME ZONE 'utc'),
#       creation_user_id       integer NOT NULL,
#       PRIMARY KEY (athlete_id, favorite_athlete_id)
#   );
#
# `athlete_id` e' chi mette la stella, `favorite_athlete_id` chi la riceve.
# La chiave primaria sulla coppia fa due mestieri: impedisce il doppione e
# serve da indice per la lettura, che parte sempre da chi guarda.
#
# Niente `is_deleted`, a differenza del resto dello schema: una stella tolta
# non ha nessun valore storico e tenerne traccia vorrebbe solo dire righe
# morte da saltare a ogni lettura. Si cancella davvero, come il registro
# accessi che si svuota.

# I preferiti di un atleta, con il nome di chi e' stato scelto: l'elenco
# serve sempre insieme ai nomi, e una JOIN qui evita di incrociarli in
# pagina. Chi e' stato disattivato in anagrafica resta, con il suo flag:
# un preferito non sparisce perche' ha smesso di gareggiare.
# %s: athlete_id di chi guarda
FAVORITES_SQL = """
SELECT
    f.favorite_athlete_id                            AS athlete_id,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS full_name,
    a.is_deleted                                     AS inattivo,
    f.creation_utc_date_time                         AS da_quando
FROM athlete_favorites f
JOIN athletes a ON a.id = f.favorite_athlete_id
WHERE f.athlete_id = %s
ORDER BY btrim(a.last_name), btrim(a.first_name)
"""

# Mette la stella. L'ON CONFLICT rende l'operazione ripetibile: due click
# ravvicinati, o due schede aperte, non devono dare un errore di chiave.
# %s: athlete_id di chi guarda, athlete_id preferito, user_id tecnico
FAVORITE_INSERT_SQL = """
INSERT INTO athlete_favorites (athlete_id, favorite_athlete_id, creation_user_id)
VALUES (%s, %s, %s)
ON CONFLICT (athlete_id, favorite_athlete_id) DO NOTHING
"""

# Toglie la stella. %s: athlete_id di chi guarda, athlete_id preferito
FAVORITE_DELETE_SQL = """
DELETE FROM athlete_favorites
WHERE athlete_id = %s AND favorite_athlete_id = %s
"""


# ══════════════════════════════════════════════════════════════════
# Circuito Aquasport (Cerca > Aquasport, Gestione > Aquasport)
# ══════════════════════════════════════════════════════════════════
# La tabella aquasport_risultati nasce con migrazioni/2026-11-30_aquasport_
# risultati.sql e ha una riga per partenza di tutte le societa'. Fra il push
# e la migrazione la tabella non c'e': le pagine lo chiedono al catalogo
# prima di leggerla (AQUASPORT_TABELLA_SQL) e, se manca, lo dicono invece
# di cadere. Le altre pagine non la nominano mai.

AQUASPORT_TABELLA_SQL = """
SELECT 1
FROM information_schema.tables
WHERE table_schema = 'public'
  AND table_name   = 'aquasport_risultati'
"""

# Le giornate del circuito, di tutte le stagioni: manifestazioni attive, non
# FIN, col nome che corrisponde all'espressione di aquasport.NOME_GIORNATA,
# piu' quelle che hanno righe caricate anche se il nome non corrisponde.
# Numero e stagione li calcola aquasport.py dalle date.
# %s: espressione regolare, elenco degli id con righe caricate (int[])
AQUASPORT_GIORNATE_SQL = """
SELECT
    c.id                AS comp_id,
    c.start_date,
    c.end_date,
    btrim(c.type)       AS nome,
    c.website_link,
    c.pdf_link,
    (SELECT min(r.pool_length) FROM races r
      WHERE r.competition_id = c.id AND r.is_deleted = FALSE) AS vasca
FROM competitions c
WHERE c.is_deleted = FALSE
  AND ((c.is_fin = FALSE AND c.type ~* %s) OR c.id = ANY(%s::int[]))
ORDER BY c.start_date, c.id
"""

# Quante righe ha ogni giornata caricata, e quando e' stata caricata.
AQUASPORT_CARICATE_SQL = """
SELECT
    competition_id               AS comp_id,
    count(*)                     AS righe,
    max(creation_utc_date_time)  AS caricata_utc
FROM aquasport_risultati
GROUP BY competition_id
"""

# Le partenze di un gruppo di giornate, col nome d'anagrafica dei nostri.
# Il tempo esce in secondi, come in tutte le altre query dell'app.
# %s: elenco degli id delle giornate (int[])
AQUASPORT_RISULTATI_SQL = """
SELECT
    ar.id,
    ar.competition_id,
    ar.riga,
    ar.gara,
    ar.fase,
    ar.sesso,
    ar.is_relay,
    ar.posizione_ufficiale,
    ar.atleta,
    ar.anno,
    ar.categoria,
    ar.societa,
    EXTRACT(EPOCH FROM ar.tempo)::numeric(10,2)     AS tempo_sec,
    ar.esito,
    ar.pos_assoluta,
    ar.punti_assoluta,
    ar.pos_categoria,
    ar.punti_categoria,
    ar.athlete_id,
    btrim(a.last_name) || ' ' || btrim(a.first_name) AS nome_anagrafica,
    a.fin_code
FROM aquasport_risultati ar
LEFT JOIN athletes a ON a.id = ar.athlete_id
WHERE ar.competition_id = ANY(%s::int[])
ORDER BY ar.competition_id, ar.riga
"""

# La nostra societa': quella della maggior parte degli atleti attivi, la
# stessa regola che usa l'anagrafica per proporla ai nuovi tesserati.
# Serve a riconoscere le nostre righe nel file, dove la societa' e' testo.
AQUASPORT_CLUB_SQL = """
SELECT c.id AS company_id, btrim(c.name) AS name
FROM athletes a
JOIN companies c ON c.id = a.company_id
WHERE a.is_deleted = FALSE
GROUP BY c.id, c.name
ORDER BY count(*) DESC, c.id
LIMIT 1
"""

# Tutta l'anagrafica, attivi e no, per agganciare le righe del file: a gara
# ci vanno anche i tesserati disattivati (i propaganda, per esempio).
AQUASPORT_ANAGRAFICA_SQL = """
SELECT
    a.id                                   AS athlete_id,
    btrim(a.last_name)                     AS last_name,
    btrim(a.first_name)                    AS first_name,
    EXTRACT(YEAR FROM a.birth_date)::int   AS birth_year,
    a.fin_code,
    a.is_deleted
FROM athletes a
"""

# Sostituisce le righe di una giornata con quelle del file, in un'istruzione
# sola: o passa tutto o non passa niente, anche con la connessione in
# autocommit. La DELETE vede solo le righe che c'erano prima (stessa
# fotografia del database per tutta l'istruzione), quindi non tocca quelle
# appena inserite. Senza chiavi uniche oltre a id: con due sotto-istruzioni
# che scrivono la stessa tabella l'ordine di esecuzione non e' garantito, e
# un vincolo sulla coppia (giornata, riga) potrebbe scattare a vuoto.
# %s: comp_id, user_id tecnico, comp_id, righe (jsonb)
AQUASPORT_SOSTITUISCI_SQL = """
WITH via AS (
    DELETE FROM aquasport_risultati
    WHERE competition_id = %s
    RETURNING 1
), nuove AS (
    INSERT INTO aquasport_risultati (
        creation_user_id, competition_id, riga, gara, fase, sesso, is_relay,
        posizione_ufficiale, atleta, anno, categoria, societa, tempo, esito,
        pos_assoluta, punti_assoluta, pos_categoria, punti_categoria,
        athlete_id)
    SELECT %s, %s, x.riga, x.gara, x.fase, x.sesso, x.is_relay,
           x.posizione_ufficiale, x.atleta, x.anno, x.categoria, x.societa,
           x.tempo::time, x.esito, x.pos_assoluta, x.punti_assoluta,
           x.pos_categoria, x.punti_categoria, x.athlete_id
    FROM jsonb_to_recordset(%s::jsonb) AS x(
        riga smallint, gara varchar, fase varchar, sesso char(1),
        is_relay boolean, posizione_ufficiale smallint, atleta varchar,
        anno smallint, categoria varchar, societa varchar, tempo text,
        esito varchar, pos_assoluta smallint, punti_assoluta numeric,
        pos_categoria smallint, punti_categoria numeric, athlete_id integer)
    RETURNING 1
)
SELECT (SELECT count(*) FROM via)   AS tolte,
       (SELECT count(*) FROM nuove) AS inserite
"""
