"""Microservizio 5: i dati.

E' l'unico servizio che scrive nella cartella dei dataset. Riceve dal portale le tabelle caricate, le controlla,
divide sviluppo e test quando serve e salva ogni dataset nella sua cartella, con un'impronta del contenuto che
permette di riconoscere gli stessi dati anche sotto un altro nome. LASSO, QUBO e valutazione leggono i dataset
in sola lettura. Non conosce il dominio dei dati.

    GET    /dataset          i dataset caricati, con conteggi e impronta
    GET    /dataset/{nome}   la descrizione di un dataset, con le etichette e le prime righe dello sviluppo
    POST   /dataset          carica un dataset: una tabella da dividere, oppure sviluppo e test gia' divisi
    DELETE /dataset/{nome}   cancella un dataset
    GET    /salute           risponde se il servizio e' attivo

Avvio in locale, dalla cartella del servizio:
    CARTELLA_DATI=../../data/dataset uvicorn app:app --port 8005
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from starlette.concurrency import run_in_threadpool

from carica import (NOME_VALIDO, SEME, ErroreDati, GiaPresente, cancella, elenca, leggi_descrizione,
                    leggi_tabella, prepara, salva)

CARTELLA = Path(os.environ.get("CARTELLA_DATI", "/dati"))
LIMITE_MB = int(os.environ.get("LIMITE_MB", "200"))
RIGHE_ANTEPRIMA = 5

app = FastAPI(title="Microservizio 5 - dati", version="0.2")


def pulito(valore: str | None) -> str | None:
    """I campi lasciati vuoti nel modulo valgono come non indicati."""
    return (valore.strip() or None) if isinstance(valore, str) else valore


def senza_etichette(d: dict) -> dict:
    return {k: v for k, v in d.items() if k != "etichette"} | {"etichette": len(d.get("etichette") or {})}


@app.get("/salute")
def salute() -> dict:
    return {"stato": "attivo", "limite_mb": LIMITE_MB}


@app.get("/dataset")
def dataset() -> dict:
    return {"dataset": [senza_etichette(d) for d in elenca(CARTELLA)]}


@app.get("/dataset/{nome}")
def descrivi(nome: str) -> dict:
    descrizione = leggi_descrizione(CARTELLA / nome) if NOME_VALIDO.match(nome) else None
    if descrizione is None or not (CARTELLA / nome / "sviluppo.parquet").is_file():
        raise HTTPException(404, f"dataset '{nome}' non trovato")
    prime = pd.read_parquet(CARTELLA / nome / "sviluppo.parquet").head(RIGHE_ANTEPRIMA)
    if prime.index.name is not None:
        prime = prime.reset_index()
    return descrizione | {"nome": nome, "anteprima": json.loads(prime.to_json(orient="split", index=False))}


@app.post("/dataset", status_code=201)
async def carica(nome: str = Form(..., description="nome del dataset: lettere, cifre, '-' e '_'"),
                 colonna_esito: str | None = Form(None, description="colonna dell'esito, 0 o 1"),
                 colonna_gruppo: str | None = Form(None, description="colonna dei gruppi, per esempio i pazienti"),
                 indice: str | None = Form(None, description="colonna che identifica le righe, se c'e'"),
                 seme: int = Form(SEME, description="seme della divisione, se si carica una tabella sola"),
                 tabella: UploadFile | None = File(None, description="una tabella da dividere in sviluppo e test"),
                 sviluppo: UploadFile | None = File(None, description="la tabella di sviluppo, gia' divisa"),
                 test: UploadFile | None = File(None, description="la tabella di test, gia' divisa"),
                 descrizione: UploadFile | None = File(None, description="descrizione.json: colonne ed etichette")
                 ) -> dict:
    nome = nome.strip()
    if not NOME_VALIDO.match(nome):
        raise HTTPException(422, "nome non valido: da 1 a 40 caratteri fra lettere, cifre, '-' e '_'")
    if (CARTELLA / nome).exists():
        raise HTTPException(409, f"esiste gia' un dataset '{nome}': scegli un altro nome o cancella quello vecchio")
    file = {k: f for k, f in (("tabella", tabella), ("sviluppo", sviluppo), ("test", test),
                              ("descrizione", descrizione)) if f is not None and f.filename}
    limite = LIMITE_MB * 1024 * 1024
    if sum(f.size or 0 for f in file.values()) > limite:
        raise HTTPException(413, f"i file superano il limite di {LIMITE_MB} MB")
    contenuti = {k: await f.read() for k, f in file.items()}
    if sum(len(c) for c in contenuti.values()) > limite:
        raise HTTPException(413, f"i file superano il limite di {LIMITE_MB} MB")

    extra: dict = {}
    if "descrizione" in contenuti:
        try:
            extra = json.loads(contenuti["descrizione"].decode("utf-8-sig"))
        except (UnicodeDecodeError, ValueError) as errore:
            raise HTTPException(422, f"la descrizione non e' un file JSON valido ({errore})") from errore
        if not isinstance(extra, dict):
            raise HTTPException(422, "la descrizione deve essere un oggetto JSON")
    esito = pulito(colonna_esito) or pulito(extra.get("colonna_esito"))
    gruppo = pulito(colonna_gruppo) or pulito(extra.get("colonna_gruppo"))

    def lavora() -> dict:
        tabelle = {k: leggi_tabella(contenuti[k], file[k].filename) for k in ("tabella", "sviluppo", "test")
                   if k in contenuti}
        s, t, d = prepara(**tabelle, esito=esito, gruppo=gruppo, indice=pulito(indice),
                          etichette=extra.get("etichette") if isinstance(extra.get("etichette"), dict) else None,
                          seme=seme, nome=nome)
        salva(CARTELLA, nome, s, t, d)
        return d

    try:
        # lettura, controlli e divisione in un thread a parte: durante un caricamento grande il servizio risponde
        d = await run_in_threadpool(lavora)
    except GiaPresente as errore:
        raise HTTPException(409, str(errore)) from errore
    except ErroreDati as errore:
        raise HTTPException(422, str(errore)) from errore
    return senza_etichette(d)


@app.delete("/dataset/{nome}")
def elimina(nome: str) -> dict:
    try:
        cancella(CARTELLA, nome)
    except FileNotFoundError as errore:
        raise HTTPException(404, f"dataset '{nome}' non trovato") from errore
    return {"cancellato": nome}
