"""Microservizio 2: costruzione della matrice QUBO con il regolatore K2.

Riceve il nome di un dataset preparato, la colonna dell'esito, i nomi delle n
variabili scelte dal primo microservizio e il numero k di variabili che la
selezione finale deve contenere. Legge dal dataset le colonne di quelle
variabili, calcola rilevanza e ridondanza e costruisce la matrice QUBO con le
variabili nell'ordine dato dalla permutazione richiesta (regolatore K2).
Restituisce la matrice, la permutazione applicata e l'ordine delle variabili
sui qubit, con cui i bit misurati dal QAOA tornano ai nomi delle variabili.

    POST /costruisci  la matrice
    POST /tara        la taratura di alfa per il problema (dataset, n variabili, k): regola del capitolo 4,
                      in taratura.py; si esegue una volta per problema, prima delle campagne
    GET  /salute      risponde se il servizio e' attivo

alfa non ha un valore predefinito: si indica nella richiesta, di solito quello restituito da /tara.

Avvio in locale, dalla cartella del servizio:
    CARTELLA_DATI=../../data/processed/preparato uvicorn app:app --port 8002
"""

from __future__ import annotations

import os
import re
import time
from functools import lru_cache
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

app = FastAPI(title="Microservizio 2 - matrice QUBO", version="1.0")


class Richiesta(BaseModel):
    dataset: str = Field(description="nome della tabella preparata, senza estensione")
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
    dataset: str = Field(description="nome della tabella preparata, senza estensione")
    colonna_esito: str = Field(description="colonna con l'esito da prevedere, a due valori")
    colonna_gruppo: str | None = Field(None, description="le parti si formano per gruppo, per esempio i pazienti")
    variabili: list[str] = Field(min_length=3, description="le n variabili scelte dal LASSO, nel suo ordine")
    k: int = Field(ge=2, description="quante variabili deve contenere la selezione finale, meno di n")


@lru_cache(maxsize=4)
def leggi(nome: str) -> pd.DataFrame:
    return pd.read_parquet(CARTELLA / f"{nome}.parquet")


def dati(dataset: str, colonna_esito: str, variabili: list[str], k: int) -> tuple[pd.DataFrame, np.ndarray, np.ndarray]:
    """Controlla la richiesta e restituisce la tabella, le colonne delle variabili e l'esito a 0/1."""
    if not NOME_VALIDO.match(dataset):
        raise HTTPException(422, "nome del dataset non valido")
    if not (CARTELLA / f"{dataset}.parquet").exists():
        raise HTTPException(404, f"dataset '{dataset}' non trovato")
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
    d = leggi(dataset)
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
    d, X, y = dati(r.dataset, r.colonna_esito, r.variabili, r.k)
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
    d, X, y = dati(r.dataset, r.colonna_esito, r.variabili, r.k)
    if r.colonna_gruppo is not None and r.colonna_gruppo not in d.columns:
        raise HTTPException(422, f"colonna '{r.colonna_gruppo}' non presente nel dataset")
    gruppi = None if r.colonna_gruppo is None else d[r.colonna_gruppo].to_numpy()
    esito = tara(X, y, gruppi, r.k, SEME_PARTI)
    return dict(dataset=r.dataset, n=len(r.variabili), k=r.k, righe=len(d), **esito,
                secondi=round(time.time() - t0, 1))
