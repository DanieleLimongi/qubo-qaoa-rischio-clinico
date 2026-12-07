"""Logica del microservizio 5 (dati): lettura delle tabelle caricate, controlli, divisione in sviluppo e test,
impronta e salvataggio. Sta in un file a parte perche' la verifica la usa anche senza il servizio avviato.

Un dataset e' una cartella <nome>/ con tre file:
    sviluppo.parquet   le righe di sviluppo: colonne candidate, esito (0/1) e, se c'e', il gruppo
    test.parquet       le stesse colonne, usato una volta sola nella valutazione finale
    descrizione.json   colonne dell'esito e del gruppo, conteggi, impronta ed etichette leggibili

Le colonne candidate sono tutte quelle diverse dall'esito e dal gruppo; un identificativo delle righe, se c'e',
va indicato come indice, altrimenti diventerebbe una candidata. Il servizio non prepara i dati: controlla che
siano gia' pronti (numeri, nessun mancante, esito 0/1) e lo dice chiaramente quando non lo sono.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

NOME_VALIDO = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
# Come nella tesi, il test e' una delle cinque parti stratificate per esito e formate per gruppo (circa il 20%).
# Cinque parti sono anche quelle della validazione incrociata dei servizi: per questo servono almeno cinque
# righe per esito, e cinque gruppi, nello sviluppo.
PARTI = 5
SEME = 2026
MINIMO_CANDIDATE = 3          # k almeno 2 e n maggiore di k: servono almeno tre colonne candidate
FILE = ("sviluppo.parquet", "test.parquet", "descrizione.json")


class ErroreDati(ValueError):
    """Un problema nei dati caricati, da mostrare cosi' com'e' a chi li carica."""


class GiaPresente(ErroreDati):
    """Esiste gia' un dataset con lo stesso nome."""


def elenco(voci: list, quanti: int = 5) -> str:
    voci = [str(v) for v in voci]
    return ", ".join(voci[:quanti]) + (f" e altre {len(voci) - quanti}" if len(voci) > quanti else "")


def leggi_tabella(contenuto: bytes, nome_file: str) -> pd.DataFrame:
    """Una tabella CSV (separatore virgola o punto e virgola) o Parquet."""
    estensione = Path(nome_file or "").suffix.lower()
    try:
        if estensione == ".parquet":
            d = pd.read_parquet(io.BytesIO(contenuto))
        elif estensione in (".csv", ".txt"):
            testo = contenuto[:65536].decode("utf-8-sig", errors="replace")
            prima = testo.splitlines()[0] if testo.strip() else ""
            separatore = ";" if prima.count(";") > prima.count(",") else ","
            d = pd.read_csv(io.BytesIO(contenuto), sep=separatore, encoding="utf-8-sig")
        else:
            raise ErroreDati(f"{nome_file}: formato non riconosciuto, servono file .csv o .parquet")
    except ErroreDati:
        raise
    except Exception as errore:
        raise ErroreDati(f"{nome_file}: il file non si riesce a leggere ({errore})") from errore
    if d.empty:
        raise ErroreDati(f"{nome_file}: la tabella e' vuota")
    d.columns = [str(c).strip() for c in d.columns]
    doppie = sorted({c for c in d.columns if list(d.columns).count(c) > 1})
    if doppie:
        raise ErroreDati(f"{nome_file}: colonne con lo stesso nome: {elenco(doppie)}")
    return d


def a_numeri(s: pd.Series) -> pd.Series | None:
    """La colonna come numeri, anche con la virgola decimale; None se contiene testo che non e' un numero."""
    if pd.api.types.is_bool_dtype(s) or pd.api.types.is_numeric_dtype(s):
        return s.astype(float)
    testo = s.astype("string").str.strip()
    vuoto = testo.isna() | (testo == "")
    numeri = pd.to_numeric(testo.str.replace(",", ".", regex=False).mask(vuoto), errors="coerce")
    return None if (numeri.isna() & ~vuoto).any() else numeri.astype(float)


def controlla_tabella(d: pd.DataFrame, nome: str, esito: str, gruppo: str | None) -> pd.DataFrame:
    """Esito 0/1, gruppo senza mancanti, candidate numeriche e complete. Restituisce la tabella con le candidate
    in virgola mobile e l'esito intero, nello stesso ordine di colonne."""
    for ruolo, colonna in (("dell'esito", esito), ("del gruppo", gruppo)):
        if colonna is not None and colonna not in d.columns:
            raise ErroreDati(f"{nome}: manca la colonna {ruolo} '{colonna}'")
    d = d.copy()

    valori = a_numeri(d[esito])
    if valori is None or valori.isna().any() or not set(valori.unique()) <= {0.0, 1.0}:
        trovati = elenco(sorted(map(str, d[esito].dropna().unique()))[:6], 6)
        raise ErroreDati(f"{nome}: l'esito '{esito}' deve valere 0 o 1 in ogni riga (valori trovati: {trovati})")
    d[esito] = valori.astype("int64")

    if gruppo is not None and d[gruppo].isna().any():
        raise ErroreDati(f"{nome}: il gruppo '{gruppo}' manca in {int(d[gruppo].isna().sum())} righe")

    candidate = [c for c in d.columns if c not in (esito, gruppo)]
    if len(candidate) < MINIMO_CANDIDATE:
        raise ErroreDati(f"{nome}: servono almeno {MINIMO_CANDIDATE} colonne candidate oltre all'esito e al "
                         f"gruppo, ce ne sono {len(candidate)}")
    testuali = []
    for c in candidate:
        numeri = a_numeri(d[c])
        if numeri is None:
            testuali.append(c)
        else:
            d[c] = numeri
    if testuali:
        raise ErroreDati(f"{nome}: colonne non numeriche: {elenco(testuali)}. Le candidate devono essere numeri: le "
                         "categorie vanno codificate prima del caricamento, e un identificativo delle righe va "
                         "indicato come indice")
    vuoti = d[candidate].isna() | np.isinf(d[candidate])
    if vuoti.any().any():
        conta = vuoti.sum()
        mancanti = [f"{c} ({int(conta[c])})" for c in candidate if conta[c]]
        raise ErroreDati(f"{nome}: valori mancanti in {len(mancanti)} colonne: {elenco(mancanti)}. Vanno completati "
                         "prima del caricamento")
    return d


def con_indice(d: pd.DataFrame, nome: str, indice: str | None) -> pd.DataFrame:
    """Sposta l'identificativo delle righe nell'indice, cosi' non diventa una colonna candidata."""
    if indice is None or (indice == d.index.name and indice not in d.columns):   # gia' indice, come nei Parquet
        return d
    if indice not in d.columns:
        raise ErroreDati(f"{nome}: manca la colonna dell'indice '{indice}'")
    if d[indice].isna().any() or d[indice].duplicated().any():
        raise ErroreDati(f"{nome}: l'indice '{indice}' deve avere un valore diverso in ogni riga")
    return d.set_index(indice)


def dividi(d: pd.DataFrame, esito: str, gruppo: str | None, seme: int = SEME) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Il test e' la prima delle cinque parti stratificate per esito e formate per gruppo, come nella tesi."""
    y = d[esito].to_numpy()
    vuoto = np.zeros(len(d))
    try:
        if gruppo is None:
            parti = StratifiedKFold(PARTI, shuffle=True, random_state=seme).split(vuoto, y)
        else:
            parti = StratifiedGroupKFold(PARTI, shuffle=True, random_state=seme).split(vuoto, y, d[gruppo].to_numpy())
        _, nel_test = next(parti)
    except ValueError as errore:
        raise ErroreDati(f"la tabella non si divide in {PARTI} parti: servono almeno {PARTI} righe per esito"
                         + (f" e {PARTI} gruppi" if gruppo else "") + f" ({errore})") from errore
    test = np.zeros(len(d), dtype=bool)
    test[nel_test] = True
    return d[~test], d[test]


def controlla_divisione(sviluppo: pd.DataFrame, test: pd.DataFrame, esito: str, gruppo: str | None) -> list[str]:
    """Le condizioni che servono ai servizi; restituisce gli avvisi che non impediscono il caricamento."""
    if list(sviluppo.columns) != list(test.columns):
        mancano = [c for c in sviluppo.columns if c not in test.columns]
        in_piu = [c for c in test.columns if c not in sviluppo.columns]
        if mancano or in_piu:
            raise ErroreDati("sviluppo e test devono avere le stesse colonne"
                             + (f"; mancano nel test: {elenco(mancano)}" if mancano else "")
                             + (f"; in piu' nel test: {elenco(in_piu)}" if in_piu else ""))
    conta = sviluppo[esito].value_counts()
    if min(conta.get(0, 0), conta.get(1, 0)) < PARTI:
        raise ErroreDati(f"lo sviluppo ha {conta.get(0, 0)} righe con esito 0 e {conta.get(1, 0)} con esito 1: ne "
                         f"servono almeno {PARTI} per ciascuno, perche' la valutazione usa {PARTI} parti")
    if test[esito].nunique() < 2:
        raise ErroreDati("il test deve contenere righe con esito 0 e righe con esito 1, altrimenti l'AUC non si calcola")
    if gruppo is not None:
        if sviluppo[gruppo].nunique() < PARTI:
            raise ErroreDati(f"lo sviluppo ha {sviluppo[gruppo].nunique()} gruppi: ne servono almeno {PARTI}")
        comuni = set(sviluppo[gruppo]) & set(test[gruppo])
        if comuni:
            raise ErroreDati(f"{len(comuni)} gruppi compaiono sia nello sviluppo sia nel test (per esempio "
                             f"{elenco(sorted(map(str, comuni)), 3)}): un gruppo deve stare tutto da una parte")
    indicizzate = not isinstance(sviluppo.index, pd.RangeIndex) and not isinstance(test.index, pd.RangeIndex)
    if indicizzate and len(sviluppo.index.intersection(test.index)):
        raise ErroreDati("alcune righe hanno lo stesso indice nello sviluppo e nel test")
    candidate = [c for c in sviluppo.columns if c not in (esito, gruppo)]
    costanti = [c for c in candidate if sviluppo[c].nunique() < 2]
    return [f"{len(costanti)} colonne costanti nello sviluppo ({elenco(costanti)}): il LASSO non le scegliera'"] \
        if costanti else []


def impronta(sviluppo: pd.DataFrame, test: pd.DataFrame, esito: str, gruppo: str | None) -> str:
    """SHA-256 del contenuto: colonne, tipi, indici e valori delle due tabelle, piu' i ruoli dell'esito e del
    gruppo. Basta un valore diverso, o un ordine diverso delle righe, perche' l'impronta cambi."""
    h = hashlib.sha256(json.dumps({"esito": esito, "gruppo": gruppo}).encode())
    for nome, d in (("sviluppo", sviluppo), ("test", test)):
        h.update(nome.encode())
        h.update(json.dumps([[str(c), str(t)] for c, t in d.dtypes.items()]).encode())
        h.update(json.dumps([str(d.index.name), str(d.index.dtype)]).encode())
        h.update(pd.util.hash_pandas_object(d, index=True).to_numpy().tobytes())
    return h.hexdigest()


def prepara(*, tabella: pd.DataFrame | None = None, sviluppo: pd.DataFrame | None = None,
            test: pd.DataFrame | None = None, esito: str | None, gruppo: str | None = None,
            indice: str | None = None, etichette: dict | None = None, seme: int = SEME,
            nome: str = "") -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Una tabella da dividere, oppure sviluppo e test gia' divisi. Restituisce le due tabelle controllate e la
    descrizione, senza scrivere nulla."""
    if not esito:
        raise ErroreDati("manca la colonna dell'esito")
    due = sviluppo is not None or test is not None
    if (tabella is not None) == due or (due and (sviluppo is None or test is None)):
        raise ErroreDati("servono una tabella sola, da dividere, oppure due tabelle: sviluppo e test")
    if tabella is not None:
        tutta = controlla_tabella(con_indice(tabella, "tabella", indice), "tabella", esito, gruppo)
        sviluppo, test = dividi(tutta, esito, gruppo, seme)
        divisione = (f"una tabella divisa dal servizio: il test e' una delle {PARTI} parti stratificate per esito"
                     + (" e formate per gruppo" if gruppo else "") + f", seme {seme}")
    else:
        sviluppo = controlla_tabella(con_indice(sviluppo, "sviluppo", indice), "sviluppo", esito, gruppo)
        test = controlla_tabella(con_indice(test, "test", indice), "test", esito, gruppo)
        test = test[[c for c in sviluppo.columns if c in test.columns] + [c for c in test.columns if c not in sviluppo.columns]]
        divisione = "due tabelle gia' divise"
    avvisi = controlla_divisione(sviluppo, test, esito, gruppo)

    candidate = [c for c in sviluppo.columns if c not in (esito, gruppo)]
    etichette = {str(c): str(v) for c, v in (etichette or {}).items() if str(c) in candidate}
    descrizione = {
        "nome": nome,
        "colonna_esito": esito,
        "colonna_gruppo": gruppo,
        "indice": sviluppo.index.name,
        "colonne_candidate": len(candidate),
        "righe_sviluppo": len(sviluppo),
        "righe_test": len(test),
        "esito_1_sviluppo": int(sviluppo[esito].sum()),
        "esito_1_test": int(test[esito].sum()),
        "gruppi_sviluppo": None if gruppo is None else int(sviluppo[gruppo].nunique()),
        "gruppi_test": None if gruppo is None else int(test[gruppo].nunique()),
        "divisione": divisione,
        "impronta": impronta(sviluppo, test, esito, gruppo),
        "caricato": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "avvisi": avvisi,
        "etichette": etichette,
    }
    return sviluppo, test, descrizione


def salva(radice: Path, nome: str, sviluppo: pd.DataFrame, test: pd.DataFrame, descrizione: dict) -> Path:
    """Scrive i tre file in una cartella provvisoria e poi la rinomina: un caricamento interrotto non lascia
    dataset a meta'."""
    if not NOME_VALIDO.match(nome):
        raise ErroreDati("nome non valido: da 1 a 40 caratteri fra lettere, cifre, '-' e '_'")
    finale = radice / nome
    if finale.exists():
        raise GiaPresente(f"esiste gia' un dataset '{nome}': scegli un altro nome o cancella quello vecchio")
    radice.mkdir(parents=True, exist_ok=True)
    provvisoria = radice / f".carico-{nome}-{uuid.uuid4().hex[:8]}"
    provvisoria.mkdir()
    try:
        sviluppo.to_parquet(provvisoria / "sviluppo.parquet")
        test.to_parquet(provvisoria / "test.parquet")
        (provvisoria / "descrizione.json").write_text(json.dumps(descrizione, ensure_ascii=False, indent=1) + "\n",
                                                     encoding="utf-8")
        os.replace(provvisoria, finale)
    except BaseException:
        shutil.rmtree(provvisoria, ignore_errors=True)
        raise
    return finale


def leggi_descrizione(cartella: Path) -> dict | None:
    try:
        return json.loads((cartella / "descrizione.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def elenca(radice: Path) -> list[dict]:
    """I dataset completi nella cartella, in ordine di nome; le cartelle provvisorie e incomplete non compaiono."""
    trovati = []
    for cartella in sorted(radice.iterdir()) if radice.is_dir() else []:
        if cartella.is_dir() and NOME_VALIDO.match(cartella.name) and all((cartella / f).is_file() for f in FILE):
            d = leggi_descrizione(cartella)
            if d is not None:
                trovati.append(d | {"nome": cartella.name})
    return trovati


def cancella(radice: Path, nome: str) -> None:
    if not NOME_VALIDO.match(nome) or not (radice / nome).is_dir():
        raise FileNotFoundError(nome)
    shutil.rmtree(radice / nome)
