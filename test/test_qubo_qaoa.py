"""Prove automatiche senza dati: un problema 4x4 scritto qui, con risultati che si controllano a mano.

Dalla radice del pacchetto, con l'ambiente della Sezione 3.1 del README:

    .venv/bin/python -m unittest discover -s test -v

Servono solo numpy e scipy; GitHub le esegue a ogni modifica del repository.
"""

from __future__ import annotations

import itertools
import sys
import unittest
from math import comb
from pathlib import Path

import numpy as np

RADICE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RADICE / "servizi/qaoa"), str(RADICE / "servizi/qubo")]
import matrice  # noqa: E402
from cardinalita import Problema, candidati, scelta, wilson  # noqa: E402
from nucleo import energie, ising  # noqa: E402

# Rilevanza I e ridondanza R di quattro variabili, gia' divise per il massimo. Le variabili 0 e 1 sono le piu'
# rilevanti ma ridondanti fra loro (R = 1): il problema deve preferire la coppia {0, 2}.
I = np.array([1.0, 0.9, 0.5, 0.2])
R = np.array([[0.0, 1.0, 0.1, 0.2],
              [1.0, 0.0, 0.2, 0.1],
              [0.1, 0.2, 0.0, 0.3],
              [0.2, 0.1, 0.3, 0.0]])
K, ALFA = 2, 0.5

# Obiettivo di ogni coppia, calcolato a mano: -(1 - alfa)/k * (I_i + I_j) + alfa * 2/(k(k - 1)) * R_ij
#   = -0,25 * (I_i + I_j) + 0,5 * R_ij
A_MANO = {(0, 1): 0.025, (0, 2): -0.325, (0, 3): -0.2, (1, 2): -0.25, (1, 3): -0.225, (2, 3): -0.025}


def intero(gruppo) -> int:
    """Configurazione come intero: il bit q e' il qubit q."""
    return sum(1 << q for q in gruppo)


def obiettivo(gruppo) -> float:
    gruppo = list(gruppo)
    return (-(1 - ALFA) / K * I[gruppo].sum()
            + ALFA * 2 / (K * (K - 1)) * sum(R[i, j] for i, j in itertools.combinations(gruppo, 2)))


class ProveQubo(unittest.TestCase):

    def setUp(self) -> None:
        self.Q, self.costante, self.peso = matrice.costruisci(I, R, K, ALFA)
        self.E = energie(self.Q, self.costante)

    def test_ottimo_esatto_calcolato_a_mano(self) -> None:
        for gruppo, valore in A_MANO.items():
            self.assertAlmostEqual(obiettivo(gruppo), valore, places=12)
            self.assertAlmostEqual(self.E[intero(gruppo)], valore, places=12)
        self.assertEqual(int(np.argmin(self.E)), intero((0, 2)))      # scarta la coppia ridondante {0, 1}

    def test_peso_e_cardinalita(self) -> None:
        # peso = 1,5 * max((1 - alfa)/k, 2 alfa/k) = 1,5 * max(0,25, 0,5) = 0,75
        self.assertAlmostEqual(self.peso, 0.75, places=12)
        for x in range(1 << 4):
            gruppo = [q for q in range(4) if x >> q & 1]
            self.assertAlmostEqual(self.E[x], obiettivo(gruppo) + self.peso * (len(gruppo) - K) ** 2, places=12)
        self.assertEqual(bin(int(np.argmin(self.E))).count("1"), K)  # il minimo globale rispetta il vincolo

    def test_energia_qubo_uguale_a_ising(self) -> None:
        # una variabile, a mano: E(x) = 2x; con x = (1 - z)/2 il campo e' h = -1 e la differenza e' costante (1)
        h, J = ising(np.array([[2.0]]))
        self.assertAlmostEqual(h[0], -1.0, places=12)
        # quattro variabili: E_QUBO(x) - E_Ising(z) e' la stessa costante per tutte le 16 configurazioni
        h, J = ising(self.Q)
        differenze = []
        for x in range(1 << 4):
            z = np.array([1 - 2 * (x >> q & 1) for q in range(4)])
            differenze.append(self.E[x] - (h @ z + z @ np.triu(J, 1) @ z))
        self.assertLess(max(differenze) - min(differenze), 1e-12)


class ProveQaoa(unittest.TestCase):

    def test_invarianza_per_permutazione_senza_errori(self) -> None:
        angoli = np.array([0.3, 0.7, 0.2, 0.5])                       # due strati: gamma1, gamma2, beta1, beta2
        perm = [2, 0, 3, 1]                                           # sul qubit a va la variabile perm[a]
        probabilita = []
        for ordine in (list(range(4)), perm):
            Q, c, peso = matrice.costruisci(I[ordine], R[np.ix_(ordine, ordine)], K, ALFA)
            pb = Problema(Q, c, K, peso, matrice.limite(K, ALFA))
            probabilita.append(pb.ideale(angoli, peso))
        for x in range(1 << 4):
            x_perm = sum((x >> perm[a] & 1) << a for a in range(4))
            self.assertAlmostEqual(probabilita[1][x_perm], probabilita[0][x], places=12)


class ProveIndicatori(unittest.TestCase):

    def test_scelta_fra_i_gruppi_piu_frequenti(self) -> None:
        conteggi = np.array([[50, 30, 20],       # i due piu' frequenti sono 0 e 1: vince 1 (energia piu' bassa)
                             [10, 60, 30],       # i due piu' frequenti sono 1 e 2: vince 2
                             [0, 0, 0]])         # nessuna misura valida: -1
        energia = np.array([-0.1, -0.3, -0.5])
        self.assertEqual(scelta(conteggi, energia, 2).tolist(), [1, 2, -1])
        self.assertEqual(scelta(conteggi, energia, 1).tolist(), [0, 1, -1])   # m = 1: il solo piu' frequente

    def test_gruppi_confrontati_e_wilson(self) -> None:
        # m = 3, ma mai piu' del 10% dei gruppi e almeno 1: C(5,3) = 10 -> 1; C(10,3) = 120 -> 3
        self.assertEqual([candidati(5, 3), candidati(10, 3), candidati(12, 3)], [1, 3, 3])
        # 2.000 successi su 2.000: estremo basso n/(n + z^2) = 2000/2003,84 = 0,99808 (99,8% nella tesi)
        basso, alto = wilson(2000, 2000)
        self.assertAlmostEqual(basso, 2000 / (2000 + 1.96 ** 2), places=12)
        self.assertEqual(alto, 1.0)

    def test_a1_a2_con_probabilita_uniformi(self) -> None:
        Q, c, peso = matrice.costruisci(I, R, K, ALFA)
        pb = Problema(Q, c, K, peso, matrice.limite(K, ALFA))
        x = pb.indicatori(np.full(16, 1 / 16), misure=1000, ripetizioni=50, seme=1)
        self.assertAlmostEqual(x["A1"], comb(4, 2) / 16, places=12)      # 6 configurazioni valide su 16
        self.assertAlmostEqual(x["A2"], 1 / 6, places=12)                # l'ottimo e' una delle 6
        self.assertAlmostEqual(x["P_ottimo"], 1 / 16, places=12)
        self.assertEqual(x["A3"], x["successi"] / 50)


if __name__ == "__main__":
    unittest.main()
