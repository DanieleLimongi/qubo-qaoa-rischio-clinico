"""Microservizio 1: selezione LASSO con il regolatore K1 (numero di variabili).

Riceve il nome di un dataset preparato, cioe' una tabella nella cartella dei
dati, la colonna dell'esito, la colonna dei gruppi e il numero n di variabili.
Restituisce le n variabili scelte dal LASSO con i loro pesi. Non conosce il
dominio dei dati: le colonne candidate sono tutte quelle diverse dall'esito e
dai gruppi.

    POST /seleziona   la selezione
    GET  /salute      risponde se il servizio e' attivo

Avvio in locale, dalla cartella del servizio:
    CARTELLA_DATI=../../data/processed/preparato uvicorn app:app --port 8001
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

from selezione import seleziona

CARTELLA = Path(os.environ.get("CARTELLA_DATI", "/dati"))
# Ogni variabile diventa un qubit: il limite viene dai qubit disponibili.
N_MASSIMO = int(os.environ.get("N_MASSIMO", "40"))
NOME_VALIDO = re.compile(r"^[A-Za-z0-9_-]+$")

app = FastAPI(title="Microservizio 1 - selezione LASSO", version="0.1")


class Richiesta(BaseModel):
    dataset: str = Field(description="nome della tabella preparata, senza estensione")
    colonna_esito: str = Field(description="colonna con l'esito da prevedere, a due valori")
    colonna_gruppo: str | None = Field(None, description="colonna dei gruppi, per esempio i pazienti")
    n: int = Field(ge=1, description="regolatore K1: numero di variabili da consegnare")


class Risposta(BaseModel):
    dataset: str
    n: int
    variabili: list[str]
    pesi: list[float]
    penalita_C: float
    esatto: bool
    passi_bisezione: int
    righe: int
    colonne_candidate: int
    secondi: float


@lru_cache(maxsize=4)
def leggi(nome: str) -> pd.DataFrame:
    return pd.read_parquet(CARTELLA / f"{nome}.parquet")


@app.get("/salute")
def salute() -> dict:
    return {"stato": "attivo"}


@app.post("/seleziona", response_model=Risposta)
def seleziona_variabili(r: Richiesta) -> Risposta:
    t0 = time.time()
    if not NOME_VALIDO.match(r.dataset):
        raise HTTPException(422, "nome del dataset non valido")
    if not (CARTELLA / f"{r.dataset}.parquet").exists():
        raise HTTPException(404, f"dataset '{r.dataset}' non trovato")
    if r.n > N_MASSIMO:
        raise HTTPException(422, f"n = {r.n} supera il massimo di {N_MASSIMO} variabili")
    d = leggi(r.dataset)
    for colonna in (r.colonna_esito, r.colonna_gruppo):
        if colonna is not None and colonna not in d.columns:
            raise HTTPException(422, f"colonna '{colonna}' non presente nel dataset")

    # L'esito deve essere binario (capitolo 5): il caso con piu' classi e' uno
    # sviluppo futuro, una classe contro tutte le altre.
    valori = np.sort(d[r.colonna_esito].dropna().unique())
    if len(valori) != 2:
        raise HTTPException(422, f"l'esito deve avere esattamente due valori, ne ha {len(valori)}")
    escluse = {r.colonna_esito, r.colonna_gruppo}
    candidate = [c for c in d.columns if c not in escluse]
    X = np.ascontiguousarray(d[candidate].to_numpy(dtype=float))
    if np.isnan(X).any():
        raise HTTPException(422, "il dataset contiene valori mancanti: vanno completati nella preparazione")
    y = (d[r.colonna_esito].to_numpy() == valori[1]).astype(int)

    try:
        s = seleziona(X, y, r.n)
    except ValueError as errore:
        raise HTTPException(422, str(errore)) from errore
    return Risposta(dataset=r.dataset, n=r.n, variabili=[candidate[j] for j in s["indici"]],
                    pesi=[float(p) for p in s["pesi"]], penalita_C=s["C"], esatto=s["esatto"],
                    passi_bisezione=s["passi"], righe=len(d), colonne_candidate=len(candidate),
                    secondi=round(time.time() - t0, 1))
