"""La matrice QUBO della selezione delle variabili e la permutazione (regolatore K2).

FUNZIONE OBIETTIVO
------------------
Su un insieme S di esattamente k variabili si massimizza

    F(S) = (1 - alfa) * media_{i in S} I_i  -  alfa * media_{i<j in S} R_ij

dove I_i e' la rilevanza della variabile i, cioe' la sua correlazione con
l'esito in valore assoluto, e R_ij la ridondanza fra i e j, cioe' la loro
correlazione in valore assoluto. Entrambe sono divise per il proprio massimo,
cosi' stanno fra 0 e 1. Con alfa = 0 conta solo la rilevanza, con alfa = 1 solo
la ridondanza. E' la formulazione di src/qubo.py, con le stesse operazioni.

FORMA QUBO
----------
Il vincolo sul numero di variabili diventa la penalita' lam*(sum_i x_i - k)^2.
L'energia di una configurazione x in {0,1}^n e'

    E(x) = sum_i Q_ii x_i + sum_{i<j} Q_ij x_i x_j + costante

    Q_ii     = -(1-alfa)/k * I_i + lam*(1 - 2k)
    Q_ij     =  alfa*2/(k(k-1)) * R_ij + 2*lam        (solo i < j)
    costante =  lam*k^2

e su un insieme di k variabili vale -F(S): il gruppo migliore e' quello con
l'energia minima. Il peso lam e' 1,5 volte il guadagno massimo che la
violazione del vincolo puo' dare. Con I e R divise per il massimo, spegnere una
variabile alza il resto dell'energia al piu' di (1-alfa)/k, accenderne una al
piu' di k-1 ridondanze, cioe' 2*alfa/k: quindi

    lam = 1,5 * max{(1-alfa)/k, 2*alfa/k}

che non dipende dai dati (0,5 con alfa = 0,5 e k = 3), e ogni minimo ha
esattamente k variabili accese (Proposizione 1 del capitolo 4). Fino al 30/10
il peso era 1,5 volte (1-alfa)/k * max I + 2*alfa/(k(k-1)) * max_i sum_j R_ij,
calcolato sui dati come in src/qubo.py: le esecuzioni registrate prima di
quella data usano quel peso.

PERMUTAZIONE
------------
Il regolatore K2 cambia l'ordine delle variabili, cioe' il qubit su cui finisce
ciascuna. L'ampiezza e' la percentuale di variabili che cambiano posizione,
arrotondata e mai inferiore a 2, perche' una variabile da sola non puo'
cambiare posto. Le posizioni da cambiare si estraggono a caso e si rimescolano
in modo che nessuna variabile resti dov'era. Il generatore parte dal seme
registrato, dal numero di variabili e dal numero di variabili spostate, e le
repliche sono le prime permutazioni diverse fra loro che produce: la stessa
richiesta da' sempre la stessa permutazione. Ampiezze che spostano lo stesso
numero di variabili, come il 10 e il 30% con 5 variabili, sono lo stesso
livello e condividono la sequenza: in una campagna il portale numera le loro
repliche di seguito, cosi' nessuna disposizione si ripete. Fino al 01/11 il
generatore partiva dall'ampiezza, e due ampiezze dello stesso livello potevano
dare la stessa permutazione.
"""

from __future__ import annotations

import math

import numpy as np

MARGINE = 1.5  # il peso del vincolo e' 1,5 volte il guadagno massimo della violazione


def ingredienti(X: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Rilevanza e ridondanza con la correlazione di Pearson, divise per il massimo."""
    n = X.shape[1]
    I = np.array([abs(np.corrcoef(X[:, j], y)[0, 1]) for j in range(n)])
    R = np.abs(np.corrcoef(X, rowvar=False))
    np.fill_diagonal(R, 0.0)
    return I / I.max(), R / R.max()


def limite(k: int, alfa: float) -> float:
    """Guadagno massimo della violazione del vincolo, con I e R divise per il massimo:
    spegnere una variabile vale al piu' (1-alfa)/k, accenderne una al piu' 2*alfa/k."""
    return max((1 - alfa) / k, 2 * alfa / k)


def costruisci(I: np.ndarray, R: np.ndarray, k: int, alfa: float):
    """Matrice triangolare superiore, costante additiva e peso del vincolo."""
    n = len(I)
    if I.max() > 1 + 1e-12 or R.max() > 1 + 1e-12:
        raise ValueError("rilevanza e ridondanza vanno divise per il massimo: il peso del vincolo lo presuppone")
    lam = MARGINE * limite(k, alfa)
    Q = np.zeros((n, n))
    iu = np.triu_indices(n, 1)
    Q[iu] = alfa * 2 / (k * (k - 1)) * R[iu] + 2 * lam
    np.fill_diagonal(Q, -(1 - alfa) / k * I + lam * (1 - 2 * k))
    return Q, lam * k ** 2, lam


def spostate(n: int, ampiezza: int) -> int:
    """Quante variabili cambiano posizione con l'ampiezza data, in percentuale."""
    if ampiezza == 0:
        return 0
    # ampiezza * n / 100 arrotondato all'intero piu' vicino, senza virgola mobile
    return min(n, max(2, (2 * ampiezza * n + 100) // 200))


def sconvolte(m: int) -> int:
    """Modi di rimescolare m oggetti senza lasciarne nessuno al suo posto."""
    a, b = 1, 0
    for i in range(2, m + 1):
        a, b = b, (i - 1) * (a + b)
    return a if m == 0 else b


def possibili(n: int, m: int) -> int:
    """Numero di permutazioni di n variabili che ne spostano esattamente m."""
    return math.comb(n, m) * sconvolte(m)


def permutazione(n: int, ampiezza: int, replica: int, seme: int) -> np.ndarray:
    """La permutazione numero `replica` (da 0) fra quelle che spostano tante
    variabili quante ne sposta l'ampiezza data.

    perm[q] e' la posizione, nell'elenco ricevuto, della variabile assegnata al
    qubit q. Con ampiezza 0 la permutazione lascia l'ordine ricevuto.
    """
    m = spostate(n, ampiezza)
    if replica >= possibili(n, m):
        raise ValueError(f"con {n} variabili esistono solo {possibili(n, m)} permutazioni "
                         f"diverse che ne spostano {m} (ampiezza {ampiezza}%): la replica {replica} non c'e'")
    rng = np.random.default_rng([seme, n, m])
    trovate: list[np.ndarray] = []
    while len(trovate) <= replica:
        perm = np.arange(n)
        if m:
            posizioni = np.sort(rng.choice(n, m, replace=False))
            while True:
                mescola = rng.permutation(m)
                if (mescola != np.arange(m)).all():
                    break
            perm[posizioni] = posizioni[mescola]
        if not any(np.array_equal(perm, t) for t in trovate):
            trovate.append(perm)
    return trovate[replica]
