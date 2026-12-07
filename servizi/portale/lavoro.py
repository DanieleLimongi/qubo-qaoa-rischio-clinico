"""Lavori del portale, condotti in sottofondo: un'esecuzione, una campagna o una taratura.

Esecuzione e campagna cominciano dal LASSO della prima configurazione. Una campagna poi si ferma e aspetta
l'autorizzazione: chi conduce l'esperimento guarda le variabili scelte dal LASSO e decide se proseguire con la
parte costosa. Autorizzata, esegue il piano in ordine e registra ogni esecuzione appena finisce; le configurazioni
gia' registrate si saltano, cosi' una campagna interrotta riparte da dove era arrivata. Le permutazioni e le
intensita' riusano angoli e peso del loro riferimento, che il piano mette prima; se il riferimento e' gia' nel
registro, si usa quello.

Se un problema del piano (dataset con la sua impronta, n, k) non ha ancora alfa e strati, il lavoro esegue prima la
taratura: il LASSO, la taratura di alfa e la scelta degli strati, e registra i valori, che restano fissi per quel
problema. Un lavoro di sola taratura fa solo questo.
La pagina segue il lavoro chiedendone lo stato.
"""

from __future__ import annotations

import threading
import time
import uuid
from dataclasses import asdict, replace
from datetime import datetime
from pathlib import Path

from pipeline import (ROMA, STRATI_MASSIMI, Configurazione, Problema, esegui, lasso, lasso_pronto, registra,
                      registrata, riferimento_di, sintesi, tara)

ATTIVE = ("lasso", "attesa", "esecuzione", "taratura")


class Lavoro:
    def __init__(self, tipo: str, piano: list, regolatore: str | None, url: dict, registro: Path,
                 tarature: Path) -> None:
        self.id = uuid.uuid4().hex[:8]
        self.tipo, self.piano, self.regolatore = tipo, piano, regolatore     # tipo: esecuzione, campagna, taratura
        self.campagna = f"{regolatore}-{datetime.now(ROMA):%Y%m%d-%H%M%S}" if tipo == "campagna" else None
        self.url, self.registro, self.tarature = url, registro, tarature
        self.fase = "taratura" if tipo == "taratura" else "lasso"   # ... attesa, esecuzione, finito, annullato, errore
        self.servizio: str | None = "lasso"
        self.corrente = 0
        self.lasso: dict | None = None
        self.lasso_riusato = False
        self.fatte: list[dict] = []
        self.saltate = 0
        self.taratura: dict | None = None
        self.tarando: dict | None = None     # il problema in taratura
        self.errore: str | None = None
        self.inizio = self.inizio_passo = time.time()
        self._via = threading.Event()
        self._fermo = False

    @property
    def attivo(self) -> bool:
        return self.fase in ATTIVE

    def avvia(self) -> None:
        threading.Thread(target=self._conduci, daemon=True).start()

    def autorizza(self) -> None:
        if self.fase == "attesa":
            self.fase = "esecuzione"
            self._via.set()

    def annulla(self) -> None:
        """Ferma il lavoro. Un'esecuzione gia' partita finisce e resta registrata."""
        self._fermo = True
        if self.fase == "attesa":
            self.fase = "annullato"
        self._via.set()

    def _passo(self, servizio: str) -> None:
        self.servizio, self.inizio_passo = servizio, time.time()

    def _conduci(self) -> None:
        try:
            if self.tipo == "taratura":
                self.taratura = tara(self.piano[0], self.url["lasso"], self.url["qubo"], self.url["qaoa"],
                                     passo=self._passo)
                registra(self.taratura, self.tarature)
                self.fase, self.servizio = "finito", None
                return
            self.lasso, self.lasso_riusato = lasso(self.url["lasso"], self.piano[0])
            if self.tipo == "campagna" and not self._fermo:
                self.fase, self.servizio = "attesa", None
                self._via.wait()
            self._tara_mancanti()
            fatte: dict[Configurazione, dict] = {}
            for i, c in enumerate(self.piano):
                if self._fermo:
                    break
                self.fase, self.corrente = "esecuzione", i
                gia = registrata(c, self.registro) if self.tipo == "campagna" else None
                if gia is not None:                  # campagna ripresa: l'esecuzione c'e' gia'
                    fatte[c] = gia
                    self.fatte.append(gia)
                    self.saltate += 1
                    continue
                r = riferimento_di(c)
                rif = None if r is None else (fatte.get(r) or registrata(r, self.registro))
                if r is not None and rif is None:
                    raise ValueError("manca il riferimento senza permutazione con gli errori della calibrazione: "
                                     "va eseguito prima")
                e = esegui(c, self.url["lasso"], self.url["qubo"], self.url["qaoa"], self.url["valutazione"],
                           self.campagna, passo=self._passo, riferimento=rif)
                if i == 0:
                    e["lasso_riusato"] = self.lasso_riusato
                registra(e, self.registro)
                fatte[c] = e
                self.fatte.append(e)
            self.fase = "finito" if len(self.fatte) == len(self.piano) else "annullato"
            self.servizio = None
        except Exception as errore:  # il lavoro non deve restare attivo per sempre
            self.fase, self.errore = "errore", str(errore)

    def _tara_mancanti(self) -> None:
        """La taratura dei problemi del piano che non l'hanno ancora; poi alfa e strati entrano nelle configurazioni."""
        valori = {}
        for c in self.piano:
            chiave = (c.n, c.k)
            if c.alfa is not None or chiave in valori or self._fermo:
                continue
            self.fase, self.tarando = "taratura", dict(n=c.n, k=c.k)
            t = tara(Problema(c.dataset, c.impronta, c.colonna_esito, c.colonna_gruppo, c.n, c.k), self.url["lasso"],
                     self.url["qubo"], self.url["qaoa"], passo=self._passo)
            registra(t, self.tarature)
            valori[chiave] = (t["alfa"], t["strati"])
        self.tarando = None
        self.piano = [replace(c, alfa=valori[(c.n, c.k)][0], strati=valori[(c.n, c.k)][1])
                      if c.alfa is None and (c.n, c.k) in valori else c for c in self.piano]

    def stato(self) -> dict:
        ora = time.time()
        return dict(
            id=self.id, tipo=self.tipo, fase=self.fase, servizio=self.servizio, fermato=self._fermo,
            regolatore=self.regolatore, campagna=self.campagna,
            piano=[asdict(c) for c in self.piano], corrente=self.corrente, strati_massimi=STRATI_MASSIMI,
            lasso=self.lasso, lasso_riusato=self.lasso_riusato,
            lasso_da_fare=sorted({c.n for c in self.piano if not lasso_pronto(self.url["lasso"], c)}),
            fatte=[sintesi(e) for e in self.fatte], saltate=self.saltate,
            ultima=self.fatte[-1] if self.fatte else None, taratura=self.taratura, tarando=self.tarando,
            errore=self.errore, secondi=round(ora - self.inizio), secondi_passo=round(ora - self.inizio_passo))
