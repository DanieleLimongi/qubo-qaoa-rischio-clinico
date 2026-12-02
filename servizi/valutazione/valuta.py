"""Valutazione della qualita' dei risultati, con il protocollo del capitolo 4.

PROTOCOLLO
----------
Le misure usano una validazione incrociata a cinque parti sull'insieme di
sviluppo. Le parti sono formate per gruppo, nel caso di studio per paziente,
cosi' che i casi di uno stesso gruppo stiano tutti nella stessa parte, e
mantengono la proporzione di eventi. A turno una regressione logistica viene
addestrata sulle variabili da valutare in quattro parti e valutata sulla quinta
con l'area sotto la curva ROC (AUC). Il risultato e' la media delle cinque aree,
con la deviazione standard. Le parti dipendono solo dal dataset e dal seme, e
sono le stesse per tutte le esecuzioni: i confronti sono appaiati.

Le variabili non vengono selezionate di nuovo dentro ciascuna parte: si ripete
soltanto l'addestramento della regressione logistica.

COSA SI CALCOLA UNA VOLTA SOLA
------------------------------
Cio' che dipende solo dalle n variabili consegnate dal LASSO e da k non cambia
con i regolatori K2 e K3 ne' con le ripetizioni, e resta in memoria:

    L1  AUC delle n variabili
    L2  perdita rispetto all'AUC con tutte le colonne candidate
    le prime k variabili del LASSO, T^L_k, con cui Q1 confronta l'ottimo del QUBO
    l'AUC di tutti i C(n,k) gruppi di k variabili, o di 1.000 estratti a caso
    quando sono di piu', da cui il percentile di ogni selezione

Con k = 3 i gruppi sono al piu' 220 e si valutano tutti: le AUC dell'ottimo del
QUBO (Q1), del gruppo preferito dal circuito e dei sottoinsiemi restituiti nelle
B ripetizioni del QAOA si leggono da questa tabella. R1 e' la media delle AUC
dei sottoinsiemi restituiti, pesate con il numero di ripetizioni che li hanno
restituiti; le ripetizioni senza selezione non entrano nella media.

TEST FINALE
-----------
L'insieme di test si usa una volta sola, al termine delle campagne: ogni gruppo
di variabili da valutare addestra la regressione logistica sull'intero insieme
di sviluppo e si misura sul test con AUC, PR-AUC e, alla soglia 0,5, precisione,
richiamo e F1.
"""

from __future__ import annotations

import itertools
from math import comb

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, f1_score, precision_score, recall_score,
                             roc_auc_score)
from sklearn.model_selection import StratifiedGroupKFold, StratifiedKFold

PARTI = 5
CAMPIONE = 1000      # gruppi valutati quando quelli possibili sono di piu'
SOGLIA = 0.5         # soglia di probabilita' delle metriche del test finale


def parti(y: np.ndarray, gruppi: np.ndarray | None, seme: int) -> list[tuple[np.ndarray, np.ndarray]]:
    """Le cinque parti, stratificate per esito e formate per gruppo se i gruppi ci sono."""
    vuoto = np.zeros(len(y))
    if gruppi is None:
        divisione = StratifiedKFold(PARTI, shuffle=True, random_state=seme).split(vuoto, y)
    else:
        divisione = StratifiedGroupKFold(PARTI, shuffle=True, random_state=seme).split(vuoto, y, gruppi)
    return list(divisione)


def modello() -> LogisticRegression:
    return LogisticRegression(max_iter=3000)


def auc(X: np.ndarray, y: np.ndarray, divisione: list) -> tuple[float, float]:
    """AUC media e deviazione standard della regressione logistica sulle parti."""
    valori = []
    for tr, te in divisione:
        m = modello().fit(X[tr], y[tr])
        valori.append(roc_auc_score(y[te], m.predict_proba(X[te])[:, 1]))
    return float(np.mean(valori)), float(np.std(valori))


def gruppi_da_valutare(n: int, k: int, seme: int) -> list[tuple[int, ...]]:
    """Tutti i gruppi di k fra n, o CAMPIONE gruppi distinti estratti a caso."""
    if comb(n, k) <= CAMPIONE:
        return list(itertools.combinations(range(n), k))
    rng = np.random.default_rng(seme)
    scelti: set[tuple[int, ...]] = set()
    while len(scelti) < CAMPIONE:
        scelti.add(tuple(sorted(int(i) for i in rng.choice(n, k, replace=False))))
    return sorted(scelti)


class Riferimenti:
    """Le misure che dipendono solo dalle n variabili e da k, e la tabella dei gruppi."""

    def __init__(self, X: np.ndarray, y: np.ndarray, divisione: list, variabili: list[str], k: int,
                 seme: int) -> None:
        self.X, self.y, self.divisione = X, y, divisione
        self.variabili, self.k = list(variabili), k
        n = len(variabili)
        self.auc_n = auc(X, y, divisione)
        self.prime_lasso = self.variabili[:k]                 # il LASSO le consegna per peso decrescente
        self.possibili = comb(n, k)
        self.tabella: dict[frozenset, tuple[float, float]] = {}
        for g in gruppi_da_valutare(n, k, seme):
            self.tabella[frozenset(self.variabili[i] for i in g)] = auc(X[:, list(g)], y, divisione)
        self.distribuzione = np.array([v[0] for v in self.tabella.values()])
        self._altri: dict[frozenset, tuple[float, float]] = {}

    def auc_gruppo(self, nomi: list[str]) -> tuple[float, float]:
        """L'AUC di un gruppo di k variabili: dalla tabella, o calcolata se il gruppo non c'e'."""
        chiave = frozenset(nomi)
        if chiave in self.tabella:
            return self.tabella[chiave]
        if chiave not in self._altri:
            colonne = [self.variabili.index(v) for v in nomi]
            self._altri[chiave] = auc(self.X[:, colonne], self.y, self.divisione)
        return self._altri[chiave]

    def percentile(self, valore: float) -> float:
        """La quota dei gruppi valutati con un'AUC piu' bassa."""
        return float((self.distribuzione < valore).mean())


def media_sd(v: tuple[float, float]) -> dict:
    return dict(media=v[0], sd=v[1])


def valuta(rif: Riferimenti, auc_tutte: tuple[float, float], ottimo: list[str],
           selezione: list[str] | None, preferito: list[str] | None,
           selezioni: list[tuple[list[str], int]] | None = None) -> dict:
    """Gli indicatori L1, L2, Q1 e R1 di un'esecuzione, e l'AUC di una singola selezione o del preferito."""
    a_ottimo, a_prime = rif.auc_gruppo(ottimo), rif.auc_gruppo(rif.prime_lasso)
    risultato = dict(
        n=len(rif.variabili), k=rif.k,
        lasso=dict(auc_n=media_sd(rif.auc_n), auc_tutte=media_sd(auc_tutte),
                   perdita=auc_tutte[0] - rif.auc_n[0]),
        qubo=dict(auc_ottimo=media_sd(a_ottimo), prime_lasso=rif.prime_lasso,
                  auc_prime_lasso=media_sd(a_prime), da_prime_lasso=a_ottimo[0] - a_prime[0]),
        sottoinsiemi=dict(possibili=rif.possibili, valutati=len(rif.distribuzione),
                          minimo=float(rif.distribuzione.min()), mediana=float(np.median(rif.distribuzione)),
                          massimo=float(rif.distribuzione.max())),
        selezione=None, preferito=None, restituiti=None)
    if selezioni:
        volte = np.array([v for _, v in selezioni], dtype=float)
        aucs = np.array([rif.auc_gruppo(g)[0] for g, _ in selezioni])
        media = float(volte @ aucs / volte.sum())
        risultato["restituiti"] = dict(
            R1=media, ripetizioni=int(volte.sum()), sottoinsiemi=len(selezioni), da_ottimo=media - a_ottimo[0],
            da_prime_lasso=media - a_prime[0],
            auc=[dict(variabili=list(g), volte=int(v), auc=float(a)) for (g, v), a in zip(selezioni, aucs)])
    if selezione is not None:
        a = rif.auc_gruppo(selezione)
        risultato["selezione"] = dict(auc=media_sd(a), percentile=rif.percentile(a[0]),
                                      da_n=a[0] - rif.auc_n[0], da_ottimo=a[0] - a_ottimo[0],
                                      da_prime_lasso=a[0] - a_prime[0])
    if preferito is not None:
        a = rif.auc_gruppo(preferito)
        risultato["preferito"] = dict(auc=media_sd(a), percentile=rif.percentile(a[0]))
    return risultato


def test_finale(X_sviluppo: np.ndarray, y_sviluppo: np.ndarray, X_test: np.ndarray,
                y_test: np.ndarray) -> dict:
    """R4: addestrata su tutto lo sviluppo, misurata sul test."""
    m = modello().fit(X_sviluppo, y_sviluppo)
    p = m.predict_proba(X_test)[:, 1]
    previsto = (p >= SOGLIA).astype(int)
    return dict(auc=float(roc_auc_score(y_test, p)), pr_auc=float(average_precision_score(y_test, p)),
                precisione=float(precision_score(y_test, previsto, zero_division=0)),
                richiamo=float(recall_score(y_test, previsto, zero_division=0)),
                f1=float(f1_score(y_test, previsto, zero_division=0)))
