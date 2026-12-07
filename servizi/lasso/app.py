"""Microservizio 1: selezione LASSO con il regolatore K1 (numero di variabili).

Riceve il nome di un dataset, cioe' la sua cartella scritta dal servizio Dati,
la colonna dell'esito, la colonna dei gruppi e il numero n di variabili; lavora
sull'insieme di sviluppo. Restituisce le n variabili scelte dal LASSO con i
loro pesi. Non conosce il dominio dei dati: le colonne candidate sono tutte
quelle diverse dall'esito e dai gruppi.

    POST /seleziona   la selezione
    GET  /salute      risponde se il servizio e' attivo

Avvio in locale, dalla cartella del servizio:
    CARTELLA_DATI=../../data/dataset uvicorn app:app --port 8001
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

from selezione import seleziona

CARTELLA = Path(os.environ.get("CARTELLA_DATI", "/dati"))
# Ogni variabile diventa un qubit: il limite viene dai qubit disponibili.
N_MASSIMO = int(os.environ.get("N_MASSIMO", "40"))
NOME_VALIDO = re.compile(r"^[A-Za-z0-9_-]+$")
TABELLE_IN_MEMORIA = 2

app = FastAPI(title="Microservizio 1 - selezione LASSO", version="0.2")
_tabelle: OrderedDict[tuple, pd.DataFrame] = OrderedDict()
_lucchetto = threading.Lock()


class Richiesta(BaseModel):
    dataset: str = Field(description="nome del dataset, la sua cartella nel servizio Dati")
    impronta: str | None = Field(None, description="se c'e', l'impronta che il dataset deve avere")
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


@app.get("/salute")
def salute() -> dict:
    return {"stato": "attivo"}


@app.post("/seleziona", response_model=Risposta)
def seleziona_variabili(r: Richiesta) -> Risposta:
    t0 = time.time()
    if r.n > N_MASSIMO:
        raise HTTPException(422, f"n = {r.n} supera il massimo di {N_MASSIMO} variabili")
    d = tabella(r.dataset, r.impronta)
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
