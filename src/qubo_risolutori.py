"""Chi risolve meglio il QUBO: confronto fra risolutori classici e scelta di beta.

Tutto in validazione incrociata sullo sviluppo, 5 ripartizioni per paziente. In ogni
ripartizione rilevanza e ridondanza si ricalcolano sul solo addestramento, il QUBO si
risolve su quelle, e l'insieme scelto si valuta con una regressione logistica sulla
parte lasciata fuori. Il test non viene mai letto. Le 40 colonne del pool restano
fisse: sono state scelte sull'intero sviluppo, ed e' il limite dichiarato nella tesi.

RISOLUTORI
----------
  esatto      enumerazione di tutte le C(40,k) combinazioni. Solo k=5 (658.008):
              e' l'ottimo vero, il metro con cui si giudicano gli altri.
  ricottura   ricottura simulata con mosse di scambio, che conservano la cardinalita'.
              Il concorrente classico serio.
  rilevanza   le k variabili piu' rilevanza una per una, cioe' la soluzione con b=0.
              La scelta ingenua, quella che ignora la ridondanza.
  lasso       regressione logistica L1 sulle 40 colonne, penalita' stretta fino a
              tenerne k. Non usa il QUBO: sceglie guardando tutte le variabili
              insieme invece che a coppie.

    python src/qubo_risolutori.py
    python src/qubo_risolutori.py --k 5 10 --beta 0 0.25 0.5
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lasso_pool import CANDIDATI, Prep, label_of, labels, load, variant_spec  # noqa: E402
from qubo import MARGINE, costruisci, limite_g, minimo_esatto, obiettivo  # noqa: E402
from qubo_matrici import POOL, discretize, entropy, mutual_info  # noqa: E402

OUT = Path("reports/qubo")
FIG = Path("reports/figures")
SEED = 2026
C_GRID = np.logspace(-3, 1, 60)


def ingredienti(Z: np.ndarray, y: np.ndarray) -> dict:
    """Rilevanza e ridondanza nelle due versioni, normalizzate al proprio massimo."""
    n = Z.shape[1]
    codes, ncat = zip(*(discretize(Z[:, j]) for j in range(n)))
    H = np.array([entropy(codes[j], ncat[j]) for j in range(n)])
    cy, ncy = discretize(y)
    Hy = entropy(cy, ncy)

    Ip = np.array([abs(np.corrcoef(Z[:, j], y)[0, 1]) for j in range(n)])
    Im = np.array([mutual_info(codes[j], ncat[j], cy, ncy) for j in range(n)]) / np.sqrt(H * Hy)
    Rp = np.abs(np.corrcoef(Z, rowvar=False))
    Rm = np.zeros((n, n))
    for i in range(n):
        for j in range(i + 1, n):
            Rm[i, j] = Rm[j, i] = mutual_info(codes[i], ncat[i], codes[j], ncat[j])
    Rm /= np.sqrt(np.outer(H, H))
    for M in (Rp, Rm):
        np.fill_diagonal(M, 0.0)
    norm = lambda v: v / v.max()
    return {"pearson": (norm(Ip), norm(Rp)), "mi": (norm(Im), norm(Rm))}


def valore(I, R, S, b: float) -> float:
    """La funzione obiettivo: rilevanza media meno ridondanza media."""
    ril, red = obiettivo(I, R, S)
    return (1 - b) * ril - b * red


def ricottura(I, R, k: int, b: float, seed: int, passi: int = 20_000,
              riavvii: int = 10, t0: float = 0.2, t1: float = 1e-4):
    """Ricottura simulata con mosse di scambio: la cardinalita' resta k per costruzione.

    Il valore si aggiorna in modo incrementale. Uno scambio tocca la rilevanza solo
    delle due variabili scambiate e la ridondanza solo dei termini che le contengono,
    quindi il conto e' O(k) invece di O(k^2) ed e' identico a ricalcolare tutto da
    zero: la sequenza dei numeri casuali e le decisioni di accettazione non cambiano.
    """
    rng = np.random.default_rng(seed)
    n = len(I)
    w_ril = (1 - b) / k
    w_red = b / (k * (k - 1) / 2)
    temp = t0 * (t1 / t0) ** (np.arange(passi) / passi)
    best_S, best_v = None, -np.inf
    for _ in range(riavvii):
        S = rng.choice(n, k, replace=False)
        dentro = np.zeros(n, dtype=bool)
        dentro[S] = True
        s_ril = float(I[S].sum())
        s_red = float(R[np.ix_(S, S)].sum()) / 2
        v = w_ril * s_ril - w_red * s_red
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
                best_S, best_v = np.sort(S).copy(), v
    return np.asarray(best_S), best_v


def lasso_k(X, y, tr, k: int):
    """Le k colonne che sopravvivono alla penalita' L1 piu' stretta compatibile con k."""
    for C in C_GRID:
        m = LogisticRegression(penalty="l1", solver="liblinear", C=C).fit(X[tr], y[tr])
        nz = np.flatnonzero(np.abs(m.coef_[0]) > 1e-8)
        if len(nz) >= k:
            return nz[np.argsort(-np.abs(m.coef_[0][nz]))][:k]
    return np.arange(min(k, X.shape[1]))


def auc(X, y, tr, te, S) -> float:
    S = np.asarray(S)
    m = LogisticRegression(max_iter=3000).fit(X[tr][:, S], y[tr])
    return float(roc_auc_score(y[te], m.predict_proba(X[te][:, S])[:, 1]))


def grafico_beta(agg: pd.DataFrame, auc_40: float, fold: int, tag: str) -> Path | None:
    """b sull'asse orizzontale, AUC su quello verticale: una curva per versione."""
    cur = agg[agg.risolutore == "ricottura"]
    if cur.beta.nunique() < 3 or cur.k.nunique() != 1:
        return None
    k = int(cur.k.iloc[0])
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for versione, colore in [("pearson", "#1f77b4"), ("mi", "#d62728")]:
        c = cur[cur.versione == versione].sort_values("beta")
        ax.errorbar(c.beta, c.auc_media, yerr=c.auc_sd, marker="o", capsize=3,
                    color=colore, label=f"ricottura, {versione}")
    ax.axhline(auc_40, ls="--", lw=1, color="0.35", label="tutte le 40 colonne")
    for ris, stile in [("rilevanza", ":"), ("lasso", "-.")]:
        rif = agg[agg.risolutore == ris].auc_media.mean()
        if not np.isnan(rif):
            ax.axhline(rif, ls=stile, lw=1, color="0.55", label=f"{ris}, k={k}")
    ax.set_xlabel("b, peso della ridondanza")
    ax.set_ylabel("AUC fuori campione")
    ax.set_title(f"Scelta di b a k={k}, media su {fold} ripartizioni per paziente")
    ax.legend(fontsize=8)
    fig.tight_layout()
    FIG.mkdir(parents=True, exist_ok=True)
    out = FIG / f"qubo_beta_auc{tag}.png"
    fig.savefig(out, dpi=160)
    plt.close(fig)
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--k", type=int, nargs="+", default=[5, 10, 15, 20])
    ap.add_argument("--beta", type=float, nargs="+", default=[0.0, 0.15, 0.25, 0.35, 0.5, 0.65])
    ap.add_argument("--fold", type=int, default=5)
    ap.add_argument("--tag", default="", help="suffisso dei file in uscita")
    args = ap.parse_args()
    t0 = time.time()

    d, meta = load(CANDIDATI)
    lab = labels(meta["r3"])
    prep = Prep(d, variant_spec("primaria", d, meta["r3"]))
    pool = list(pd.read_csv(POOL).colonna)
    y, groups = d.target.values.astype(int), d.subject_id.values
    print(f"sviluppo: {len(d):,} permanenze, {d.subject_id.nunique():,} pazienti · "
          f"{len(pool)} colonne nel pool")

    righe, insiemi = [], []
    cv = StratifiedGroupKFold(n_splits=args.fold, shuffle=True, random_state=SEED)
    for f, (tr, te) in enumerate(cv.split(d, y, groups)):
        X, nomi = prep.fit_transform(tr)
        pos = [nomi.index(c) for c in pool]
        Z = X[:, pos]
        ing = ingredienti(Z[tr], y[tr])
        auc_40 = auc(Z, y, tr, te, np.arange(len(pool)))
        print(f"\n--- ripartizione {f}: {len(tr):,} / {len(te):,} · "
              f"AUC con tutte le 40 colonne {auc_40:.4f} · {time.time()-t0:.0f} s")
        righe.append(dict(fold=f, versione="-", risolutore="tutte_40", k=40, beta=np.nan,
                          auc=auc_40, valore=np.nan, ril_media=np.nan, red_media=np.nan))

        for versione, (I, R) in ing.items():
            for k in args.k:
                S_las = lasso_k(Z, y, tr, k)
                for b in args.beta:
                    sols = {"rilevanza": np.argsort(-I)[:k] if b == args.beta[0] else None,
                            "ricottura": ricottura(I, R, k, b, SEED + 7 * f)[0]}
                    if k == 5:
                        sols["esatto"] = minimo_esatto(*costruisci(I, R, k, b)[:2],
                                                       len(I), k)[1]
                    if b == args.beta[0]:
                        sols["rilevanza"] = np.argsort(-I)[:k]
                        sols["lasso"] = S_las
                    for ris, S in sols.items():
                        if S is None:
                            continue
                        ril, red = obiettivo(I, R, S)
                        righe.append(dict(fold=f, versione=versione, risolutore=ris, k=k,
                                          beta=b, auc=auc(Z, y, tr, te, S),
                                          valore=valore(I, R, S, b),
                                          ril_media=ril, red_media=red))
                        insiemi.append(dict(fold=f, versione=versione, risolutore=ris, k=k,
                                            beta=b, variabili=" | ".join(
                                                label_of(pool[j], lab) for j in sorted(S))))
            print(f"    {versione}: fatto · {time.time()-t0:.0f} s")

    r = pd.DataFrame(righe)
    r.to_csv(OUT / f"risolutori{args.tag}_fold.csv", index=False, float_format="%.6g")
    pd.DataFrame(insiemi).to_csv(OUT / f"risolutori{args.tag}_insiemi.csv", index=False)

    agg = (r[r.risolutore != "tutte_40"]
           .groupby(["versione", "risolutore", "k", "beta"], dropna=False)
           .agg(auc_media=("auc", "mean"), auc_sd=("auc", "std"),
                valore_medio=("valore", "mean"), ril_media=("ril_media", "mean"),
                red_media=("red_media", "mean")).reset_index())
    agg.to_csv(OUT / f"risolutori{args.tag}.csv", index=False, float_format="%.6g")
    a40 = float(r[r.risolutore == "tutte_40"].auc.mean())
    g = grafico_beta(agg, a40, args.fold, args.tag)
    print(f"\nAUC con tutte le 40 colonne: {a40:.4f}")
    if g:
        print(f"grafico: {g}")
    print(f"scritti i risultati in {OUT}/ · {time.time()-t0:.0f} s")


if __name__ == "__main__":
    main()
