"""Taratura di alfa per un problema (dataset, n variabili, k), con la regola del capitolo 4.

Per ogni alfa della griglia 0,05 ... 0,95 e per ciascuna delle cinque parti dello sviluppo (per gruppo, con lo
stesso seme del servizio di valutazione):
  1. rilevanza e ridondanza sulle sole quattro parti di addestramento (matrice.ingredienti);
  2. la ricottura simulata, con mosse di scambio, cerca il sottoinsieme di k variabili con F(S) massimo; ogni
     sottoinsieme trovato in una parte si valuta anche per gli altri alfa, e si tiene il migliore;
  3. una regressione logistica con quel sottoinsieme, addestrata sulle quattro parti, da' l'AUC sulla quinta.
Il punteggio di alfa e' la media delle cinque AUC; vince il piu' alto. Punteggi a meno di 1e-12 sono a pari
merito: devono formare un tratto continuo della griglia e si prende il punto medio, verificando che in ogni parte
selezioni gli stessi sottoinsiemi degli estremi del tratto.

La ricerca non conosce l'ottimo: ripartenze e passi sono fissati prima, crescenti con il problema (passi
proporzionali a k (n - k)). Ogni corsa (parte, alfa) ha il proprio seme e le corse girano in parallelo: il
risultato non dipende dal numero di processori. E' il codice di taratura_alfa.py del 12/11, che ha dato i valori
della tesi (0,35 con 5 variabili, 0,425 con 10 e 12).
"""

from __future__ import annotations

import itertools
import multiprocessing
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

from matrice import ingredienti

ALFE = [round(0.05 * i, 2) for i in range(1, 20)]      # 0,05 ... 0,95
SEME = 2026                                             # semi delle ricotture
TOLLERANZA = 1e-12
PARTI = 5


def parti(y: np.ndarray, gruppi: np.ndarray | None, seme: int) -> list:
    """Le cinque parti del servizio di valutazione: stratificate per esito, per gruppo se i gruppi ci sono."""
    vuoto = np.zeros(len(y))
    if gruppi is None:
        return list(StratifiedKFold(PARTI, shuffle=True, random_state=seme).split(vuoto, y))
    return list(StratifiedGroupKFold(PARTI, shuffle=True, random_state=seme).split(vuoto, y, gruppi))


def valore(I: np.ndarray, R: np.ndarray, gruppi: np.ndarray, alfa: float) -> np.ndarray:
    """F(S) per ogni riga di `gruppi` (indici delle variabili)."""
    k = gruppi.shape[1]
    ril = I[gruppi].mean(axis=1)
    red = np.mean([R[gruppi[:, a], gruppi[:, b]] for a, b in itertools.combinations(range(k), 2)], axis=0)
    return (1 - alfa) * ril - alfa * red


def ricottura(I: np.ndarray, R: np.ndarray, k: int, alfa: float, seme: int, passi: int,
              ripartenze: int, t0: float = 0.2, t1: float = 1e-4) -> list[tuple[int, ...]]:
    """Ricottura simulata con mosse di scambio: il sottoinsieme ha sempre k variabili. Fa sempre `ripartenze`
    corse da `passi` passi e restituisce il migliore di ciascuna."""
    rng = np.random.default_rng(seme)
    n = len(I)
    w_ril = (1 - alfa) / k
    w_red = alfa / (k * (k - 1) / 2)
    temp = t0 * (t1 / t0) ** (np.arange(passi) / passi)
    finali = []
    for _ in range(ripartenze):
        S = rng.choice(n, k, replace=False)
        dentro = np.zeros(n, dtype=bool)
        dentro[S] = True
        s_ril = float(I[S].sum())
        s_red = float(R[np.ix_(S, S)].sum()) / 2
        v = w_ril * s_ril - w_red * s_red
        best_S, best_v = np.sort(S), v
        for t in temp:
            fuori = np.flatnonzero(~dentro)
            a = int(rng.integers(k))
            c = int(fuori[rng.integers(len(fuori))])
            o = int(S[a])
            d_ril = I[c] - I[o]
            d_red = (R[c, S].sum() - R[c, o]) - R[o, S].sum()
            vp = w_ril * (s_ril + d_ril) - w_red * (s_red + d_red)
            if vp > v or rng.random() < np.exp((vp - v) / t):
                S[a] = c
                dentro[o], dentro[c] = False, True
                s_ril += d_ril
                s_red += d_red
                v = vp
                if v > best_v:
                    best_S, best_v = np.sort(S), v
        finali.append(tuple(int(i) for i in best_S))
    return finali


def corsa(compito: tuple) -> tuple[int, int, list[tuple[int, ...]]]:
    parte, ia, I, R, k, passi, ripartenze = compito
    return parte, ia, ricottura(I, R, k, ALFE[ia], SEME * 1000 + 100 * parte + ia, passi, ripartenze)


def tara(X: np.ndarray, y: np.ndarray, gruppi: np.ndarray | None, k: int, seme_parti: int,
         ripartenze: int = 10, passi_per_scambio: int = 1000, processi: int | None = None) -> dict:
    n = X.shape[1]
    divisione = parti(y, gruppi, seme_parti)
    P = len(divisione)
    passi = passi_per_scambio * k * (n - k)
    ingr = [ingredienti(X[tr], y[tr]) for tr, _ in divisione]
    compiti = [(p, ia, ingr[p][0], ingr[p][1], k, passi, ripartenze) for p in range(P) for ia in range(len(ALFE))]
    trovati = {}
    with ProcessPoolExecutor(processi or os.cpu_count(), mp_context=multiprocessing.get_context("spawn")) as ex:
        for p, ia, finali in ex.map(corsa, compiti):
            trovati[(p, ia)] = finali

    candidati = {}
    scelta, accordo = {}, {}
    for p in range(P):
        I, R = ingr[p]
        candidati[p] = np.array(sorted({g for ia in range(len(ALFE)) for g in trovati[(p, ia)]}))
        for ia, alfa in enumerate(ALFE):
            Fc = valore(I, R, candidati[p], alfa)
            scelta[(p, ia)] = tuple(int(i) for i in candidati[p][int(np.argmax(Fc))])
            Fp = valore(I, R, np.array(trovati[(p, ia)]), alfa)
            accordo[(p, ia)] = float(np.mean(Fp >= Fp.max() - TOLLERANZA))

    misurate: dict[tuple, float] = {}

    def auc_parte(p: int, g: tuple[int, ...]) -> float:
        if (p, g) not in misurate:
            tr, te = divisione[p]
            m = LogisticRegression(max_iter=3000).fit(X[tr][:, list(g)], y[tr])
            misurate[(p, g)] = float(roc_auc_score(y[te], m.predict_proba(X[te][:, list(g)])[:, 1]))
        return misurate[(p, g)]

    curva = []
    for ia, alfa in enumerate(ALFE):
        aucs = [auc_parte(p, scelta[(p, ia)]) for p in range(P)]
        curva.append(dict(alfa=alfa, auc_media=float(np.mean(aucs)), auc_sd=float(np.std(aucs)),
                          sottoinsiemi_diversi_fra_parti=len({scelta[(p, ia)] for p in range(P)})))
    migliore = max(r["auc_media"] for r in curva)
    pari = [i for i in range(len(ALFE)) if curva[i]["auc_media"] >= migliore - TOLLERANZA]
    contiguo = pari == list(range(pari[0], pari[-1] + 1))
    alfa_scelto = round((ALFE[pari[0]] + ALFE[pari[-1]]) / 2, 4) if contiguo else None
    centro = None
    if alfa_scelto is not None:                 # il punto medio sceglie gli stessi sottoinsiemi degli estremi?
        centro = True
        for p in range(P):
            I, R = ingr[p]
            g = tuple(int(i) for i in candidati[p][int(np.argmax(valore(I, R, candidati[p], alfa_scelto)))])
            centro &= g == scelta[(p, pari[0])] == scelta[(p, pari[-1])]
    return dict(alfa=alfa_scelto if centro else None, alfa_a_pari_merito=[ALFE[i] for i in pari],
                tratto_contiguo=contiguo, centro_come_estremi=centro, massimo=migliore, curva=curva,
                accordo_ripartenze_minimo=min(accordo.values()), parti=P, seme_parti=seme_parti,
                ripartenze=ripartenze, passi_per_ripartenza=passi)
