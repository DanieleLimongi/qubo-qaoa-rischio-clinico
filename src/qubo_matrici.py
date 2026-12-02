"""Rilevanza e ridondanza sulle 40 variabili del pool: gli ingredienti del QUBO.

Riusa il caricamento e le trasformazioni di lasso_pool.py, cosi' le colonne sono
esattamente quelle su cui e' stato costruito il pool e i numeri sono confrontabili
con quelli del capitolo sulla costruzione del dataset. Il test non viene mai letto:
load() tiene le sole righe di sviluppo.

Per ogni variabile si calcola la rilevanza rispetto al target, per ogni coppia la
ridondanza, in due versioni:

  pearson  valore assoluto del coefficiente di correlazione lineare. Con il target
           binario e' la correlazione punto-biseriale, fra due colonne binarie e'
           il coefficiente phi.
  mutua    mutua informazione in bit, stimatore plug-in su tabella di contingenza.
  informaz Le colonne continue sono discretizzate in N_BIN classi di uguale
           frequenza, quelle con pochi valori distinti sono usate come sono.
           Si riporta anche la versione normalizzata MI / sqrt(H_i H_j), che sta
           fra 0 e 1 come il valore assoluto della correlazione.

    python src/qubo_matrici.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lasso_pool import CANDIDATI, Prep, label_of, labels, load, variant_spec  # noqa: E402

POOL = Path("reports/lasso_pool/primaria_pool.csv")
OUT = Path("reports/qubo")
N_BIN = 10


def discretize(x: np.ndarray, n_bin: int = N_BIN) -> tuple[np.ndarray, int]:
    """Codici interi 0..k-1. Poche modalita' restano come sono, il resto a quantili."""
    u = np.unique(x)
    if len(u) <= n_bin:
        return np.searchsorted(u, x), len(u)
    edges = np.unique(np.quantile(x, np.linspace(0, 1, n_bin + 1)[1:-1]))
    codes = np.searchsorted(edges, x, side="right")
    return codes, int(codes.max()) + 1


def entropy(a: np.ndarray, na: int) -> float:
    p = np.bincount(a, minlength=na) / len(a)
    p = p[p > 0]
    return float(-(p * np.log2(p)).sum())


def mutual_info(a: np.ndarray, na: int, b: np.ndarray, nb: int) -> float:
    joint = np.bincount(a * nb + b, minlength=na * nb).reshape(na, nb) / len(a)
    pi = joint.sum(axis=1, keepdims=True)
    pj = joint.sum(axis=0, keepdims=True)
    nz = joint > 0
    return float((joint[nz] * np.log2(joint[nz] / (pi @ pj)[nz])).sum())


def main() -> None:
    d, meta = load(CANDIDATI)
    lab = labels(meta["r3"])
    prep = Prep(d, variant_spec("primaria", d, meta["r3"]))
    X, names = prep.fit_transform(np.arange(len(d)))
    y = d.target.values.astype(int)
    print(f"sviluppo: {len(d):,} permanenze, {d.subject_id.nunique():,} pazienti, "
          f"{len(names)} colonne candidate")

    pool = list(pd.read_csv(POOL).colonna)
    pos = [names.index(c) for c in pool]
    Z = X[:, pos]
    n = len(pool)
    etich = [label_of(c, lab) for c in pool]
    print(f"pool: {n} colonne, {n * (n - 1) // 2} coppie")

    # --- discretizzazione, una volta sola ---
    codes, ncat = [], []
    for j in range(n):
        c, k = discretize(Z[:, j])
        codes.append(c)
        ncat.append(k)
    H = np.array([entropy(codes[j], ncat[j]) for j in range(n)])
    cy, ncy = discretize(y)
    Hy = entropy(cy, ncy)

    # --- rilevanza ---
    pear_y = np.array([abs(np.corrcoef(Z[:, j], y)[0, 1]) for j in range(n)])
    mi_y = np.array([mutual_info(codes[j], ncat[j], cy, ncy) for j in range(n)])
    nmi_y = mi_y / np.sqrt(H * Hy)

    ril = pd.DataFrame({
        "colonna": pool, "etichetta": etich, "modalita": ncat,
        "pearson_target": pear_y, "mi_target_bit": mi_y, "nmi_target": nmi_y})
    ril["rango_pearson"] = ril.pearson_target.rank(ascending=False).astype(int)
    ril["rango_mi"] = ril.mi_target_bit.rank(ascending=False).astype(int)
    ril["scarto_rango"] = (ril.rango_pearson - ril.rango_mi).abs()

    # --- ridondanza ---
    Rp = np.abs(np.corrcoef(Z, rowvar=False))
    Rm = np.zeros((n, n))
    for i in range(n):
        for j in range(i + 1, n):
            Rm[i, j] = Rm[j, i] = mutual_info(codes[i], ncat[i], codes[j], ncat[j])
    Rn = Rm / np.sqrt(np.outer(H, H))
    np.fill_diagonal(Rp, 1.0)
    np.fill_diagonal(Rn, 1.0)
    np.fill_diagonal(Rm, H)

    OUT.mkdir(parents=True, exist_ok=True)
    ril.round(4).to_csv(OUT / "rilevanza.csv", index=False)
    for nome, M in [("pearson", Rp), ("mi_bit", Rm), ("mi_norm", Rn)]:
        pd.DataFrame(M, index=pool, columns=pool).round(4).to_csv(OUT / f"ridondanza_{nome}.csv")

    # --- coppie piu' ridondanti ---
    iu = np.triu_indices(n, 1)
    coppie = pd.DataFrame({
        "a": [etich[i] for i in iu[0]], "b": [etich[j] for j in iu[1]],
        "pearson": Rp[iu], "mi_bit": Rm[iu], "mi_norm": Rn[iu]})
    coppie.sort_values("pearson", ascending=False).round(4).to_csv(
        OUT / "coppie_ridondanti.csv", index=False)

    # --- concordanza fra le due versioni ---
    rk = lambda v: pd.Series(v).rank().values
    sp_ril = float(np.corrcoef(rk(pear_y), rk(mi_y))[0, 1])
    sp_red = float(np.corrcoef(rk(Rp[iu]), rk(Rn[iu]))[0, 1])

    sommario = dict(
        permanenze=int(len(d)), pazienti=int(d.subject_id.nunique()),
        n_variabili=n, n_coppie=int(len(iu[0])), n_bin=N_BIN,
        rilevanza_pearson=dict(mediana=float(np.median(pear_y)), min=float(pear_y.min()),
                               max=float(pear_y.max())),
        rilevanza_mi_bit=dict(mediana=float(np.median(mi_y)), min=float(mi_y.min()),
                              max=float(mi_y.max())),
        ridondanza_pearson=dict(mediana=float(np.median(Rp[iu])), max=float(Rp[iu].max()),
                                oltre_0_5=int((Rp[iu] > 0.5).sum()),
                                oltre_0_7=int((Rp[iu] > 0.7).sum())),
        ridondanza_mi_norm=dict(mediana=float(np.median(Rn[iu])), max=float(Rn[iu].max()),
                                oltre_0_5=int((Rn[iu] > 0.5).sum()),
                                oltre_0_7=int((Rn[iu] > 0.7).sum())),
        spearman_rilevanza=sp_ril, spearman_ridondanza=sp_red,
        entropia_target_bit=Hy,
        scarto_rango_max=int(ril.scarto_rango.max()),
        primi_10_uguali=int(len(set(ril.nlargest(10, "pearson_target").colonna)
                                & set(ril.nlargest(10, "mi_target_bit").colonna))))
    (OUT / "sommario.json").write_text(json.dumps(sommario, indent=2))

    print(f"\nrilevanza  pearson mediana {np.median(pear_y):.3f}  max {pear_y.max():.3f}")
    print(f"rilevanza  mi      mediana {np.median(mi_y):.4f}  max {mi_y.max():.4f} bit")
    print(f"ridondanza pearson mediana {np.median(Rp[iu]):.3f}  max {Rp[iu].max():.3f}  "
          f"oltre 0,5: {(Rp[iu] > 0.5).sum()}")
    print(f"ridondanza mi norm mediana {np.median(Rn[iu]):.3f}  max {Rn[iu].max():.3f}  "
          f"oltre 0,5: {(Rn[iu] > 0.5).sum()}")
    print(f"\nconcordanza fra le due versioni: rilevanza {sp_ril:.3f}, "
          f"ridondanza {sp_red:.3f}; {sommario['primi_10_uguali']}/10 variabili in comune "
          f"fra le prime dieci; scarto di rango massimo {sommario['scarto_rango_max']}")
    print(f"\nscritti i risultati in {OUT}/")


if __name__ == "__main__":
    main()
