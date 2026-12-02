"""Il QUBO per la selezione delle variabili: rilevanza, ridondanza, cardinalita'.

Ingredienti prodotti da qubo_matrici.py: il vettore di rilevanza I e la matrice di
ridondanza R sulle 40 variabili del pool, in due versioni (correlazione lineare e
mutua informazione). Entrambi vengono divisi per il proprio massimo, cosi' stanno
fra 0 e 1 e i pesi hanno lo stesso significato nelle due versioni.

FUNZIONE OBIETTIVO
------------------
Su un insieme S di esattamente k variabili si massimizza

    F(S) = (1 - b) * media_{i in S} I_i  -  b * media_{i<j in S} R_ij

cioe' la rilevanza media delle variabili scelte meno la loro ridondanza media. Le
due medie dividono per il numero di termini (k e k(k-1)/2), che a cardinalita'
fissata sono costanti: i due addendi restano quindi confrontabili fra loro e il
compromesso si regola con un solo parametro b fra 0 e 1. Con b = 0 si ottengono le
k variabili piu' rilevanti una per una, con b = 1 le k meno sovrapposte fra loro.

FORMA QUBO
----------
Il QAOA campiona tutte le configurazioni e non sa stare dentro un vincolo, quindi
la cardinalita' diventa una penalita' quadratica g*(sum x_i - k)^2. Sviluppandola e
usando x_i^2 = x_i si ottiene, con x in {0,1}^n,

    minimizza  sum_i Q_ii x_i + sum_{i<j} Q_ij x_i x_j + cost

    Q_ii = -(1-b)/k * I_i + g*(1 - 2k)
    Q_ij =  b*2/(k(k-1)) * R_ij + 2g
    cost =  g*k^2

SCELTA DI g
-----------
Se g supera la variazione massima della funzione obiettivo dovuta al cambiamento di
una sola variabile, ogni minimo globale del QUBO rispetta la cardinalita'. Da una
configurazione con k+d variabili (d>0) spegnerne una cambia la penalita' di
g(1-2d) <= -g e l'obiettivo di al piu' +L, quindi con g > L l'energia scende sempre
e quella configurazione non puo' essere un minimo; il caso d<0 e' simmetrico. Si
usa g = MARGINE * L: piu' grande del necessario renderebbe il vincolo dominante e
schiaccerebbe la struttura del problema sotto il rumore dell'hardware.

    python src/qubo.py                 # istanze canoniche + verifica esatta a k=5
    python src/qubo.py --k 5 10 15 20 --beta 0.5
"""

from __future__ import annotations

import argparse
import itertools
import json
from pathlib import Path

import numpy as np
import pandas as pd

IN = Path("reports/qubo")
OUT = IN / "istanze"
MARGINE = 1.5
VERSIONI = {"pearson": ("pearson_target", "ridondanza_pearson.csv"),
            "mi": ("nmi_target", "ridondanza_mi_norm.csv")}


def carica(versione: str) -> tuple[np.ndarray, np.ndarray, list[str], list[str]]:
    """Rilevanza e ridondanza normalizzate al proprio massimo."""
    col_ril, file_red = VERSIONI[versione]
    ril = pd.read_csv(IN / "rilevanza.csv")
    red = pd.read_csv(IN / file_red, index_col=0)
    assert list(red.index) == list(ril.colonna), "ordine delle colonne diverso"
    I = ril[col_ril].to_numpy(float)
    R = red.to_numpy(float).copy()
    np.fill_diagonal(R, 0.0)
    R = (R + R.T) / 2
    return I / I.max(), R / R.max(), list(ril.colonna), list(ril.etichetta)


def limite_g(I: np.ndarray, R: np.ndarray, k: int, b: float) -> float:
    """Variazione massima dell'obiettivo per una sola variabile accesa o spenta."""
    lin = (1 - b) / k * I.max()
    quad = b * 2 / (k * (k - 1)) * R.sum(axis=1).max()
    return float(lin + quad)


def costruisci(I, R, k: int, b: float, g: float | None = None):
    """Matrice triangolare superiore, costante additiva e peso della penalita'."""
    n = len(I)
    if g is None:
        g = MARGINE * limite_g(I, R, k, b)
    Q = np.zeros((n, n))
    iu = np.triu_indices(n, 1)
    Q[iu] = b * 2 / (k * (k - 1)) * R[iu] + 2 * g
    np.fill_diagonal(Q, -(1 - b) / k * I + g * (1 - 2 * k))
    return Q, g * k ** 2, g


def energia(Q, cost, S) -> float:
    S = np.asarray(S)
    return float(Q[S, S].sum() + Q[np.ix_(S, S)][np.triu_indices(len(S), 1)].sum() + cost)


def obiettivo(I, R, S) -> tuple[float, float]:
    """Rilevanza media e ridondanza media dell'insieme S."""
    S = np.asarray(S)
    red = R[np.ix_(S, S)][np.triu_indices(len(S), 1)]
    return float(I[S].mean()), float(red.mean()) if len(red) else 0.0


def combinazioni(n: int, m: int, blocco: int = 500_000):
    it = itertools.combinations(range(n), m)
    while (buf := list(itertools.islice(it, blocco))):
        yield np.array(buf, dtype=np.int16)


def minimo_esatto(Q, cost, n: int, m: int) -> tuple[float, np.ndarray, int]:
    """Enumerazione di tutte le C(n,m) configurazioni con m variabili accese."""
    diag = np.diag(Q).copy()
    best, arg, tot = np.inf, None, 0
    for C in combinazioni(n, m):
        e = diag[C].sum(axis=1)
        for a in range(m):
            for c in range(a + 1, m):
                e += Q[C[:, a], C[:, c]]
        j = int(e.argmin())
        tot += len(C)
        if e[j] < best:
            best, arg = float(e[j]), C[j].astype(int)
    return best + cost, arg, tot


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--k", type=int, nargs="+", default=[5, 10, 15, 20])
    ap.add_argument("--beta", type=float, nargs="+", default=[0.0, 0.25, 0.5, 0.75, 1.0])
    ap.add_argument("--beta-canonico", type=float, default=0.5)
    ap.add_argument("--salta-verifica", action="store_true")
    args = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    righe, scelte = [], []
    for versione in VERSIONI:
        I, R, nomi, etich = carica(versione)
        n = len(I)
        print(f"\n=== versione {versione}: {n} variabili, "
              f"I in [{I.min():.3f}, 1], R fuori diagonale mediana "
              f"{np.median(R[np.triu_indices(n, 1)]):.3f}")

        for k in args.k:
            for b in args.beta:
                Q, cost, g = costruisci(I, R, k, b)
                iu = np.triu_indices(n, 1)
                ampiezza_obi = max(abs((1 - b) / k * I).max(),
                                   (b * 2 / (k * (k - 1)) * R[iu]).max())
                riga = dict(versione=versione, k=k, beta=b, gamma=g, costante=cost,
                            termini_lineari=n, termini_quadratici=len(iu[0]),
                            ampiezza_obiettivo=ampiezza_obi,
                            quota_vincolo=2 * g / (2 * g + ampiezza_obi))
                if b == args.beta_canonico:
                    nome = f"Q_{versione}_k{k}.csv"
                    pd.DataFrame({"i": np.r_[np.arange(n), iu[0]],
                                  "j": np.r_[np.arange(n), iu[1]],
                                  "valore": np.r_[np.diag(Q), Q[iu]]}).to_csv(
                        OUT / nome, index=False, float_format="%.8g")
                    riga["file"] = nome
                righe.append(riga)

                if k == 5 and not args.salta_verifica:
                    e, S, tot = minimo_esatto(Q, cost, n, 5)
                    ril_m, red_m = obiettivo(I, R, S)
                    scelte.append(dict(versione=versione, k=k, beta=b, energia=e,
                                       rilevanza_media=ril_m, ridondanza_media=red_m,
                                       combinazioni=tot,
                                       variabili=" | ".join(etich[j] for j in sorted(S))))

        # Il vincolo e' abbastanza forte? Verifica a k=5, beta canonico.
        if not args.salta_verifica:
            k, b = 5, args.beta_canonico
            Q, cost, g = costruisci(I, R, k, b)
            ek, _, _ = minimo_esatto(Q, cost, n, k)
            e4, _, _ = minimo_esatto(Q, cost, n, k - 1)
            e6, _, _ = minimo_esatto(Q, cost, n, k + 1)
            ok = ek < e4 and ek < e6
            print(f"  verifica penalita' a k=5 (g={g:.4f}, limite {limite_g(I, R, k, b):.4f}): "
                  f"energia minima con 4 variabili {e4:.4f}, con 5 {ek:.4f}, con 6 {e6:.4f} "
                  f"-> {'il minimo rispetta la cardinalita' if ok else 'PENALITA INSUFFICIENTE'}")

    car = pd.DataFrame(righe)
    car.to_csv(IN / "istanze_caratteristiche.csv", index=False, float_format="%.6g")
    if scelte:
        pd.DataFrame(scelte).to_csv(IN / "ottimo_esatto_k5.csv", index=False,
                                    float_format="%.6g")
    (IN / "qubo_parametri.json").write_text(json.dumps(
        dict(n_variabili=40, k=args.k, beta=args.beta, beta_canonico=args.beta_canonico,
             margine_gamma=MARGINE, versioni=list(VERSIONI)), indent=2))
    print(f"\nscritte {len(car)} istanze in {IN}/ e le matrici canoniche in {OUT}/")


if __name__ == "__main__":
    main()
