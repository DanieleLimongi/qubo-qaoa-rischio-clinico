"""Microservizio 4: valutazione della qualita' dei risultati (capitolo 4, indicatori).

Riceve il nome del dataset (la sua cartella nel servizio Dati), la colonna
dell'esito e quella dei gruppi, le n variabili consegnate dal LASSO nel loro
ordine, k, l'ottimo del QUBO, il gruppo preferito dal circuito e i sottoinsiemi
restituiti dal QAOA nelle B ripetizioni, con quante volte ciascuno.
Restituisce gli indicatori che richiedono i dati: L1 e L2 del LASSO, Q1 del
QUBO, R1 della selezione finale. Come gli altri servizi non conosce il
dominio: le variabili sono colonne di numeri. L'indicatore V si calcola dal
registro, il test finale una volta sola con /test.

Le parti della validazione incrociata, l'AUC con tutte le colonne e le misure
che dipendono solo dalle n variabili e da k restano in memoria: le esecuzioni
che cambiano soltanto K2, K3 o il seme le riusano.

    POST /valuta   gli indicatori di un'esecuzione, sull'insieme di sviluppo
    POST /test     gruppi di variabili addestrati sullo sviluppo e misurati sul test, una volta sola
    GET  /salute   risponde se il servizio e' attivo

Avvio in locale, dalla cartella del servizio:
    CARTELLA_DATI=../../data/dataset uvicorn app:app --port 8004
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from valuta import Riferimenti, auc, parti, test_finale, valuta

CARTELLA = Path(os.environ.get("CARTELLA_DATI", "/dati"))
SEME_PARTI = int(os.environ.get("SEME_PARTI", "2026"))
NOME_VALIDO = re.compile(r"^[A-Za-z0-9_-]+$")
IN_MEMORIA = 16
TABELLE_IN_MEMORIA = 2

app = FastAPI(title="Microservizio 4 - valutazione", version="1.1")
_lucchetto = threading.Lock()
_lucchetto_tabelle = threading.Lock()
_tabelle: OrderedDict[tuple, pd.DataFrame] = OrderedDict()
_parti: dict[tuple, list] = {}
_tutte: dict[tuple, tuple[float, float]] = {}
_riferimenti: OrderedDict[tuple, Riferimenti] = OrderedDict()


class Restituito(BaseModel):
    variabili: list[str] = Field(description="un sottoinsieme restituito dal QAOA")
    volte: int = Field(ge=1, description="in quante delle B ripetizioni e' stato restituito")


class Richiesta(BaseModel):
    dataset: str = Field(description="nome del dataset, la sua cartella nel servizio Dati: si misura sullo sviluppo")
    impronta: str | None = Field(None, description="se c'e', l'impronta che il dataset deve avere")
    colonna_esito: str
    colonna_gruppo: str | None = Field(None, description="le parti si formano per gruppo, per esempio i pazienti")
    variabili: list[str] = Field(description="le n variabili del LASSO, nell'ordine in cui le ha consegnate")
    k: int = Field(ge=1, description="variabili della selezione finale, meno di n")
    ottimo: list[str] = Field(description="il gruppo di energia minima del QUBO")
    selezione: list[str] | None = Field(None, description="le variabili scelte dal QAOA, nessuna se non ne ha scelte")
    preferito: list[str] | None = Field(None, description="il gruppo piu' probabile secondo il circuito")
    selezioni: list[Restituito] | None = Field(None, description="i sottoinsiemi restituiti nelle B ripetizioni, "
                                                                "per R1")


class RichiestaTest(BaseModel):
    dataset: str = Field(description="nome del dataset: si addestra sullo sviluppo e si misura sul test, una "
                                     "volta sola")
    impronta: str | None = Field(None, description="se c'e', l'impronta che il dataset deve avere")
    colonna_esito: str
    insiemi: dict[str, list[str]] = Field(description="i gruppi di variabili da valutare, con un nome")


def impronta_di(cartella: Path) -> str | None:
    """L'impronta che il servizio Dati ha scritto nella descrizione del dataset."""
    try:
        return json.loads((cartella / "descrizione.json").read_text(encoding="utf-8")).get("impronta")
    except (OSError, ValueError):
        return None


def tabella(nome: str, impronta: str | None = None, parte: str = "sviluppo") -> tuple[pd.DataFrame, object]:
    """Una parte del dataset `nome`, sviluppo o test, e la versione del dataset, che distingue i calcoli in memoria.

    Il dataset e' la cartella <CARTELLA>/<nome>/ scritta dal servizio Dati e la versione e' l'impronta della
    descrizione; se la richiesta porta un'impronta, deve essere quella. Senza la cartella vale la tabella singola
    <CARTELLA>/<nome>.parquet, solo come sviluppo e senza impronta (la versione e' quella del file): e' il formato
    con cui gli esperimenti della tesi chiamano questo codice in locale. Cosi' un dataset cancellato e ricaricato
    con lo stesso nome non riusa i dati e i calcoli vecchi.
    """
    if not NOME_VALIDO.match(nome):
        raise HTTPException(422, f"nome del dataset non valido: {nome}")
    cartella, singola = CARTELLA / nome, CARTELLA / f"{nome}.parquet"
    if cartella.is_dir():
        file, versione = cartella / f"{parte}.parquet", impronta_di(cartella)
        if versione is None:
            raise HTTPException(422, f"il dataset '{nome}' non ha l'impronta: va caricato con il servizio Dati")
    elif singola.is_file():
        if parte != "sviluppo":
            raise HTTPException(422, f"'{nome}' e' una tabella singola, senza la parte di {parte}")
        s = singola.stat()
        file, versione = singola, (s.st_ino, s.st_mtime_ns, s.st_size)
    else:
        raise HTTPException(404, f"dataset '{nome}' non trovato")
    if impronta is not None and impronta != versione:
        raise HTTPException(409, f"il dataset '{nome}' non ha l'impronta attesa: e' stato sostituito")
    chiave = (nome, parte, versione)
    with _lucchetto_tabelle:
        if chiave not in _tabelle:
            try:
                d = pd.read_parquet(file)
            except FileNotFoundError:
                raise HTTPException(404, f"dataset '{nome}' senza la parte di {parte}") from None
            if file != singola and impronta_di(cartella) != versione:
                raise HTTPException(409, f"il dataset '{nome}' e' cambiato durante la lettura: riprovare")
            _tabelle[chiave] = d
            while len(_tabelle) > TABELLE_IN_MEMORIA:
                _tabelle.popitem(last=False)
        _tabelle.move_to_end(chiave)
        return _tabelle[chiave], versione


def esito_binario(d: pd.DataFrame, colonna: str) -> np.ndarray:
    if colonna not in d.columns:
        raise HTTPException(422, f"colonna '{colonna}' non presente nel dataset")
    valori = np.sort(d[colonna].dropna().unique())
    if len(valori) != 2:
        raise HTTPException(422, f"l'esito deve avere esattamente due valori, ne ha {len(valori)}")
    return (d[colonna].to_numpy() == valori[1]).astype(int)


def colonne(d: pd.DataFrame, nomi: list[str], escluse: set) -> np.ndarray:
    mancanti = [v for v in nomi if v not in d.columns or v in escluse]
    if mancanti:
        raise HTTPException(422, f"variabili non presenti fra le colonne candidate: {', '.join(mancanti)}")
    X = np.ascontiguousarray(d[nomi].to_numpy(dtype=float))
    if np.isnan(X).any():
        raise HTTPException(422, "il dataset contiene valori mancanti: vanno completati nella preparazione")
    return X


def controlla_gruppo(nome: str, gruppo: list[str] | None, variabili: list[str], k: int) -> None:
    if gruppo is None:
        return
    if len(set(gruppo)) != len(gruppo) or len(gruppo) != k:
        raise HTTPException(422, f"{nome}: servono {k} variabili diverse, ne sono arrivate {len(gruppo)}")
    fuori = [v for v in gruppo if v not in variabili]
    if fuori:
        raise HTTPException(422, f"{nome}: {', '.join(fuori)} non e' fra le variabili del LASSO")


@app.get("/salute")
def salute() -> dict:
    return {"stato": "attivo"}


@app.post("/valuta")
def valuta_esecuzione(r: Richiesta) -> dict:
    t0 = time.time()
    d, versione = tabella(r.dataset, r.impronta)
    y = esito_binario(d, r.colonna_esito)
    if r.colonna_gruppo is not None and r.colonna_gruppo not in d.columns:
        raise HTTPException(422, f"colonna '{r.colonna_gruppo}' non presente nel dataset")
    n = len(r.variabili)
    if len(set(r.variabili)) != n:
        raise HTTPException(422, "le variabili del LASSO contengono doppioni")
    if not 1 <= r.k < n:
        raise HTTPException(422, f"k = {r.k} deve essere almeno 1 e minore di n = {n}")
    for nome, gruppo in (("ottimo", r.ottimo), ("selezione", r.selezione), ("preferito", r.preferito),
                         *(("selezioni", s.variabili) for s in r.selezioni or [])):
        controlla_gruppo(nome, gruppo, r.variabili, r.k)
    escluse = {r.colonna_esito, r.colonna_gruppo}
    X = colonne(d, r.variabili, escluse)

    base = (r.dataset, versione, r.colonna_esito, r.colonna_gruppo)
    chiave = base + (tuple(r.variabili), r.k)
    with _lucchetto:   # un calcolo alla volta: le richieste uguali aspettano e riusano il risultato
        riusato = chiave in _riferimenti
        if base not in _parti:
            gruppi = None if r.colonna_gruppo is None else d[r.colonna_gruppo].to_numpy()
            _parti[base] = parti(y, gruppi, SEME_PARTI)
        if base not in _tutte:
            candidate = [c for c in d.columns if c not in escluse]
            _tutte[base] = auc(colonne(d, candidate, escluse), y, _parti[base])
        if not riusato:
            _riferimenti[chiave] = Riferimenti(X, y, _parti[base], r.variabili, r.k, SEME_PARTI)
            while len(_riferimenti) > IN_MEMORIA:
                _riferimenti.popitem(last=False)
        _riferimenti.move_to_end(chiave)
        esito = valuta(_riferimenti[chiave], _tutte[base], r.ottimo, r.selezione, r.preferito,
                       None if r.selezioni is None else [(s.variabili, s.volte) for s in r.selezioni])
    return esito | dict(riusato=riusato, secondi=round(time.time() - t0, 3))


@app.post("/test")
def test(r: RichiestaTest) -> dict:
    t0 = time.time()
    s, versione = tabella(r.dataset, r.impronta)
    t, _ = tabella(r.dataset, versione, "test")      # il test della stessa versione dello sviluppo
    if not r.insiemi:
        raise HTTPException(422, "nessun gruppo di variabili da valutare")
    y_s, y_t = esito_binario(s, r.colonna_esito), esito_binario(t, r.colonna_esito)
    escluse = {r.colonna_esito}
    risultati = {nome: test_finale(colonne(s, v, escluse), y_s, colonne(t, v, escluse), y_t) | dict(variabili=v)
                 for nome, v in r.insiemi.items()}
    return dict(insiemi=risultati, righe_sviluppo=len(s), righe_test=len(t), secondi=round(time.time() - t0, 1))
