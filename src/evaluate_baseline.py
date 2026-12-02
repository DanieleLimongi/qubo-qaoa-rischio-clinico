"""Valutazione di riferimento del pool v5, senza feature selection.

Misura quanto segnale c'e' nel dataset prima di selezionare qualunque cosa: e'
il tetto con cui confrontare i sottoinsiemi scelti da MI, LASSO, SA-QUBO e
QAOA. Non sceglie variabili e non tocca il test.

DIVISIONE DEI DATI
------------------
Alla prima esecuzione fissa una volta per tutte il test: il 20% dei PAZIENTI,
stratificato sul target, seed 2026. La divisione e' salvata in
data/processed/split_v4.csv e riletta identica a ogni esecuzione successiva:
nessuno script puo' ridisegnarla in silenzio. Tutte le permanenze dello stesso
paziente stanno dalla stessa parte.

Questo script usa SOLO la parte di sviluppo. Sul test non calcola nulla.

VALUTAZIONE
-----------
Validazione incrociata a 5 fold, raggruppata per paziente e stratificata sul
target, ripetuta con piu' seed. Imputazione e scaling stanno dentro la pipeline,
quindi sono stimati sul solo training di ogni fold. Per ogni configurazione si
riportano media, deviazione standard, minimo e massimo sui fold: una
differenza fra due configurazioni che sta dentro la loro dispersione non e' una
differenza.

Insiemi di feature, letti dai dizionari e mai scritti a mano:
  numeriche        in_pool = 1 in reports/feature_spec.csv (il pool del QUBO)
  physiology-only  numeriche senza is_treatment = 1
  + categoriche    numeriche + in_pool = 1 in reports/categorical_spec.csv
                   (analisi di sensibilita')

Legge data/processed/icu_dataset_v5.csv, che contiene entrambi i rami
(python src/build_modelling_dataset.py).

    python src/evaluate_baseline.py              # 3 ripetizioni x 5 fold
    python src/evaluate_baseline.py --repeats 1  # giro rapido
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, f1_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

DATASET = Path("data/processed/icu_dataset_v5.csv")
SPLIT = Path("data/processed/split_v4.csv")
NUM_SPEC = Path("reports/feature_spec.csv")
CAT_SPEC = Path("reports/categorical_spec.csv")
OUT_SUMMARY = Path("reports/baseline_v5.csv")
OUT_FOLDS = Path("reports/baseline_v5_folds.csv")

SPLIT_SEED = 2026
N_FOLDS = 5


def feature_sets() -> dict[str, list[str]]:
    num = pd.read_csv(NUM_SPEC)
    num = num[num.in_pool == 1]
    cat = pd.read_csv(CAT_SPEC)
    cat = cat[cat.in_pool == 1]
    return {
        "numeriche": list(num.feature),
        "physiology-only": list(num[num.is_treatment == 0].feature),
        "+ categoriche": list(num.feature) + list(cat.feature),
    }


def models() -> dict[str, object]:
    return {
        "logistica": lambda: make_pipeline(SimpleImputer(strategy="median"),
                                           StandardScaler(),
                                           LogisticRegression(max_iter=3000)),
        "boosting": lambda: HistGradientBoostingClassifier(random_state=0),
    }


def load_or_make_split(data: pd.DataFrame) -> pd.Series:
    """Restituisce, per ogni stay, 'sviluppo' o 'test'."""
    if SPLIT.exists():
        split = pd.read_csv(SPLIT)
        if set(split.stay_id) != set(data.stay_id):
            sys.exit(f"{SPLIT} non copre esattamente il dataset: non lo riscrivo, "
                     "va rigenerato a mano e consapevolmente.")
        print(f"divisione riletta da {SPLIT}")
    else:
        # Il primo fold di una divisione per paziente a 5 parti e' il test: 20%.
        sgkf = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SPLIT_SEED)
        _, test_idx = next(sgkf.split(data, data.target, data.subject_id))
        split = pd.DataFrame({"stay_id": data.stay_id, "subject_id": data.subject_id,
                              "set": "sviluppo"})
        split.loc[split.index[test_idx], "set"] = "test"
        split.to_csv(SPLIT, index=False)
        print(f"divisione creata e salvata in {SPLIT} (seed {SPLIT_SEED})")

    s = data[["stay_id"]].merge(split, on="stay_id", how="left")
    dev_p = set(s.loc[s.set == "sviluppo", "subject_id"])
    test_p = set(s.loc[s.set == "test", "subject_id"])
    if dev_p & test_p:
        sys.exit("pazienti presenti sia in sviluppo sia in test")
    return s.set.values


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repeats", type=int, default=3)
    args = ap.parse_args()

    data = pd.read_csv(DATASET)
    which = load_or_make_split(data)
    dev = data[which == "sviluppo"].reset_index(drop=True)
    test = data[which == "test"]
    print(f"sviluppo {len(dev):,} stay ({dev.subject_id.nunique():,} pazienti, "
          f"classe 1 {100 * dev.target.mean():.2f}%) · "
          f"test {len(test):,} stay, chiuso")

    sets, mods = feature_sets(), models()
    y, groups = dev.target.values, dev.subject_id.values
    rows = []
    t0 = time.time()
    for rep in range(args.repeats):
        cv = StratifiedGroupKFold(n_splits=N_FOLDS, shuffle=True, random_state=rep)
        for fold, (tr, va) in enumerate(cv.split(dev, y, groups)):
            for set_name, feats in sets.items():
                X = dev[feats]
                for mod_name, make in mods.items():
                    m = make()
                    m.fit(X.iloc[tr], y[tr])
                    p = m.predict_proba(X.iloc[va])[:, 1]
                    rows.append(dict(ripetizione=rep, fold=fold, insieme=set_name,
                                     n_feature=len(feats), modello=mod_name,
                                     roc_auc=roc_auc_score(y[va], p),
                                     pr_auc=average_precision_score(y[va], p),
                                     f1=f1_score(y[va], p >= 0.5)))
        print(f"  ripetizione {rep + 1}/{args.repeats} fatta ({time.time() - t0:.0f} s)")

    folds = pd.DataFrame(rows)
    folds.to_csv(OUT_FOLDS, index=False)
    summ = (folds.groupby(["modello", "insieme", "n_feature"])
                 .agg(roc_auc_media=("roc_auc", "mean"), roc_auc_sd=("roc_auc", "std"),
                      roc_auc_min=("roc_auc", "min"), roc_auc_max=("roc_auc", "max"),
                      pr_auc_media=("pr_auc", "mean"), pr_auc_sd=("pr_auc", "std"),
                      f1_media=("f1", "mean"), f1_sd=("f1", "std"),
                      n_fold=("roc_auc", "size"))
                 .reset_index().round(4))
    summ.to_csv(OUT_SUMMARY, index=False)

    print(f"\n{'modello':<10} {'insieme':<16} {'feat':>4}  {'ROC-AUC':>15}  "
          f"{'PR-AUC':>15}  {'F1':>15}")
    for _, r in summ.sort_values(["modello", "n_feature"]).iterrows():
        print(f"{r.modello:<10} {r.insieme:<16} {r.n_feature:>4}  "
              f"{r.roc_auc_media:.3f} ± {r.roc_auc_sd:.3f}    "
              f"{r.pr_auc_media:.3f} ± {r.pr_auc_sd:.3f}    "
              f"{r.f1_media:.3f} ± {r.f1_sd:.3f}")
    print(f"\n{int(summ.n_fold.iloc[0])} fold per configurazione · "
          f"scritti {OUT_SUMMARY} e {OUT_FOLDS}")


if __name__ == "__main__":
    main()
