"""Microservizio 2: costruzione della matrice QUBO con il regolatore K2.

Riceve il nome di un dataset (la sua cartella nel servizio Dati), la colonna
dell'esito, i nomi delle n variabili scelte dal primo microservizio e il numero
k di variabili che la selezione finale deve contenere. Legge dall'insieme di
sviluppo le colonne di quelle variabili, calcola rilevanza e ridondanza e
costruisce la matrice QUBO con le variabili nell'ordine dato dalla
permutazione richiesta (regolatore K2).
Restituisce la matrice, la permutazione applicata e l'ordine delle variabili
sui qubit, con cui i bit misurati dal QAOA tornano ai nomi delle variabili.

    POST /costruisci  la matrice
    POST /tara        la taratura di alfa per il problema (dataset, n variabili, k): regola del capitolo 4,
                      in taratura.py; si esegue una volta per problema, prima delle campagne
    GET  /salute      risponde se il servizio e' attivo

alfa non ha un valore predefinito: si indica nella richiesta, di solito quello restituito da /tara.

Avvio in locale, dalla cartella del servizio:
    CARTELLA_DATI=../../data/dataset uvicorn app:app --port 8002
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

from matrice import costruisci, ingredienti, permutazione, spostate
from taratura import tara

CARTELLA = Path(os.environ.get("CARTELLA_DATI", "/dati"))
N_MASSIMO = int(os.environ.get("N_MASSIMO", "40"))
# Seme registrato delle permutazioni, lo stesso in tutti gli esperimenti.
SEME = int(os.environ.get("SEME_PERMUTAZIONI", "2026"))
# Seme delle parti della taratura: lo stesso del servizio di valutazione.
SEME_PARTI = int(os.environ.get("SEME_PARTI", "2026"))
NOME_VALIDO = re.compile(r"^[A-Za-z0-9_-]+$")
TABELLE_IN_MEMORIA = 2

app = FastAPI(title="Microservizio 2 - matrice QUBO", version="1.1")
_tabelle: OrderedDict[tuple, pd.DataFrame] = OrderedDict()
_lucchetto = threading.Lock()


class Richiesta(BaseModel):
    dataset: str = Field(description="nome del dataset, la sua cartella nel servizio Dati")
    impronta: str | None = Field(None, description="se c'e', l'impronta che il dataset deve avere")
    colonna_esito: str = Field(description="colonna con l'esito da prevedere, a due valori")
    variabili: list[str] = Field(min_length=3, description="le n variabili scelte dal LASSO, nel suo ordine")
    k: int = Field(ge=2, description="quante variabili deve contenere la selezione finale, meno di n")
    alfa: float = Field(ge=0, le=1, description="peso della ridondanza rispetto alla rilevanza, da /tara")
    ampiezza: int = Field(0, ge=0, le=100, description="regolatore K2: percentuale di variabili che cambiano posizione")
    replica: int = Field(0, ge=0, le=99, description="quale delle permutazioni di quell'ampiezza, da 0")


class Risposta(BaseModel):
    dataset: str
    n: int
    k: int
    alfa: float
    ampiezza: int
    replica: int
    seme: int
    variabili_spostate: int
    permutazione: list[int] = Field(description="per ogni qubit, la posizione della sua variabile nell'elenco ricevuto")
    variabili_per_qubit: list[str] = Field(description="la variabile del qubit 0, del qubit 1, e cosi' via")
    matrice: list[list[float]] = Field(
        description="triangolare superiore: E(x) = sum_i Q_ii x_i + sum_{i<j} Q_ij x_i x_j + costante")
    costante: float
    peso_vincolo: float = Field(description="peso della penalita' sul numero di variabili")
    righe: int
    secondi: float


class RichiestaTaratura(BaseModel):
    dataset: str = Field(description="nome del dataset, la sua cartella nel servizio Dati")
    impronta: str | None = Field(None, description="se c'e', l'impronta che il dataset deve avere")
    colonna_esito: str = Field(description="colonna con l'esito da prevedere, a due valori")
    colonna_gruppo: str | None = Field(None, description="le parti si formano per gruppo, per esempio i pazienti")
    variabili: list[str] = Field(min_length=3, description="le n variabili scelte dal LASSO, nel suo ordine")
    k: int = Field(ge=2, description="quante variabili deve contenere la selezione finale, meno di n")


def impronta_di(cartella: Path) -> str | None:
    """L'impronta che il servizio Dati ha scritto nella descrizione del dataset."""
    try:
        return json.loads((cartella / "descrizione.json").read_text(encoding="utf-8")).get("impronta")
    except (OSError, ValueError):
        return None


def tabella(nome: str, impronta: str | None = None) -> pd.DataFrame:
    """L'insieme di sviluppo del dataset `nome`.

    Il dataset e' la cartella <CARTELLA>/<nome>/ scritta dal servizio Dati; se la richiesta porta un'impronta, deve
    essere quella della descrizione. Senza la cartella vale la tabella singola <CARTELLA>/<nome>.parquet, senza
    impronta: e' il formato con cui gli esperimenti della tesi chiamano questo codice in locale. Le tabelle in
    memoria si riconoscono dall'impronta (o dal file), cosi' un dataset cancellato e ricaricato con lo stesso nome
    non riusa i dati vecchi.
    """
    if not NOME_VALIDO.match(nome):
        raise HTTPException(422, "nome del dataset non valido")
    cartella, singola = CARTELLA / nome, CARTELLA / f"{nome}.parquet"
    if cartella.is_dir():
        file, versione = cartella / "sviluppo.parquet", impronta_di(cartella)
        if versione is None:
            raise HTTPException(422, f"il dataset '{nome}' non ha l'impronta: va caricato con il servizio Dati")
    elif singola.is_file():
        s = singola.stat()
        file, versione = singola, (s.st_ino, s.st_mtime_ns, s.st_size)
    else:
        raise HTTPException(404, f"dataset '{nome}' non trovato")
    if impronta is not None and impronta != versione:
        raise HTTPException(409, f"il dataset '{nome}' non ha l'impronta attesa: e' stato sostituito")
    chiave = (nome, versione)
    with _lucchetto:
        if chiave not in _tabelle:
            try:
                d = pd.read_parquet(file)
            except FileNotFoundError:
                raise HTTPException(404, f"dataset '{nome}' non trovato") from None
            if file != singola and impronta_di(cartella) != versione:
                raise HTTPException(409, f"il dataset '{nome}' e' cambiato durante la lettura: riprovare")
            _tabelle[chiave] = d
            while len(_tabelle) > TABELLE_IN_MEMORIA:
                _tabelle.popitem(last=False)
        _tabelle.move_to_end(chiave)
        return _tabelle[chiave]


def dati(dataset: str, impronta: str | None, colonna_esito: str, variabili: list[str],
         k: int) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Controlla la richiesta e restituisce la tabella, le colonne delle variabili e l'esito a 0/1."""
    n = len(variabili)
    if n > N_MASSIMO:
        raise HTTPException(422, f"{n} variabili superano il massimo di {N_MASSIMO}")
    if len(set(variabili)) < n:
        raise HTTPException(422, "ci sono variabili ripetute")
    if k >= n:
        raise HTTPException(422, f"k = {k} deve essere minore del numero di variabili ({n}), "
                                 "altrimenti la scelta possibile e' una sola")
    if colonna_esito in variabili:
        raise HTTPException(422, "l'esito non puo' essere fra le variabili")
    d = tabella(dataset, impronta)
    mancanti = [c for c in (colonna_esito, *variabili) if c not in d.columns]
    if mancanti:
        raise HTTPException(422, f"colonne non presenti nel dataset: {mancanti}")
    valori = np.sort(d[colonna_esito].dropna().unique())
    if len(valori) != 2:
        raise HTTPException(422, f"l'esito deve avere esattamente due valori, ne ha {len(valori)}")
    X = np.ascontiguousarray(d[variabili].to_numpy(dtype=float))
    if np.isnan(X).any() or d[colonna_esito].isna().any():
        raise HTTPException(422, "il dataset contiene valori mancanti: vanno completati nella preparazione")
    costanti = [v for v, s in zip(variabili, X.std(axis=0)) if s == 0]
    if costanti:
        raise HTTPException(422, f"variabili costanti, la correlazione non e' definita: {costanti}")
    return d, X, (d[colonna_esito].to_numpy() == valori[1]).astype(int)


@app.get("/salute")
def salute() -> dict:
    return {"stato": "attivo"}


@app.post("/costruisci", response_model=Risposta)
def costruisci_matrice(r: Richiesta) -> Risposta:
    t0 = time.time()
    d, X, y = dati(r.dataset, r.impronta, r.colonna_esito, r.variabili, r.k)
    n = len(r.variabili)

    try:
        perm = permutazione(n, r.ampiezza, r.replica, SEME)
    except ValueError as errore:
        raise HTTPException(422, str(errore)) from errore
    # Spostare una variabile porta con se' la sua rilevanza, la sua riga e la sua colonna.
    I, R = ingredienti(X, y)
    Q, costante, peso = costruisci(I[perm], R[np.ix_(perm, perm)], r.k, r.alfa)
    return Risposta(dataset=r.dataset, n=n, k=r.k, alfa=r.alfa, ampiezza=r.ampiezza, replica=r.replica,
                    seme=SEME, variabili_spostate=spostate(n, r.ampiezza),
                    permutazione=[int(j) for j in perm], variabili_per_qubit=[r.variabili[j] for j in perm],
                    matrice=Q.tolist(), costante=float(costante), peso_vincolo=float(peso),
                    righe=len(d), secondi=round(time.time() - t0, 3))


@app.post("/tara")
def tara_alfa(r: RichiestaTaratura) -> dict:
    """alfa per il problema, con la regola del capitolo 4 sulle cinque parti dello sviluppo."""
    t0 = time.time()
    d, X, y = dati(r.dataset, r.impronta, r.colonna_esito, r.variabili, r.k)
    if r.colonna_gruppo is not None and r.colonna_gruppo not in d.columns:
        raise HTTPException(422, f"colonna '{r.colonna_gruppo}' non presente nel dataset")
    gruppi = None if r.colonna_gruppo is None else d[r.colonna_gruppo].to_numpy()
    esito = tara(X, y, gruppi, r.k, SEME_PARTI)
    return dict(dataset=r.dataset, n=len(r.variabili), k=r.k, righe=len(d), **esito,
                secondi=round(time.time() - t0, 1))
