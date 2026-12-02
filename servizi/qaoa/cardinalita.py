"""Modalita' con vincolo di cardinalita': selezione di esattamente k elementi.

Presuppone che la matrice QUBO contenga il vincolo come penalita' lambda0 (sum_i x_i - k)^2, come nella formulazione
della tesi (capitolo 4) o in qualunque altro problema con un numero fissato di elementi da scegliere. Su questa
ipotesi si basano:
- il peso del vincolo nel circuito: si toglie la penalita' con lambda0 e si rimette con lambda = lambda0 / 2^d,
  d = 0..8, e si tiene il candidato con l'energia media del sottoinsieme restituito piu' bassa;
- le configurazioni valide, con esattamente k qubit a 1, e la regola di selezione: fra i primi m sottoinsiemi
  validi per numero di misure (a parita' l'indice piu' basso) quello di energia minima, con
  m = max(1, min(3, floor(0,1 C(n,k))));
- l'energia di una ripetizione senza misure valide: `limite`, il valore piu' alto possibile per un sottoinsieme
  valido (alfa nella formulazione della tesi);
- gli indicatori A1, A2, A3 sui sottoinsiemi validi.
L'ottimo esatto S* si trova per enumerazione e serve solo agli indicatori: angoli, peso e selezione non lo usano.
Il codice e' quello delle campagne della tesi (campagne_20261113.py e le funzioni che importa).
"""

from __future__ import annotations

import itertools
from math import comb

import numpy as np

from nucleo import N_BETA, N_GAMMA, Vettore, energie, ising, logico, percorsi, bfgs

DIMEZZAMENTI = 8
CANDIDATI_MASSIMI, QUOTA_CANDIDATI = 3, 0.1


def candidati(n: int, k: int) -> int:
    """m: tre candidati, mai piu' del 10% dei sottoinsiemi validi, almeno uno."""
    return max(1, min(CANDIDATI_MASSIMI, int(QUOTA_CANDIDATI * comb(n, k))))


def gruppi_validi(Q: np.ndarray, c: float, n: int, k: int):
    """I sottoinsiemi di k qubit come interi crescenti (il bit q e' il qubit q), con energia e qubit."""
    qb = np.array(list(itertools.combinations(range(n), k)), dtype=np.int64)
    interi = np.left_shift(np.int64(1), qb).sum(axis=1)
    E = c + Q[qb, qb].sum(axis=1)
    for a, b in itertools.combinations(range(k), 2):
        E = E + Q[qb[:, a], qb[:, b]]
    o = np.argsort(interi)
    return interi[o], E[o], qb[o]


def scelta(cont: np.ndarray, dv: np.ndarray, m: int) -> np.ndarray:
    """Per ogni ripetizione l'indice del sottoinsieme restituito: fra i primi m per conteggio (con almeno una misura)
    quello di energia minima; -1 se la ripetizione non ha misure valide."""
    m = min(m, cont.shape[1])
    ordine = np.argsort(-cont, axis=1, kind="stable")[:, :m]
    e = np.where(np.take_along_axis(cont, ordine, 1) > 0, dv[ordine], np.inf)
    s = ordine[np.arange(len(ordine)), np.argmin(e, 1)]
    return np.where(cont.sum(1) > 0, s, -1)


def wilson(successi: int, prove: int, z: float = 1.96) -> tuple[float, float]:
    p = successi / prove
    d = 1 + z * z / prove
    c = (p + z * z / (2 * prove)) / d
    h = z * np.sqrt(p * (1 - p) / prove + z * z / (4 * prove * prove)) / d
    return float(max(0.0, c - h)), float(min(1.0, c + h))


class Problema:
    """Una matrice QUBO con il vincolo di cardinalita' scritto come penalita' di peso lambda0."""

    def __init__(self, Q: np.ndarray, costante: float, k: int, lam0: float, limite: float) -> None:
        n = len(Q)
        self.Q, self.c, self.n, self.k, self.lam0, self.limite = Q, float(costante), n, k, float(lam0), float(limite)
        # penalita' (m - k)^2 come nella matrice: diagonale 1 - 2k, sopra la diagonale 2, costante k^2
        self.QP = np.diag(np.full(n, 1.0 - 2 * k)) + 2 * np.triu(np.ones((n, n)), 1)
        self.P = (np.array([bin(i).count("1") for i in range(1 << n)]) - k) ** 2
        self.D = energie(Q, costante)
        self.F = self.D - self.lam0 * self.P
        self.interi, self.dv, self.qb = gruppi_validi(Q, costante, n, k)
        self.j = int(np.argmin(self.dv))
        self.m = candidati(n, k)

    def lam(self, d: int) -> float:
        return self.lam0 / 2 ** d

    def vettore(self, lam: float) -> Vettore:
        return Vettore(self.F + lam * self.P, lam * self.P, self.F, self.n)

    def ideale(self, a: np.ndarray, lam: float) -> np.ndarray:
        pr = self.vettore(lam).prob(a)
        return pr / pr.sum()

    def circuito(self, a: np.ndarray, lam: float):
        h, J = ising(self.Q + (lam - self.lam0) * self.QP)
        return logico(h, J, a)

    # ------------------------------------------------------------ angoli

    def angoli_primo_peso(self, strati: int) -> dict[int, tuple]:
        """Con lambda0: griglia, tre percorsi e a ogni profondita' fino a `strati` il percorso migliore."""
        f = self.vettore(self.lam0).energia
        return percorsi(f, np.linspace(0, 2 * np.pi / self.lam0, N_GAMMA, endpoint=False),
                        np.linspace(0, np.pi, N_BETA, endpoint=False), strati)

    def catena(self, p: int, iniziale: tuple) -> dict[int, tuple]:
        """Gli angoli dei nove pesi a p strati: ogni peso riparte dagli angoli del precedente."""
        out = {0: iniziale}
        for d in range(1, DIMEZZAMENTI + 1):
            out[d] = bfgs(self.vettore(self.lam(d)).energia, [out[d - 1][0]])
        return out

    # ------------------------------------------------------ criterio e indicatori

    def criterio(self, pr: np.ndarray, misure: int, ripetizioni: int, seme: int) -> tuple[float, int]:
        """Energia media del sottoinsieme restituito; una ripetizione senza misure valide vale `limite`."""
        c = np.random.default_rng(seme).multinomial(misure, pr, size=ripetizioni)[:, self.interi]
        s = scelta(c, self.dv, self.m)
        e = np.where(s < 0, self.limite, self.dv[np.maximum(s, 0)])
        return float(e.mean()), int((s < 0).sum())

    def indicatori(self, pr: np.ndarray, misure: int, ripetizioni: int, seme: int) -> dict:
        """A1, A2 e P(S*) dalle probabilita' esatte; A3 e le selezioni dalle ripetizioni."""
        it, j = self.interi, self.j
        v = float(pr[it].sum())
        pv = pr[it] / v
        cont = np.random.default_rng(seme).multinomial(misure, pr, size=ripetizioni)[:, it]
        s = scelta(cont, self.dv, self.m)
        successi = int((s == j).sum())
        con = s >= 0
        uniche, volte = np.unique(s[con], return_counts=True)
        ordine = np.argsort(-volte, kind="stable")
        pref = int(np.argmax(pv))
        G = len(it)
        return dict(
            A1=v, A2=float(pv[j]), P_ottimo=float(pr[it[j]]),
            A3=successi / ripetizioni, successi=successi, wilson_A3=list(wilson(successi, ripetizioni)),
            senza_valide=int((~con).sum()),
            scarto_energia=float((self.dv[s[con]] - self.dv[j]).mean()) if con.any() else None,
            posto_ottimo=1 + int((pv > pv[j]).sum()), preferito=self.qubit(pref),
            caso=dict(A1=G / 2 ** self.n, A2=1 / G, A3=min(self.m, G) / G),
            selezioni=[dict(qubit=self.qubit(int(uniche[i])), volte=int(volte[i])) for i in ordine],
            distribuzione=[dict(qubit=self.qubit(i), probabilita=float(pv[i])) for i in range(G)])

    def qubit(self, i: int) -> list[int]:
        return [int(q) for q in self.qb[i]]

    def scegli(self, prob_di, d_possibili, misure: int, ripetizioni: int, seme: int) -> tuple[int, dict]:
        """Il peso con il criterio piu' basso (seme + 1); a parita' il peso maggiore."""
        criteri = {}
        for d in d_possibili:
            criteri[d] = self.criterio(prob_di(d), misure, ripetizioni, seme + 1)
        d_s = min(criteri, key=lambda x: criteri[x][0])
        return d_s, criteri
