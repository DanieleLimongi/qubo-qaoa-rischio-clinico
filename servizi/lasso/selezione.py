"""Selezione LASSO con il regolatore K1 espresso come numero di variabili.

Il LASSO e' una regressione logistica con penalizzazione L1. In scikit-learn
l'intensita' della penalizzazione si imposta con C = 1/lambda: C piccolo vuol
dire penalita' forte e poche variabili, C grande penalita' debole e molte
variabili. Il regolatore K1 chiede invece un numero di variabili n, e la
funzione cerca per bisezione il C che ne conserva esattamente n (capitolo 5,
regolatore K1).

La bisezione lavora sul logaritmo di C e mantiene due estremi: con c_basso il
LASSO conserva meno di n variabili, con c_alto almeno n. A ogni passo prova il
punto medio e sostituisce l'estremo dalla stessa parte. Si ferma quando c_alto
conserva esattamente n variabili, oppure quando l'intervallo e' cosi' stretto
che quel numero non si raggiunge (due variabili entrano insieme): in quel caso
tiene le n variabili con il peso maggiore.

Il risolutore liblinear visita le variabili in un ordine casuale, quindi il
seme e' fissato (SEME). Con due colonne quasi uguali il seme decide come si
dividono il peso; l'ordine delle variabili, che da' l'assegnazione ai qubit,
deve restare lo stesso a ogni esecuzione.
"""

from __future__ import annotations

import numpy as np
from sklearn.linear_model import LogisticRegression

SOGLIA = 1e-8          # sotto questo valore un coefficiente vale zero
C_BASSO, C_ALTO = 1e-6, 1.0
LARGHEZZA_MINIMA = 1e-4  # in unita' di log10(C)
PASSI_MASSIMI = 60
SEME = 0               # seme del risolutore liblinear


def stima(X: np.ndarray, y: np.ndarray, C: float) -> np.ndarray:
    """Coefficienti del LASSO (regressione logistica L1) con penalita' 1/C."""
    modello = LogisticRegression(penalty="l1", solver="liblinear", C=C, random_state=SEME)
    modello.fit(X, y)
    return modello.coef_[0]


def conta(coef: np.ndarray) -> int:
    return int((np.abs(coef) > SOGLIA).sum())


def seleziona(X: np.ndarray, y: np.ndarray, n: int) -> dict:
    """Le n colonne di X scelte dal LASSO, in ordine di peso decrescente."""
    if not 1 <= n <= X.shape[1]:
        raise ValueError(f"n deve essere fra 1 e {X.shape[1]}, il numero di colonne candidate")
    basso, alto = np.log10(C_BASSO), np.log10(C_ALTO)
    coef_alto = stima(X, y, 10 ** alto)
    passi = 1
    if conta(coef_alto) < n:
        raise ValueError(f"anche con la penalita' piu' debole il LASSO conserva solo "
                         f"{conta(coef_alto)} variabili, meno di {n}")
    while conta(coef_alto) != n and alto - basso > LARGHEZZA_MINIMA and passi < PASSI_MASSIMI:
        medio = (basso + alto) / 2
        coef = stima(X, y, 10 ** medio)
        passi += 1
        if conta(coef) >= n:
            alto, coef_alto = medio, coef
        else:
            basso = medio
    ordine = np.argsort(-np.abs(coef_alto), kind="stable")[:n]
    return dict(indici=ordine, pesi=coef_alto[ordine], C=float(10 ** alto),
                esatto=conta(coef_alto) == n, con_peso=conta(coef_alto), passi=passi)
