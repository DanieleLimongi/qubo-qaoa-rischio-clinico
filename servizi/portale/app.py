"""Portale di controllo: la pagina web e l'interfaccia REST che conduce la pipeline.

La pagina (cartella statico/) mostra i microservizi come una catena di nodi, ciascuno con il suo regolatore,
avvia tarature, esecuzioni e campagne e consulta il registro. Parla solo con questa interfaccia, che chiama i
microservizi attraverso pipeline.py e conduce i lavori in sottofondo (lavoro.py). Il portale non fa calcoli e non
legge i dati: i dataset li carica, li descrive e li cancella il servizio Dati, e il portale ne prende colonne e
impronta. alfa e numero di strati non si impostano a mano: vengono dalla taratura del problema (dataset con la sua
impronta, n, k), che il lavoro esegue in automatico la prima volta e registra. Il massimo di n e' il numero di
qubit che il QAOA sa simulare.

    GET    /api/stato                  servizi attivi, dataset caricati e tarature registrate
    GET    /api/dataset/{nome}         la descrizione di un dataset, con le etichette e le prime righe
    POST   /api/dataset                carica un dataset: il modulo passa com'e' al servizio Dati
    DELETE /api/dataset/{nome}         cancella un dataset, se nessun lavoro in corso lo usa
    POST   /api/piano                  il piano di un'esecuzione o di una campagna, senza eseguirlo
    POST   /api/lavori                 avvia un lavoro: esecuzione, campagna o taratura
    GET    /api/lavori/ultimo          lo stato dell'ultimo lavoro
    POST   /api/lavori/{id}/autorizza  dopo il LASSO, autorizza la campagna
    POST   /api/lavori/{id}/annulla    ferma il lavoro
    GET    /api/registro               le esecuzioni registrate, dalla piu' recente
    GET    /api/registro/{id}          un'esecuzione completa, con la matrice e le distribuzioni
    GET    /salute                     risponde se il portale e' attivo

Dentro Docker lo avvia docker compose; in locale, dalla cartella del portale:
    URL_LASSO=http://localhost:8001 URL_QUBO=http://localhost:8002 URL_QAOA=http://localhost:8003 \\
    URL_VALUTAZIONE=http://localhost:8004 URL_DATI=http://localhost:8005 \\
    REGISTRO=../../data/esecuzioni/registro.jsonl TARATURE=../../data/esecuzioni/tarature.jsonl \\
    uvicorn app:app --port 8501
"""

from __future__ import annotations

import json
import os
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import run_in_threadpool

from lavoro import Lavoro
from pipeline import (Configurazione, ErroreServizio, Problema, attivo, chiama, controlla, lasso_pronto,
                      leggi_registro, nome_errori, piano_campagna, registrata, riferimento_di, sintesi, taratura_di)

URL = dict(lasso=os.environ.get("URL_LASSO", "http://localhost:8001"),
           qubo=os.environ.get("URL_QUBO", "http://localhost:8002"),
           qaoa=os.environ.get("URL_QAOA", "http://localhost:8003"),
           valutazione=os.environ.get("URL_VALUTAZIONE", "http://localhost:8004"),
           dati=os.environ.get("URL_DATI", "http://localhost:8005"))
# il limite dei file caricati, lo stesso del servizio Dati: oltre, il portale rifiuta senza leggere
LIMITE_MB = int(os.environ.get("LIMITE_MB", "200"))
REGISTRO = Path(os.environ.get("REGISTRO", "/registro/registro.jsonl"))
TARATURE = Path(os.environ.get("TARATURE", "/registro/tarature.jsonl"))
STATICO = Path(__file__).parent / "statico"

app = FastAPI(title="Portale di controllo", version="1.0")
_lucchetto = threading.Lock()
_ultimo: Lavoro | None = None


@app.middleware("http")
async def senza_cache(richiesta: Request, prosegui):
    """Il browser deve ricontrollare pagina, stili e script a ogni visita."""
    risposta = await prosegui(richiesta)
    if not richiesta.url.path.startswith("/api"):
        risposta.headers["Cache-Control"] = "no-cache"
    return risposta


class Richiesta(BaseModel):
    tipo: Literal["esecuzione", "campagna", "taratura"] = "esecuzione"
    dataset: str = Field(description="nome del dataset nel servizio Dati: esito, gruppi e impronta vengono da li'")
    colonna_esito: str | None = Field(None, description="se c'e', deve essere la colonna dell'esito del dataset")
    colonna_gruppo: str | None = Field(None, description="se c'e', deve essere la colonna dei gruppi del dataset")
    n: int = Field(ge=3, description="regolatore K1")
    k: int = Field(ge=2, description="quante variabili deve contenere la selezione finale")
    ampiezza: int = Field(0, ge=0, le=100, description="regolatore K2")
    replica: int = Field(0, ge=0, le=99, description="quale permutazione di quell'ampiezza, da 0")
    errori: str = Field("nessuno", description="regolatore K3: nessuno, calibrazione o cz-<percentuale> fino a 1")
    schema_qubit: str | None = Field(None, alias="schema", pattern="^[01]+$", description="K3: qubit con gli "
                                     "errori, uno per qubit; None = lo schema predefinito 0 0 1 1 0 ripetuto")
    regolatore: Literal["K1", "K2", "K3"] | None = Field(None, description="in una campagna, il regolatore che varia")
    valori: list[int | str] = Field(default_factory=list, description="i valori del regolatore che varia")
    repliche: int = Field(3, ge=1, le=10, description="campagna su K2: permutazioni per ampiezza")
    model_config = dict(populate_by_name=True)

    @field_validator("errori")
    @classmethod
    def _errori(cls, v: str) -> str:
        return nome_errori(v)


def servizio_dati(metodo: str, percorso: str, corpo: bytes | None = None, tipo: str | None = None,
                  attesa: float = 30) -> dict:
    """Una richiesta al servizio Dati. I suoi rifiuti arrivano alla pagina con lo stesso codice e lo stesso motivo."""
    req = urllib.request.Request(URL["dati"] + percorso, data=corpo, method=metodo,
                                 headers={"Content-Type": tipo} if tipo else {})
    try:
        with urllib.request.urlopen(req, timeout=attesa) as risposta:
            return json.loads(risposta.read() or b"{}")
    except urllib.error.HTTPError as errore:
        try:
            dettaglio = json.loads(errore.read()).get("detail")
        except ValueError:
            dettaglio = errore.reason
        raise HTTPException(errore.code, dettaglio) from errore
    except (urllib.error.URLError, TimeoutError) as errore:
        raise HTTPException(503, f"il servizio Dati non risponde: {errore}") from errore


def dataset_di(nome: str) -> dict:
    """Le voci del dataset nell'elenco del servizio Dati: colonne, conteggi e impronta."""
    for d in servizio_dati("GET", "/dataset")["dataset"]:
        if d["nome"] == nome:
            if not d.get("impronta"):
                raise HTTPException(422, f"il dataset '{nome}' non ha l'impronta: va ricaricato")
            return d
    raise HTTPException(404, f"dataset '{nome}' non trovato: si carica dal nodo Dati")


def n_massimo() -> int | None:
    """Quanti qubit sa simulare il QAOA, cioe' il massimo di n; None se non risponde."""
    try:
        return chiama(URL["qaoa"], "/salute", attesa=10).get("n_massimo")
    except ErroreServizio:
        return None


def tarati(p: Problema) -> tuple[float | None, int | None]:
    """alfa e strati registrati per il problema; None se la taratura non c'e' ancora: la fa il lavoro."""
    t = taratura_di(TARATURE, p)
    return (None, None) if t is None else (t["alfa"], t["strati"])


def con_riferimenti(p: list[Configurazione]) -> list[Configurazione]:
    """Mette prima di ogni configurazione il riferimento di cui riusa angoli e peso, se non e' gia' nel piano o nel
    registro."""
    out: list[Configurazione] = []
    for c in p:
        r = riferimento_di(c)
        if r is not None and r not in out and registrata(r, REGISTRO) is None:
            out.append(r)
        if c not in out:
            out.append(c)
    return out


def piano(r: Richiesta) -> list:
    d = dataset_di(r.dataset)
    esito, gruppo = d["colonna_esito"], d.get("colonna_gruppo") or None
    for campo, chiesta, vera in (("dell'esito", r.colonna_esito, esito), ("dei gruppi", r.colonna_gruppo, gruppo)):
        if chiesta is not None and (chiesta or None) != vera:
            raise HTTPException(422, f"la colonna {campo} del dataset '{r.dataset}' e' {vera or 'nessuna'}, "
                                     f"non {chiesta or 'nessuna'}")
    problema = lambda n: Problema(r.dataset, d["impronta"], esito, gruppo, n, r.k)  # noqa: E731
    massimo = n_massimo()
    try:
        enne = r.valori if r.regolatore == "K1" and r.tipo == "campagna" else [r.n]
        if r.tipo == "campagna" and r.regolatore in ("K1", "K2") and not all(isinstance(v, int) for v in r.valori):
            raise ValueError(f"i valori di {r.regolatore} sono numeri interi")
        if massimo and any(isinstance(v, int) and v > massimo for v in enne):
            raise ValueError(f"n puo' arrivare al massimo a {massimo}, i qubit che il QAOA sa simulare")
        if any(isinstance(v, int) and v > d["colonne_candidate"] for v in enne):
            raise ValueError(f"il dataset '{r.dataset}' ha {d['colonne_candidate']} colonne candidate: "
                             f"n non puo' superarle")
        if any(isinstance(v, int) and v < 3 for v in enne):
            raise ValueError("n deve essere almeno 3")
        if not 2 <= r.k < min(enne):
            raise ValueError(f"k = {r.k} deve essere almeno 2 e minore di n = {min(enne)}")
        if r.tipo == "taratura":
            return [problema(r.n)]
        alfa, strati = tarati(problema(r.n)) if r.tipo == "esecuzione" or r.regolatore != "K1" else (None, None)
        if r.schema_qubit is not None and len(r.schema_qubit) != r.n:
            raise ValueError(f"lo schema degli errori ha un valore per ognuno dei {r.n} qubit")
        rif = Configurazione(r.dataset, d["impronta"], esito, gruppo, r.n, r.k, alfa, strati,
                             r.ampiezza, r.replica if r.ampiezza else 0, r.errori, r.schema_qubit)
        if r.tipo == "esecuzione":
            controlla(rif)
            return con_riferimenti([rif])
        if r.regolatore is None:
            raise ValueError("una campagna fa variare un regolatore: K1, K2 o K3")
        if r.regolatore == "K3":
            if not all(isinstance(v, str) for v in r.valori):
                raise ValueError("i valori di K3 sono configurazioni degli errori: nessuno, calibrazione o cz-x")
            r.valori = [nome_errori(v) for v in r.valori]
        if r.regolatore == "K2" and any(not 0 <= v <= 100 for v in r.valori):
            raise ValueError("le ampiezze di K2 vanno da 0 a 100")
        if not [v for v in r.valori if r.regolatore == "K1" or v not in (0, "nessuno")]:
            raise ValueError(f"scegliere almeno un valore di {r.regolatore}")
        valori = sorted(set(r.valori)) if r.regolatore != "K3" else list(r.valori)
        return con_riferimenti(piano_campagna(rif, r.regolatore, valori, r.repliche,
                                              tarate=lambda n: tarati(problema(n))))
    except ValueError as errore:
        raise HTTPException(422, str(errore)) from errore


def cerca(id: str) -> Lavoro:
    if _ultimo is None or _ultimo.id != id:
        raise HTTPException(404, f"lavoro {id} non trovato")
    return _ultimo


@app.get("/salute")
def salute() -> dict:
    return {"stato": "attivo"}


@app.get("/api/stato")
def stato() -> dict:
    massimo = n_massimo()
    servizi = {s: "attivo" if (massimo if s == "qaoa" else attivo(u)) else "spento" for s, u in URL.items()}
    elenco = []
    if servizi["dati"] == "attivo":
        try:
            elenco = servizio_dati("GET", "/dataset", attesa=10)["dataset"]
        except HTTPException:
            servizi["dati"] = "spento"
    tarature = [{x: t[x] for x in ("id", "quando", "problema", "alfa", "strati", "peso_modello_completo",
                                     "variabili", "secondi")} | ({"origine": t["origine"]} if "origine" in t else {})
                for t in leggi_registro(TARATURE)]
    return dict(servizi=servizi, n_massimo=massimo, dataset=sorted(elenco, key=lambda d: d["nome"]),
                limite_mb=LIMITE_MB, tarature=tarature)


@app.get("/api/dataset/{nome}")
def descrizione(nome: str) -> dict:
    return servizio_dati("GET", f"/dataset/{urllib.parse.quote(nome, safe='')}")


@app.post("/api/dataset", status_code=201)
async def carica(richiesta: Request) -> dict:
    """Il modulo con i file passa com'e' al servizio Dati, che controlla, divide e salva."""
    if int(richiesta.headers.get("content-length") or 0) > (LIMITE_MB + 1) * 1024 * 1024:
        raise HTTPException(413, f"i file superano il limite di {LIMITE_MB} MB")
    tipo = richiesta.headers.get("content-type", "")
    if not tipo.startswith("multipart/form-data"):
        raise HTTPException(415, "il caricamento e' un modulo multipart/form-data")
    corpo = await richiesta.body()
    return await run_in_threadpool(servizio_dati, "POST", "/dataset", corpo, tipo, 600)


@app.delete("/api/dataset/{nome}")
def cancella(nome: str) -> dict:
    with _lucchetto:
        if _ultimo and _ultimo.attivo and any(c.dataset == nome for c in _ultimo.piano):
            raise HTTPException(409, f"un lavoro in corso usa il dataset '{nome}': va finito o annullato prima")
        return servizio_dati("DELETE", f"/dataset/{urllib.parse.quote(nome, safe='')}")


@app.post("/api/piano")
def anteprima(r: Richiesta) -> dict:
    p = piano(r)
    return dict(tipo=r.tipo, regolatore=r.regolatore, piano=[asdict(c) for c in p],
                lasso_nuovi=sorted({c.n for c in p if not lasso_pronto(URL["lasso"], c)}),
                tarature_da_fare=sorted({c.n for c in p if getattr(c, "alfa", 0) is None}),
                gia_registrate=0 if r.tipo != "campagna" else sum(registrata(c, REGISTRO) is not None for c in p))


@app.post("/api/lavori")
def avvia(r: Richiesta) -> dict:
    global _ultimo
    p = piano(r)
    with _lucchetto:
        if _ultimo and _ultimo.attivo:
            raise HTTPException(409, "c'e' gia' un lavoro in corso: va finito o annullato prima")
        _ultimo = Lavoro(r.tipo, p, r.regolatore, URL, REGISTRO, TARATURE)
        _ultimo.avvia()
    return _ultimo.stato()


@app.get("/api/lavori/ultimo")
def ultimo() -> dict | None:
    return _ultimo.stato() if _ultimo else None


@app.post("/api/lavori/{id}/autorizza")
def autorizza(id: str) -> dict:
    lavoro = cerca(id)
    if lavoro.fase != "attesa":
        raise HTTPException(409, "il lavoro non aspetta un'autorizzazione")
    lavoro.autorizza()
    return lavoro.stato()


@app.post("/api/lavori/{id}/annulla")
def annulla(id: str) -> dict:
    lavoro = cerca(id)
    lavoro.annulla()
    return lavoro.stato()


@app.get("/api/registro")
def registro() -> list[dict]:
    return [sintesi(e) for e in reversed(leggi_registro(REGISTRO))]


@app.get("/api/registro/{id}")
def esecuzione(id: str) -> dict:
    for e in leggi_registro(REGISTRO):
        if e["id"] == id:
            return e
    raise HTTPException(404, f"esecuzione {id} non trovata")


app.mount("/", StaticFiles(directory=STATICO, html=True), name="pagina")
