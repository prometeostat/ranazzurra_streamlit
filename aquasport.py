"""
aquasport.py — circuito Aquasport: il file dei risultati e le classifiche.

Qui non c'e' Streamlit e non c'e' database: solo la lettura del file, il
confronto con l'anagrafica e il conto delle classifiche, cosi' si provano
con l'Excel vero senza far partire niente.

La regola di fondo: **i punti non li calcola l'app**. Arrivano gia' fatti
nel file di ogni giornata (posizione e punti in classifica assoluta e in
classifica di categoria, riga per riga) e qui si sommano soltanto. Nessun
articolo del regolamento sta in questo modulo: se un giorno l'organizzatore
pubblica i punti ufficiali, cambia il file e non il codice. Il totale di una
riga e' punti assoluta piu' punti categoria: e' la formula della colonna
Punti totali del file della 1a giornata 2026, verificata su 308 righe su
308, e il controllo lo rifa' `leggi_excel` su ogni file che ha la colonna.

Decisioni di Mirko del 30/11/2026:
  - a database vanno tutte le partenze di tutte le societa';
  - i punti delle staffette contano per la societa' e non per la classifica
    individuale dei nostri atleti;
  - le giornate del circuito si riconoscono dal nome (vedi NOME_GIORNATA),
    in ordine di data: nessuna data e nessun numero di giornate nel codice;
  - pari merito in classifica come nelle Classifiche (14/10/2026): stessa
    posizione e numerazione senza buchi, 1, 1, 2; a parita' di punti
    l'ordine alfabetico, che e' quello del foglio Atleti del file.
"""
from __future__ import annotations

import datetime as _dt
import io
import math
import re
import unicodedata
from dataclasses import dataclass, field

import pandas as pd

# Come si riconosce una giornata del circuito: manifestazione non FIN con
# questa espressione nel nome, maiuscole o minuscole. A database il nome e'
# scritto ogni volta in modo diverso (Aquasport, AQUASPORT, Acquasport) e
# questa forma li prende tutti, dal 2013 a oggi. E' l'unica cosa
# "configurata" della sezione e vale sia in Postgres (~*) sia qui (re.I).
NOME_GIORNATA = r"ac?quasport"

# Il foglio che si cerca per primo; se manca, il primo che ha le colonne.
FOGLIO = "Dettaglio"

# Intestazioni accettate, gia' normalizzate (vedi norm): la prima e' quella
# del file della 1a giornata 2026.
COLONNE: dict[str, tuple[str, ...]] = {
    "gara": ("GARA",),
    "fase": ("TURNO", "FASE"),
    "sesso": ("SESSO",),
    "posizione_ufficiale": ("POS UFF", "POSIZIONE UFFICIALE", "POS"),
    "atleta": ("ATLETA", "NOME"),
    "anno": ("ANNO",),
    "categoria": ("CAT", "CATEGORIA"),
    "societa": ("SOCIETA",),
    "tempo": ("TEMPO",),
    "pos_assoluta": ("POS ASSOLUTA",),
    "punti_assoluta": ("PUNTI ASSOLUTA",),
    "pos_categoria": ("POS CATEGORIA",),
    "punti_categoria": ("PUNTI CATEGORIA",),
    "totale": ("PUNTI TOTALI", "TOTALE"),
}
OBBLIGATORIE = ("gara", "sesso", "atleta", "societa", "tempo",
                "punti_assoluta", "punti_categoria")

SESSI = {
    "F": "F", "FEMMINE": "F", "FEMMINILE": "F", "DONNE": "F",
    "M": "M", "MASCHI": "M", "MASCHILE": "M", "UOMINI": "M",
    "X": "X", "MISTI": "X", "MISTA": "X", "MISTO": "X", "MIXED": "X",
}
ETICHETTA_SESSO = {"F": "femmine", "M": "maschi", "X": "mista"}

# Una staffetta si riconosce dalla gara: 4x50, 8x50, 4 x 100...
_STAFFETTA = re.compile(r"\d+\s*[x×]\s*\d+|staff", re.I)
# Il codice FIN fra parentesi in coda al nome, come nel file della 1a
# giornata per le due Casagrande Camilla, uguali per nome e anno.
_CODICE_FIN = re.compile(r"\((\d{5,8})\)\s*$")
_DATA = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b")
_TEMPO = re.compile(r"^(?:(\d{1,2}):)?(?:(\d{1,2}):)?(\d{1,2})(?:[.,](\d{1,3}))?$")

TOLLERANZA = 0.005          # sui punti: decimali, non virgola mobile
CAMPI_RIGA = ("riga", "gara", "fase", "sesso", "is_relay",
              "posizione_ufficiale", "atleta", "anno", "categoria", "societa",
              "tempo", "esito", "pos_assoluta", "punti_assoluta",
              "pos_categoria", "punti_categoria", "athlete_id")


# ══════════════════════════════════════════════════════════════════
# Piccoli attrezzi
# ══════════════════════════════════════════════════════════════════

def norm(testo) -> str:
    """Maiuscolo, senza accenti, solo lettere e cifre separate da uno spazio.

    "Solda' Valentina", "SOLDÀ VALENTINA" e "solda valentina" diventano la
    stessa cosa, e cosi' "SOLERò SSD ARL" e "SOLERO SSD ARL".
    """
    if testo is None or (isinstance(testo, float) and math.isnan(testo)):
        return ""
    s = unicodedata.normalize("NFKD", str(testo))
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"[^0-9A-Za-z]+", " ", s.upper())
    return " ".join(s.split())


def _vuoto(v) -> bool:
    if v is None:
        return True
    if isinstance(v, float) and math.isnan(v):
        return True
    return isinstance(v, str) and v.strip() in ("", "-", "—")


def _numero(v) -> float:
    """Punti: cella vuota vale zero, come nei riepiloghi dove chi non fa
    punti ha la colonna vuota. Il testo con la virgola si accetta."""
    if _vuoto(v):
        return 0.0
    if isinstance(v, bool):
        raise ValueError(v)
    if isinstance(v, (int, float)):
        return float(v)
    return float(str(v).strip().replace(",", "."))


def _intero(v) -> int | None:
    if _vuoto(v):
        return None
    if isinstance(v, bool):
        raise ValueError(v)
    if isinstance(v, int):
        return v
    f = float(str(v).strip().replace(",", ".")) if isinstance(v, str) else float(v)
    if f != int(f):
        raise ValueError(v)
    return int(f)


def centesimi(secondi) -> int | None:
    if secondi is None or (isinstance(secondi, float) and math.isnan(secondi)):
        return None
    return int(round(float(secondi) * 100))


def _tempo(v) -> tuple[int | None, str | None]:
    """(centesimi, esito). '00:29.8' -> (2980, None), 'ASS' -> (None, 'ASS')."""
    if isinstance(v, _dt.time):
        sec = v.hour * 3600 + v.minute * 60 + v.second + v.microsecond / 1e6
        return centesimi(sec), None
    if isinstance(v, _dt.timedelta):
        return centesimi(v.total_seconds()), None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        # Un numero puro e' una frazione di giorno (formato ora di Excel).
        return centesimi(float(v) * 86400), None
    testo = str(v or "").strip()
    if re.fullmatch(r"[A-Za-z]{1,5}", testo):
        return None, testo.upper()
    m = _TEMPO.match(testo)
    if not m:
        raise ValueError(testo)
    a, b, s, frazione = m.groups()
    if b is not None:            # h:mm:ss
        ore, minuti = int(a), int(b)
    else:                        # mm:ss oppure ss
        ore, minuti = 0, int(a or 0)
    frazione = (frazione or "0").ljust(3, "0")[:3]
    millesimi = (ore * 3600 + minuti * 60 + int(s)) * 1000 + int(frazione)
    return (millesimi + 5) // 10, None


def tempo_sql(cent: int | None) -> str | None:
    """Centesimi -> 'HH:MM:SS.cc', la forma che Postgres non fraintende."""
    if cent is None:
        return None
    ore, resto = divmod(int(cent), 360000)
    minuti, resto = divmod(resto, 6000)
    secondi, cc = divmod(resto, 100)
    return f"{ore:02d}:{minuti:02d}:{secondi:02d}.{cc:02d}"


def is_staffetta(gara) -> bool:
    return bool(_STAFFETTA.search(str(gara or "")))


def fmt_punti(v) -> str:
    """827 -> '827', 30.5 -> '30,5', 8.333 -> '8,33'. Alla virgola."""
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return "—"
    v = round(float(v), 2)
    if abs(v - round(v)) < TOLLERANZA:
        return str(int(round(v)))
    return f"{v:.2f}".rstrip("0").replace(".", ",")


def senza_codice(nome: str) -> str:
    return _CODICE_FIN.sub("", str(nome or "")).strip()


# ══════════════════════════════════════════════════════════════════
# Lettura del file
# ══════════════════════════════════════════════════════════════════

@dataclass
class Lettura:
    righe: list[dict] = field(default_factory=list)
    errori: list[str] = field(default_factory=list)
    avvisi: list[str] = field(default_factory=list)
    foglio: str = ""
    date: list[_dt.date] = field(default_factory=list)

    @property
    def buona(self) -> bool:
        return not self.errori and bool(self.righe)


def _mappa(intestazione) -> dict[str, int]:
    """Nome canonico -> indice di colonna, dalle intestazioni del foglio."""
    trovate: dict[str, int] = {}
    normali = [norm(h) for h in intestazione]
    for chiave, alias in COLONNE.items():
        for i, h in enumerate(normali):
            if h in alias and chiave not in trovate:
                trovate[chiave] = i
                break
    return trovate


def leggi_righe(intestazione, valori, foglio: str = "") -> Lettura:
    """Il cuore della lettura, separato dal file per poterlo provare a mano.

    `intestazione` e' la prima riga del foglio, `valori` le altre, gia' come
    valori (non formule). Le righe del tutto vuote si saltano.
    """
    esito = Lettura(foglio=foglio)
    mappa = _mappa(intestazione)
    mancano = [c for c in OBBLIGATORIE if c not in mappa]
    if mancano:
        esito.errori.append(
            "Mancano le colonne " + ", ".join(mancano)
            + (f" nel foglio {foglio}" if foglio else "") + ".")
        return esito

    def cella(riga, chiave):
        i = mappa.get(chiave)
        return riga[i] if i is not None and i < len(riga) else None

    senza_totale = 0
    for n, riga in enumerate(valori, start=2):
        if all(_vuoto(v) for v in riga):
            continue
        dove = f"riga {n}"
        gara = str(cella(riga, "gara") or "").strip()
        atleta = str(cella(riga, "atleta") or "").strip()
        societa = str(cella(riga, "societa") or "").strip()
        if not gara or not atleta or not societa:
            esito.errori.append(f"{dove}: gara, atleta e societa' sono obbligatori.")
            continue
        sesso = SESSI.get(norm(cella(riga, "sesso")))
        if sesso is None:
            esito.errori.append(f"{dove}: sesso '{cella(riga, 'sesso')}' non riconosciuto.")
            continue
        try:
            cent, codice = _tempo(cella(riga, "tempo"))
        except ValueError:
            esito.errori.append(f"{dove}: tempo '{cella(riga, 'tempo')}' non leggibile.")
            continue
        try:
            p_ass = _numero(cella(riga, "punti_assoluta"))
            p_cat = _numero(cella(riga, "punti_categoria"))
            anno = _intero(cella(riga, "anno"))
            pos_uff = _intero(cella(riga, "posizione_ufficiale"))
            pos_ass = _intero(cella(riga, "pos_assoluta"))
            pos_cat = _intero(cella(riga, "pos_categoria"))
        except (TypeError, ValueError):
            esito.errori.append(f"{dove}: un numero (punti, anno o posizione) "
                                "non e' leggibile.")
            continue
        if p_ass < 0 or p_cat < 0:
            esito.errori.append(f"{dove}: punti negativi.")
            continue
        if "totale" in mappa:
            tot = cella(riga, "totale")
            if _vuoto(tot) or (isinstance(tot, str) and tot.startswith("=")):
                senza_totale += 1
            else:
                try:
                    if abs(_numero(tot) - (p_ass + p_cat)) > TOLLERANZA:
                        esito.errori.append(
                            f"{dove}: totale {fmt_punti(_numero(tot))} diverso da "
                            f"assoluta piu' categoria ({fmt_punti(p_ass + p_cat)}).")
                        continue
                except ValueError:
                    esito.errori.append(f"{dove}: totale non leggibile.")
                    continue
        if codice and (p_ass or p_cat):
            esito.avvisi.append(f"{dove}: {atleta} ha esito {codice} ma prende "
                                f"{fmt_punti(p_ass + p_cat)} punti.")
        fase = str(cella(riga, "fase") or "").strip() or None
        categoria = str(cella(riga, "categoria") or "").strip() or None
        esito.righe.append({
            "riga": len(esito.righe) + 1,
            "gara": gara, "fase": fase, "sesso": sesso,
            "is_relay": is_staffetta(gara),
            "posizione_ufficiale": pos_uff,
            "atleta": atleta, "anno": anno, "categoria": categoria,
            "societa": societa,
            "tempo": cent, "esito": codice,
            "pos_assoluta": pos_ass, "punti_assoluta": p_ass,
            "pos_categoria": pos_cat, "punti_categoria": p_cat,
            "athlete_id": None,
        })
    if senza_totale:
        esito.avvisi.append(
            f"{senza_totale} righe senza il valore del totale (formula mai "
            "calcolata): il controllo assoluta piu' categoria su quelle righe "
            "non si e' potuto fare.")
    if not esito.righe and not esito.errori:
        esito.errori.append("Il foglio non ha righe di risultati.")
    doppie = _doppie(esito.righe)
    if doppie:
        esito.avvisi.append(f"{doppie} righe ripetute identiche nel file.")
    return esito


def _doppie(righe: list[dict]) -> int:
    viste, doppie = set(), 0
    for r in righe:
        k = _chiave_riga(r, con_atleta_id=False)
        doppie += k in viste
        viste.add(k)
    return doppie


def leggi_excel(sorgente) -> Lettura:
    """Legge il foglio dei risultati da un .xlsx (percorso, bytes o file).

    Si apre con i valori calcolati (data_only): le colonne con formula, come
    Punti totali, danno il valore salvato da Excel. Le date in testa ai fogli
    (es. "Conegliano 29/11/2026") si raccolgono per il controllo sulla
    giornata scelta.
    """
    import openpyxl

    if isinstance(sorgente, (bytes, bytearray)):
        sorgente = io.BytesIO(sorgente)
    try:
        wb = openpyxl.load_workbook(sorgente, data_only=True, read_only=True)
    except Exception as err:                       # file rotto o non xlsx
        return Lettura(errori=[f"Il file non si apre come Excel ({err})."])

    date: list[_dt.date] = []
    scelto = None
    for ws in wb.worksheets:
        for riga in ws.iter_rows(min_row=1, max_row=3, values_only=True):
            for v in riga:
                for g, m, a in _DATA.findall(str(v or "")):
                    try:
                        date.append(_dt.date(int(a), int(m), int(g)))
                    except ValueError:
                        pass
    candidati = sorted(wb.worksheets, key=lambda w: norm(w.title) != norm(FOGLIO))
    for ws in candidati:
        prima = next(ws.iter_rows(min_row=1, max_row=1, values_only=True), ())
        if all(c in _mappa(prima) for c in OBBLIGATORIE):
            scelto = ws
            break
    if scelto is None:
        wb.close()
        return Lettura(errori=[
            f"Nessun foglio con le colonne dei risultati (cercato prima "
            f"'{FOGLIO}'). Servono: " + ", ".join(OBBLIGATORIE) + "."],
            date=sorted(set(date)))
    righe = list(scelto.iter_rows(values_only=True))
    wb.close()
    esito = leggi_righe(righe[0], righe[1:], foglio=scelto.title)
    esito.date = sorted(set(date))
    return esito


# ══════════════════════════════════════════════════════════════════
# Aggancio all'anagrafica
# ══════════════════════════════════════════════════════════════════

def e_nostra(societa, club: str | None) -> bool:
    return bool(club) and norm(societa) == norm(club)


def aggancia(righe: list[dict], anagrafica: pd.DataFrame,
             club: str | None) -> list[str]:
    """Mette athlete_id sulle righe individuali della nostra societa'.

    Prima il codice FIN fra parentesi in coda al nome, se c'e'; poi nome e
    cognome normalizzati piu' l'anno di nascita, in tutte e due gli ordini.
    Si cerca anche fra i non attivi: a gara ci vanno pure loro. Un nome che
    corrisponde a due atleti non si aggancia a caso: resta senza e lo si
    dice. Restituisce gli avvisi. Modifica `righe` sul posto.
    """
    avvisi: list[str] = []
    if not club:
        avvisi.append("Non so qual e' la nostra societa' in anagrafica: "
                      "nessun atleta agganciato.")
        return avvisi
    an = anagrafica.copy()
    for c in ("athlete_id", "fin_code", "birth_year"):
        an[c] = pd.to_numeric(an.get(c), errors="coerce")
    an["cn"] = (an["last_name"].map(norm) + " " + an["first_name"].map(norm)).str.strip()
    an["nc"] = (an["first_name"].map(norm) + " " + an["last_name"].map(norm)).str.strip()
    per_codice = {int(r.fin_code): int(r.athlete_id)
                  for r in an.dropna(subset=["fin_code"]).itertuples()}

    mancanti: dict[str, int] = {}
    ambigui: dict[str, int] = {}
    for r in righe:
        r["athlete_id"] = None
        if r.get("is_relay") or not e_nostra(r.get("societa"), club):
            continue
        m = _CODICE_FIN.search(str(r["atleta"]))
        if m and int(m.group(1)) in per_codice:
            r["athlete_id"] = per_codice[int(m.group(1))]
            continue
        nome = norm(senza_codice(r["atleta"]))
        anno = r.get("anno")
        trovati = an[(an["cn"] == nome)]
        if trovati.empty:
            trovati = an[(an["nc"] == nome)]
        if anno is not None:
            trovati = trovati[trovati["birth_year"] == anno]
        chi = f"{r['atleta']}" + (f" ({anno})" if anno else "")
        if len(trovati) == 1:
            r["athlete_id"] = int(trovati["athlete_id"].iloc[0])
        elif trovati.empty:
            mancanti[chi] = mancanti.get(chi, 0) + 1
        else:
            ambigui[chi] = ambigui.get(chi, 0) + 1
    if mancanti:
        avvisi.append("Non trovati in anagrafica: " + ", ".join(sorted(mancanti))
                      + ". Restano in classifica col nome del file.")
    if ambigui:
        avvisi.append("Piu' atleti con lo stesso nome e anno: "
                      + ", ".join(sorted(ambigui))
                      + ". Non agganciati; nel file si distinguono mettendo il "
                        "codice FIN fra parentesi dopo il nome.")
    return avvisi


# ══════════════════════════════════════════════════════════════════
# Confronto per il caricamento: stesso contenuto, niente da scrivere
# ══════════════════════════════════════════════════════════════════

def _chiave_riga(r: dict, con_atleta_id: bool = True) -> tuple:
    def i(v):
        return None if v is None or (isinstance(v, float) and math.isnan(v)) else int(v)

    def t(v):
        return None if _vuoto(v) else str(v).strip()

    return (
        t(r.get("gara")), t(r.get("fase")), t(r.get("sesso")),
        bool(r.get("is_relay")), i(r.get("posizione_ufficiale")),
        t(r.get("atleta")), i(r.get("anno")), t(r.get("categoria")),
        t(r.get("societa")), i(r.get("tempo")), t(r.get("esito")),
        i(r.get("pos_assoluta")), round(float(r.get("punti_assoluta") or 0), 2),
        i(r.get("pos_categoria")), round(float(r.get("punti_categoria") or 0), 2),
        i(r.get("athlete_id")) if con_atleta_id else None,
    )


def impronta(righe: list[dict]) -> list[tuple]:
    """Il contenuto di una giornata, senza l'ordine delle righe: due file
    con le stesse partenze danno la stessa impronta anche se ordinati in
    modo diverso."""
    # repr come chiave: dentro una tupla ci sono None accanto a numeri e
    # testi, che fra loro non si ordinano; la rappresentazione si', ed e'
    # la stessa per due righe uguali.
    return sorted((_chiave_riga(r) for r in righe), key=repr)


def righe_da_db(df: pd.DataFrame) -> list[dict]:
    """Le righe gia' caricate, nella stessa forma di quelle lette dal file."""
    if df is None or df.empty:
        return []
    out = []
    for r in df.to_dict("records"):
        d = {k: r.get(k) for k in CAMPI_RIGA}
        d["tempo"] = centesimi(r.get("tempo_sec"))
        for k in ("punti_assoluta", "punti_categoria"):
            d[k] = float(r.get(k) or 0)
        out.append(d)
    return out


def per_sql(righe: list[dict]) -> list[dict]:
    """Le righe come le vuole la INSERT (jsonb_to_recordset)."""
    out = []
    for r in righe:
        d = {k: r.get(k) for k in CAMPI_RIGA}
        d["tempo"] = tempo_sql(r.get("tempo"))
        out.append(d)
    return out


# ══════════════════════════════════════════════════════════════════
# Giornate e stagioni
# ══════════════════════════════════════════════════════════════════

def stagione(giorno) -> int:
    """Anno d'inizio della stagione, che va da settembre ad agosto."""
    g = pd.Timestamp(giorno)
    return int(g.year if g.month >= 9 else g.year - 1)


def numera_giornate(giornate: pd.DataFrame) -> pd.DataFrame:
    """Le giornate di una stagione in ordine di data, numerate da 1.

    Il numero viene dall'ordine, non dal nome: a database ci sono "2^ G.ta",
    "4ª Giornata", "Ultima giornata" e quindi il nome non e' affidabile.
    """
    if giornate.empty:
        out = giornate.copy()
        out["numero"] = pd.Series(dtype="int64")
        return out
    out = giornate.copy()
    out["start_date"] = pd.to_datetime(out["start_date"])
    out = out.sort_values(["start_date", "comp_id"], kind="mergesort").reset_index(drop=True)
    out["numero"] = range(1, len(out) + 1)
    return out


def etichetta_giornata(r) -> str:
    quando = pd.Timestamp(r["start_date"]).strftime("%d/%m/%Y")
    return f"{int(r['numero'])}ª giornata · {quando}"


# ══════════════════════════════════════════════════════════════════
# Classifiche
# ══════════════════════════════════════════════════════════════════

def _con_totale(ris: pd.DataFrame) -> pd.DataFrame:
    d = ris.copy()
    for c in ("punti_assoluta", "punti_categoria"):
        d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0.0)
    d["totale"] = d["punti_assoluta"] + d["punti_categoria"]
    return d


def posizioni(punti: pd.Series) -> pd.Series:
    """Stessi punti, stessa posizione, numerazione senza buchi: 1, 1, 2.

    Il confronto e' sui centesimi di punto interi, non sui float: 7.5 + 7.5
    e 15 devono essere la stessa cosa.
    """
    cent = (pd.to_numeric(punti, errors="coerce").fillna(0) * 100).round().astype("int64")
    return cent.rank(method="dense", ascending=False).astype(int)


def _ordina(df: pd.DataFrame, nome: str) -> pd.DataFrame:
    """Punti a scendere, poi nome in ordine alfabetico; posizione accanto."""
    if df.empty:
        out = df.copy()
        out["posizione"] = pd.Series(dtype="int64")
        return out
    out = df.copy()
    out["_cent"] = (out["totale"] * 100).round().astype("int64")
    out["_alfa"] = out[nome].map(lambda s: norm(s).lower())
    out = out.sort_values(["_cent", "_alfa"], ascending=[False, True],
                          kind="mergesort").reset_index(drop=True)
    out["posizione"] = posizioni(out["totale"])
    return out.drop(columns=["_cent", "_alfa"])


def classifica_societa(ris: pd.DataFrame, giornate: pd.DataFrame,
                       fino_a: int | None = None,
                       club: str | None = None) -> pd.DataFrame:
    """Classifica di societa' della stagione, dopo la giornata `fino_a`.

    Somma dei punti di tutte le partenze, staffette comprese, giornata per
    giornata e in totale. Nient'altro: nessuno scarto, nessun bonus.
    `giornate` e' quella di numera_giornate; `fino_a` e' un numero di
    giornata (None = tutte). Le societa' si riconoscono dal nome
    normalizzato, cosi' "SOLERò SSD ARL" e "SOLERO SSD ARL" sono una.

    Colonne: posizione, societa, totale, per_giornata {comp_id: punti},
    partenze {comp_id: n}, nostra.
    """
    colonne = ["posizione", "societa", "totale", "per_giornata", "partenze", "nostra"]
    if ris is None or ris.empty or giornate.empty:
        return pd.DataFrame(columns=colonne)
    valide = giornate if fino_a is None else giornate[giornate["numero"] <= fino_a]
    ids = [int(c) for c in valide["comp_id"]]
    d = _con_totale(ris[ris["competition_id"].isin(ids)])
    if d.empty:
        return pd.DataFrame(columns=colonne)
    d["chiave"] = d["societa"].map(norm)
    ordine = {int(c): int(n) for c, n in zip(giornate["comp_id"], giornate["numero"])}
    d["_n"] = d["competition_id"].map(lambda c: ordine.get(int(c), 0))

    righe = []
    for chiave, g in d.groupby("chiave", sort=False):
        # Il nome come lo scrive la giornata piu' recente.
        nome = g.sort_values(["_n", "riga"]).iloc[-1]["societa"]
        per = g.groupby("competition_id")["totale"].sum()
        quante = g.groupby("competition_id").size()
        righe.append({
            "societa": str(nome).strip(),
            "totale": float(g["totale"].sum()),
            "per_giornata": {int(k): float(v) for k, v in per.items()},
            "partenze": {int(k): int(v) for k, v in quante.items()},
            "nostra": e_nostra(nome, club),
        })
    out = _ordina(pd.DataFrame(righe), "societa")
    return out[colonne]


def _nostre(ris: pd.DataFrame, club: str | None) -> pd.DataFrame:
    """Le righe individuali dei nostri: agganciate a un atleta o della
    nostra societa' per nome. Le staffette no (decisione del 30/11/2026)."""
    if ris is None or ris.empty:
        return pd.DataFrame(columns=list(CAMPI_RIGA) + ["competition_id"])
    staff = ris["is_relay"].fillna(False).astype(bool)
    agganciate = pd.to_numeric(ris["athlete_id"], errors="coerce").notna()
    per_nome = ris["societa"].map(lambda s: e_nostra(s, club))
    return ris[~staff & (agganciate | per_nome)].copy()


def _chiave_atleta(r) -> str:
    aid = r.get("athlete_id")
    if aid is not None and not (isinstance(aid, float) and math.isnan(aid)):
        return f"id:{int(aid)}"
    return f"n:{norm(r.get('atleta'))}|{r.get('anno') or ''}"


def _nome(r) -> str:
    """Il nome dell'anagrafica se agganciato, se no quello del file."""
    nome = r.get("nome_anagrafica")
    if nome is not None and not (isinstance(nome, float) and math.isnan(nome)) \
            and str(nome).strip():
        return " ".join(str(nome).split()).title()
    return senza_codice(r.get("atleta")) or str(r.get("atleta") or "")


def _disambigua(df: pd.DataFrame) -> pd.DataFrame:
    """Due nomi uguali a video si distinguono col codice FIN, come nel
    file (o con l'anno, o con l'id se il codice non c'e')."""
    if df.empty:
        return df
    out = df.copy()
    doppi = out["atleta"].map(norm).duplicated(keep=False)
    for i in out.index[doppi]:
        r = out.loc[i]
        cod = r.get("fin_code")
        if cod is not None and not (isinstance(cod, float) and math.isnan(cod)):
            extra = str(int(cod))
        elif r.get("anno"):
            extra = str(int(r["anno"]))
        else:
            extra = r["chiave"]
        out.at[i, "atleta"] = f"{r['atleta']} ({extra})"
    return out


def _atleti_giornata(ris: pd.DataFrame, comp_id: int,
                     club: str | None) -> pd.DataFrame:
    """Una riga per nostro atleta della giornata, col nome non ancora
    distinto dagli omonimi e senza posizione."""
    d = _nostre(ris[ris["competition_id"] == int(comp_id)], club)
    if d.empty:
        return pd.DataFrame()
    d = _con_totale(d).sort_values("riga", kind="mergesort")
    gruppi: dict[str, list[dict]] = {}
    for r in d.to_dict("records"):
        gruppi.setdefault(_chiave_atleta(r), []).append(r)
    righe = []
    for chiave, gare in gruppi.items():
        primo = gare[0]
        categorie = [g.get("categoria") for g in gare if g.get("categoria")]
        righe.append({
            "atleta": _nome(primo),
            "athlete_id": _id(primo.get("athlete_id")),
            "chiave": chiave,
            "categoria": categorie[0] if categorie else None,
            "punti_assoluta": float(sum(g["punti_assoluta"] for g in gare)),
            "punti_categoria": float(sum(g["punti_categoria"] for g in gare)),
            "totale": float(sum(g["totale"] for g in gare)),
            "gare": [{
                "gara": g["gara"], "fase": g.get("fase"), "sesso": g.get("sesso"),
                "tempo_sec": _decimale(g.get("tempo_sec")),
                "esito": g.get("esito"),
                "categoria": g.get("categoria"),
                "pos_assoluta": _id(g.get("pos_assoluta")),
                "punti_assoluta": float(g["punti_assoluta"]),
                "pos_categoria": _id(g.get("pos_categoria")),
                "punti_categoria": float(g["punti_categoria"]),
                "totale": float(g["totale"]),
            } for g in gare],
            "fin_code": _id(primo.get("fin_code")),
            "anno": _id(primo.get("anno")),
        })
    return pd.DataFrame(righe)


def _id(v) -> int | None:
    if v is None or (isinstance(v, float) and math.isnan(v)) or v is pd.NA:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _decimale(v) -> float | None:
    if v is None or v is pd.NA or (isinstance(v, float) and math.isnan(v)):
        return None
    return float(v)


def classifica_giornata(ris: pd.DataFrame, comp_id: int,
                        club: str | None = None) -> pd.DataFrame:
    """I nostri atleti in una giornata: assoluta, categoria, totale, gare.

    Ci sono tutti quelli che hanno almeno una partenza, anche a zero punti,
    come nel foglio Atleti del file. `gare` e' l'elenco delle partenze
    nell'ordine del file. Le staffette non ci sono: contano per la societa'.

    Colonne: posizione, atleta, athlete_id, chiave, categoria,
    punti_assoluta, punti_categoria, totale, gare.
    """
    colonne = ["posizione", "atleta", "athlete_id", "chiave", "categoria",
               "punti_assoluta", "punti_categoria", "totale", "gare"]
    if ris is None or ris.empty:
        return pd.DataFrame(columns=colonne)
    out = _atleti_giornata(ris, comp_id, club)
    if out.empty:
        return pd.DataFrame(columns=colonne)
    out = _ordina(_disambigua(out), "atleta")
    return out[colonne]


def classifica_atleti(ris: pd.DataFrame, giornate: pd.DataFrame,
                      club: str | None = None) -> pd.DataFrame:
    """La classifica cumulata dei nostri atleti sulla stagione.

    Somma delle classifiche di giornata, senza scarti. `per_giornata` ha i
    punti solo delle giornate in cui l'atleta ha nuotato: zero se ha nuotato
    senza fare punti, assente se non c'era.

    Colonne: posizione, atleta, athlete_id, chiave, totale, per_giornata
    {comp_id: {assoluta, categoria, totale}}, giornate (quante).
    """
    colonne = ["posizione", "atleta", "athlete_id", "chiave", "totale",
               "per_giornata", "giornate"]
    if ris is None or ris.empty or giornate.empty:
        return pd.DataFrame(columns=colonne)
    tutte = []
    for g in giornate.sort_values("numero").to_dict("records"):
        cg = _atleti_giornata(ris, int(g["comp_id"]), club)
        if cg.empty:
            continue
        cg["comp_id"] = int(g["comp_id"])
        cg["numero"] = int(g["numero"])
        tutte.append(cg)
    if not tutte:
        return pd.DataFrame(columns=colonne)
    d = pd.concat(tutte, ignore_index=True)
    righe = []
    for chiave, g in d.groupby("chiave", sort=False):
        g = g.sort_values("numero")
        ultima = g.iloc[-1]
        righe.append({
            "atleta": ultima["atleta"],
            "athlete_id": _id(ultima["athlete_id"]),
            "chiave": chiave,
            "totale": float(g["totale"].sum()),
            "per_giornata": {int(r["comp_id"]): {
                "assoluta": float(r["punti_assoluta"]),
                "categoria": float(r["punti_categoria"]),
                "totale": float(r["totale"])} for r in g.to_dict("records")},
            "giornate": int(len(g)),
            "fin_code": _id(ultima.get("fin_code")),
            "anno": _id(ultima.get("anno")),
        })
    out = _ordina(_disambigua(pd.DataFrame(righe)), "atleta")
    return out[colonne]


def come_da_database(righe: list[dict], comp_id: int,
                     anagrafica: pd.DataFrame | None = None) -> pd.DataFrame:
    """Le righe lette da un file nella forma che hanno a database, cosi'
    l'anteprima del caricamento e i test passano dalle stesse classifiche
    della pagina."""
    df = pd.DataFrame(righe if righe else [], columns=list(CAMPI_RIGA))
    df["competition_id"] = int(comp_id)
    df["tempo_sec"] = df["tempo"].map(lambda c: None if c is None
                                      or (isinstance(c, float) and math.isnan(c))
                                      else c / 100)
    df["nome_anagrafica"] = None
    df["fin_code"] = None
    if anagrafica is not None and not anagrafica.empty and not df.empty:
        an = anagrafica.copy()
        an["athlete_id"] = pd.to_numeric(an["athlete_id"], errors="coerce")
        nomi = {int(r.athlete_id): f"{str(r.last_name).strip()} {str(r.first_name).strip()}"
                for r in an.dropna(subset=["athlete_id"]).itertuples()}
        codici = {int(r.athlete_id): r.fin_code
                  for r in an.dropna(subset=["athlete_id"]).itertuples()}
        ids = df["athlete_id"].map(_id)
        df["nome_anagrafica"] = ids.map(lambda i: nomi.get(i) if i else None)
        df["fin_code"] = ids.map(lambda i: _id(codici.get(i)) if i else None)
    return df
