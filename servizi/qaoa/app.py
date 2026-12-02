"""Microservizio 3: QAOA con il regolatore K3 (rumore sintetico di ibm_fez).

Riceve una matrice QUBO nell'ordine dei qubit e non conosce i nomi delle variabili: i qubit tornano alle variabili
attraverso l'ordine restituito dal QUBO. Due modalita'.

Nucleo, per qualunque matrice QUBO triangolare superiore con la sua costante (un elemento sotto la diagonale si
somma a quello simmetrico sopra):
    POST /nucleo   angoli cercati sull'energia media, probabilita' esatte con o senza errori e configurazioni piu'
                   probabili con la loro energia, senza alcun vincolo

Selezione di esattamente k elementi, con la matrice che contiene il vincolo come penalita' lambda0 (sum x - k)^2,
come la restituisce il secondo microservizio, e il limite (l'energia di una ripetizione senza misure valide):
    POST /esegui   angoli, peso del vincolo, probabilita' esatte, B ripetizioni con la regola di selezione e
                   indicatori A1-A3. Con `peso` e `angoli` nella richiesta non si cerca nulla: si simula soltanto
                   (permutazioni e intensita', che riusano angoli e peso della configurazione di riferimento)
    POST /strati   scelta congiunta di strati e peso sul modello completo di ibm_fez (taratura, una volta per
                   problema)

    GET  /salute   se il servizio e' attivo, quanti qubit sa simulare e i valori della calibrazione

Il nucleo e' in nucleo.py; cardinalita.py aggiunge cio' che presuppone il vincolo sul numero di elementi scelti. circuito.py e' il modulo del 3/11, che il servizio non usa piu' e che resta qui perche'
lo importano gli script delle campagne in reports/campagne.

Angoli e probabilita' dipendono solo da matrice, peso, strati ed errori, e restano in memoria: le richieste che
cambiano soltanto il seme o il numero di ripetizioni non rifanno ne' la ricerca ne' la simulazione.

Avvio in locale, dalla cartella del servizio:
    uvicorn app:app --port 8003
"""

from __future__ import annotations

import hashlib
import os
import threading
import time
from collections import OrderedDict
from typing import Literal

import numpy as np
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from cardinalita import DIMEZZAMENTI, Problema
from nucleo import (STRATI_MASSIMI, Fez, Schema, Vettore, angoli_qubo, energie, ising, logico, mediane, pulisci,
                    scalate)

N_MASSIMO = int(os.environ.get("N_MASSIMO", "12"))   # con gli errori la matrice densita' ha 4^n elementi
IN_MEMORIA = 256

app = FastAPI(title="Microservizio 3 - QAOA", version="1.1")
_lucchetto = threading.Lock()
_angoli: dict[tuple, dict] = {}                       # (problema, p) -> {d: (angoli, energia, ricerca)}
_angoli_nucleo: dict[tuple, tuple] = {}               # (matrice, p) -> (energia, angoli, ricerca)
_prob: OrderedDict[tuple, tuple] = OrderedDict()      # (problema, errori, peso, angoli) -> (probabilita', cz)
_modelli: dict[tuple, Schema] = {}
_fez: dict[str, Fez] = {}                            # problema -> modello completo con la disposizione fissata
_mediane: dict | None = None


# ------------------------------------------------------------------ modelli dei dati

class Errori(BaseModel):
    schema_qubit: list[Literal[0, 1]] = Field(
        alias="schema", description="1 = qubit con gli errori di ibm_fez, 0 = qubit senza rumore proprio")
    cz: float | None = Field(None, gt=0, le=0.01, description="errore della CZ: tutti gli errori scalano dello "
                             "stesso fattore e T1, T2 si dividono; nessuno = i valori della calibrazione")
    model_config = dict(populate_by_name=True)


class Base(BaseModel):
    matrice: list[list[float]] = Field(description="n x n, triangolare superiore, nell'ordine dei qubit")
    costante: float = Field(0.0, description="costante dell'energia, k^2 lambda0 nella formulazione della tesi")
    k: int = Field(ge=1, description="elementi da scegliere: una misura e' valida con esattamente k qubit a 1")
    peso_vincolo: float = Field(gt=0, description="lambda0, il peso con cui la penalita' (sum x - k)^2 e' scritta "
                                                  "nella matrice")
    limite: float = Field(description="energia di una ripetizione senza misure valide: il valore piu' alto "
                                      "possibile per un sottoinsieme valido (alfa nella formulazione della tesi)")
    misure: int = Field(100_000, ge=1, le=10_000_000, description="s, misure di un'esecuzione")
    ripetizioni: int = Field(2000, ge=1, le=5000, description="B, estrazioni di s misure dalle probabilita' esatte")
    seme: int = Field(2026, ge=0, description="seme delle ripetizioni; il criterio del peso usa seme + 1")


class Richiesta(Base):
    strati: int = Field(ge=1, le=STRATI_MASSIMI, description="p, strati del circuito")
    errori: Errori | None = Field(None, description="regolatore K3; nessuno = circuito senza errori")
    peso: float | None = Field(None, gt=0, description="peso del vincolo gia' scelto: con gli angoli, non si sceglie")
    angoli: list[float] | None = Field(None, description="angoli gia' pronti, prima i gamma e poi i beta, per il "
                                                         "peso indicato: non si cercano")


class RichiestaStrati(Base):
    strati_massimi: int = Field(STRATI_MASSIMI, ge=1, le=STRATI_MASSIMI)
    coppie: list[tuple[int, int]] | None = Field(
        None, description="coppie (strati, d) da provare, con peso lambda0/2^d; nessuna = tutte")


class RichiestaNucleo(BaseModel):
    matrice: list[list[float]] = Field(description="n x n nell'ordine dei qubit; un elemento sotto la diagonale si "
                                                   "somma a quello simmetrico sopra")
    costante: float = Field(0.0, description="costante dell'energia")
    strati: int = Field(ge=1, le=STRATI_MASSIMI, description="p, strati del circuito")
    errori: Errori | None = Field(None, description="regolatore K3; nessuno = circuito senza errori")
    angoli: list[float] | None = Field(None, description="angoli gia' pronti, prima i gamma e poi i beta: non si "
                                                         "cercano")
    migliori: int = Field(10, ge=1, le=1 << N_MASSIMO, description="configurazioni piu' probabili da restituire")


# ------------------------------------------------------------------------ aiuti

def matrice_qubo(righe: list[list[float]]) -> np.ndarray:
    """La matrice della richiesta, controllata e in forma triangolare superiore."""
    try:
        M = np.asarray(righe, dtype=float)
    except ValueError:
        raise HTTPException(422, "la matrice deve essere quadrata") from None
    if M.ndim != 2 or M.shape[0] != M.shape[1]:
        raise HTTPException(422, "la matrice deve essere quadrata")
    n = len(M)
    if n < 2:
        raise HTTPException(422, "servono almeno due qubit")
    if n > N_MASSIMO:
        raise HTTPException(422, f"{n} qubit superano il massimo di {N_MASSIMO} simulabili")
    if not np.isfinite(M).all():
        raise HTTPException(422, "la matrice contiene valori non finiti")
    return np.triu(M) + np.tril(M, -1).T                 # un triangolo inferiore si somma al superiore


def problema(r: Base) -> tuple[Problema, str]:
    Q = matrice_qubo(r.matrice)
    n = len(Q)
    if r.k >= n:
        raise HTTPException(422, f"k = {r.k} deve essere minore del numero di qubit ({n})")
    h = hashlib.sha256(np.ascontiguousarray(Q).tobytes())
    h.update(repr((float(r.costante), r.k, float(r.peso_vincolo), float(r.limite))).encode())
    return Problema(Q, r.costante, r.k, r.peso_vincolo, r.limite), h.hexdigest()


def calibrazione() -> dict:
    global _mediane
    with _lucchetto:
        if _mediane is None:
            _mediane = mediane()
        return _mediane


def modello(e: Errori, n: int) -> tuple[Schema, dict]:
    if len(e.schema_qubit) != n:
        raise HTTPException(422, f"lo schema deve avere {n} valori, uno per qubit: ne ha {len(e.schema_qubit)}")
    m = calibrazione() if e.cz is None else scalate(calibrazione(), e.cz)[0]
    chiave = (tuple(e.schema_qubit), e.cz)
    with _lucchetto:
        if chiave not in _modelli:
            _modelli[chiave] = Schema(tuple(e.schema_qubit), m)
        return _modelli[chiave], m


def angoli(pb: Problema, chiave: str, strati: int, tutti: bool = False) -> dict[int, dict]:
    """Gli angoli dei nove pesi a `strati` strati (con `tutti`, anche a ogni profondita' minore)."""
    profondita = range(1, strati + 1) if tutti else [strati]
    with _lucchetto:
        mancano = [p for p in profondita if (chiave, p) not in _angoli]
    if mancano:
        primo = pb.angoli_primo_peso(max(mancano))
        for p in mancano:
            e, a, info = primo[p]
            catena = pb.catena(p, (a, e, info))
            with _lucchetto:
                _angoli[(chiave, p)] = catena
    with _lucchetto:
        return {p: _angoli[(chiave, p)] for p in profondita}


def probabilita(chiave: tuple, calcola) -> tuple[np.ndarray, int]:
    with _lucchetto:
        if chiave in _prob:
            _prob.move_to_end(chiave)
            return _prob[chiave]
    valore = calcola()
    with _lucchetto:
        _prob[chiave] = valore
        while len(_prob) > IN_MEMORIA:
            _prob.popitem(last=False)
    return valore


def ricerca(info: dict | None) -> dict | None:
    return None if info is None else dict(info)


# ---------------------------------------------------------------------- chiamate

@app.get("/salute")
def salute() -> dict:
    m = calibrazione()
    return {"stato": "attivo", "n_massimo": N_MASSIMO, "strati_massimi": STRATI_MASSIMI,
            "calibrazione_ibm_fez": dict(cz=m["cz"], sx=m["sx"], lettura=m["lettura"], T1=m["T1"], T2=m["T2"])}


@app.post("/nucleo")
def nucleo_qaoa(r: RichiestaNucleo) -> dict:
    """Il nucleo senza vincolo: angoli cercati sull'energia media del circuito senza errori (o quelli indicati),
    probabilita' esatte con o senza errori e le configurazioni piu' probabili con la loro energia."""
    t0 = time.time()
    Q = matrice_qubo(r.matrice)
    n, p = len(Q), r.strati
    if r.angoli is not None and (len(r.angoli) != 2 * p or not np.isfinite(r.angoli).all()):
        raise HTTPException(422, f"con {p} strati servono {2 * p} angoli finiti, prima i gamma e poi i beta: ne "
                                 f"sono arrivati {len(r.angoli)}")
    d = energie(Q, r.costante)
    info = None
    if r.angoli is None:
        chiave = hashlib.sha256(np.ascontiguousarray(Q).tobytes() + repr(float(r.costante)).encode()).hexdigest()
        with _lucchetto:
            trovati = _angoli_nucleo.get((chiave, p))
        if trovati is None:
            per_p = angoli_qubo(d, n, p, float(np.abs(Q).max()) or 1.0)
            with _lucchetto:
                for q, v in per_p.items():
                    _angoli_nucleo[(chiave, q)] = v
            trovati = per_p[p]
        _, a, info = trovati
    else:
        a = np.asarray(r.angoli, dtype=float)
    ideale = pulisci(Vettore(d, np.zeros_like(d), d, n).prob(a))
    m = None
    if r.errori is None:
        pr, cz = ideale, 0
    else:
        sch, m = modello(r.errori, n)
        pr, cz = sch.prob(logico(*ising(Q), a))
        pr = pulisci(pr)
    ordine = np.argsort(-pr, kind="stable")[:r.migliori]
    return dict(
        n=n, strati=p,
        errori=None if r.errori is None else dict(schema=list(r.errori.schema_qubit), cz=m["cz"],
                                                   calibrazione=r.errori.cz is None),
        angoli_gamma=[float(x) for x in a[:p]], angoli_beta=[float(x) for x in a[p:]],
        angoli_dati=r.angoli is not None, ricerca=ricerca(info),
        energia_media=float(pr @ d), energia_media_senza_errori=float(ideale @ d),
        energia_uniforme=float(d.mean()), energia_minima=float(d.min()),
        configurazioni=[dict(indice=int(i), qubit=[q for q in range(n) if int(i) >> q & 1],
                             probabilita=float(pr[i]), energia=float(d[i])) for i in ordine],
        probabilita=[float(x) for x in pr], cz=int(cz), secondi=round(time.time() - t0, 2))


@app.post("/esegui")
def esegui(r: Richiesta) -> dict:
    t0 = time.time()
    pb, chiave = problema(r)
    if (r.peso is None) != (r.angoli is None):
        raise HTTPException(422, "peso e angoli vanno indicati insieme")
    if r.angoli is not None and (len(r.angoli) != 2 * r.strati or not np.isfinite(r.angoli).all()):
        raise HTTPException(422, f"con {r.strati} strati servono {2 * r.strati} angoli finiti, prima i gamma e poi "
                                 f"i beta: ne sono arrivati {len(r.angoli)}")
    sch, m = (None, None) if r.errori is None else modello(r.errori, pb.n)
    chiave_errori = None if r.errori is None else (tuple(r.errori.schema_qubit), r.errori.cz)

    if r.angoli is None:
        cat = angoli(pb, chiave, r.strati)[r.strati]
        tabella = {d: (pb.lam(d), cat[d][0], cat[d][2]) for d in range(DIMEZZAMENTI + 1)}
    else:
        tabella = {None: (float(r.peso), np.asarray(r.angoli, float), None)}

    def prob_di(d):
        lam, a, _ = tabella[d]

        def calcola():
            if sch is None:
                return pulisci(pb.ideale(a, lam)), 0
            pr, cz = sch.prob(pb.circuito(a, lam))
            return pulisci(pr), cz
        return probabilita((chiave, chiave_errori, r.strati, lam, a.tobytes()), calcola)

    if r.angoli is None:
        d_s, criteri = pb.scegli(lambda d: prob_di(d)[0], range(DIMEZZAMENTI + 1), r.misure, r.ripetizioni, r.seme)
    else:
        d_s, criteri = None, None
    lam, a, info = tabella[d_s]
    pr, cz = prob_di(d_s)
    ind = pb.indicatori(pr, r.misure, r.ripetizioni, r.seme)
    p = r.strati
    return dict(
        n=pb.n, k=pb.k, strati=p, candidati=pb.m, misure=r.misure, ripetizioni=r.ripetizioni, seme=r.seme,
        errori=None if r.errori is None else dict(schema=list(r.errori.schema_qubit), cz=m["cz"],
                                                   calibrazione=r.errori.cz is None),
        peso=lam, peso_dato=r.angoli is not None, d=d_s,
        criteri=None if criteri is None else [dict(d=d, peso=pb.lam(d), energia_media=v[0], senza_valide=v[1])
                                              for d, v in criteri.items()],
        angoli_gamma=[float(x) for x in a[:p]], angoli_beta=[float(x) for x in a[p:]], ricerca=ricerca(info),
        cz=int(cz), ottimo=pb.qubit(pb.j), energia_ottimo=float(pb.dv[pb.j]), **ind,
        secondi=round(time.time() - t0, 2))


@app.post("/strati")
def strati(r: RichiestaStrati) -> dict:
    """Le coppie (strati, peso) sul modello completo di ibm_fez; vince il criterio piu' basso, a parita' meno strati
    e poi il peso maggiore. La disposizione sul chip e' quella che il compilatore sceglie per il primo circuito (uno
    strato, lambda0) e resta la stessa nelle chiamate successive sullo stesso problema; gli scambi usano soltanto
    i collegamenti fra i qubit della disposizione."""
    t0 = time.time()
    pb, chiave = problema(r)
    tutte = [(p, d) for p in range(1, r.strati_massimi + 1) for d in range(DIMEZZAMENTI + 1)]
    coppie = tutte if r.coppie is None else sorted(set(map(tuple, r.coppie)))
    fuori = [c for c in coppie if c not in tutte]
    if fuori:
        raise HTTPException(422, f"coppie fuori dall'intervallo: {fuori}")
    ang = angoli(pb, chiave, max(p for p, _ in coppie), tutti=True)
    with _lucchetto:
        fez = _fez.get(chiave)
    if fez is None:
        fez = Fez()
        fez.fissa(pb.circuito(ang[1][0][0], pb.lam0))  # la disposizione sul chip: il primo circuito
        with _lucchetto:
            _fez[chiave] = fez
    righe = []
    for p, d in coppie:
        t = time.time()
        a, e, info = ang[p][d]
        pr, cz = fez.prob(pb.circuito(a, pb.lam(d)))
        pr = pulisci(pr)
        crit, vuote = pb.criterio(pr, r.misure, r.ripetizioni, r.seme + 1)
        ind = pb.indicatori(pr, r.misure, r.ripetizioni, r.seme)
        righe.append(dict(strati=p, d=d, peso=pb.lam(d), cz=int(cz), criterio=crit, senza_valide=vuote,
                          A1=ind["A1"], A2=ind["A2"], A3=ind["A3"], posto_ottimo=ind["posto_ottimo"],
                          ricerca=ricerca(info), secondi=round(time.time() - t, 1)))
    s = min(righe, key=lambda x: x["criterio"])          # in ordine di p e poi di d
    return dict(n=pb.n, k=pb.k, candidati=pb.m, misure=r.misure, ripetizioni=r.ripetizioni, seme=r.seme,
                scelta=dict(strati=s["strati"], d=s["d"], peso=s["peso"]), disposizione=list(fez.disposizione),
                coppie=righe, secondi=round(time.time() - t0, 1))
