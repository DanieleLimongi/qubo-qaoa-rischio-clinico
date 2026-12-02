"""Dataset di modellazione del pool v5.

Parte dal file con il target composito (src/apply_composite_target.py) e tiene
soltanto le chiavi, il target e le feature con in_pool = 1. Le colonne non sono
scritte qui: vengono lette dai due dizionari, reports/feature_spec.csv per il
ramo numerico e reports/categorical_spec.csv per quello categorico, cosi' che
il dataset non possa divergere dalle regole che lo definiscono.

Il dataset principale contiene entrambi i rami, numerico e categorico
(data/raw/icu_categorical_24h.csv, esportato da
sql/17_categorical_assemble_24h.sql): e' il risultato completo delle regole.
Se il ramo categorico resti nel pool del QUBO si decide dopo, in modellazione.
Il file del solo ramo numerico ha un nome diverso apposta.

    python src/build_modelling_dataset.py                  # entrambi i rami
    python src/build_modelling_dataset.py --solo-numerico  # solo numerico
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

MODELLING = Path("data/processed/icu_modelling_v5.csv")
CATEGORICAL = Path("data/raw/icu_categorical_24h.csv")
NUM_SPEC = Path("reports/feature_spec.csv")
CAT_SPEC = Path("reports/categorical_spec.csv")
OUT_MAIN = Path("data/processed/icu_dataset_v5.csv")
OUT_NUMERIC = Path("data/processed/icu_dataset_v5_numerico.csv")
COVERAGE = Path("reports/dataset_v5_coverage.csv")

KEYS = ["subject_id", "hadm_id", "stay_id"]
EXPECTED_ROWS = 74581
EXPECTED_PATIENTS = 54376
EXTRACTION_ROWS = 74829
LEAKAGE = ("los", "outtime", "intime", "dischtime", "deathtime", "admittime",
           "hours_to_death", "died_in_icu", "died_within_72h", "target_los_only",
           "first_careunit")


def fail(msg: str) -> None:
    sys.exit(f"FALLITO: {msg}")


def pool_from_specs(with_categorical: bool) -> pd.DataFrame:
    num = pd.read_csv(NUM_SPEC)
    num = num[num.in_pool == 1][["feature", "domain", "is_treatment"]]
    num["ramo"] = "numerico"
    if not with_categorical:
        return num.reset_index(drop=True)
    cat = pd.read_csv(CAT_SPEC)
    cat = cat[cat.in_pool == 1][["feature", "domain", "is_treatment"]]
    cat["ramo"] = "categorico"
    return pd.concat([num, cat], ignore_index=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--solo-numerico", action="store_true",
                    help="costruisce il solo ramo numerico")
    ap.add_argument("--categorical", type=Path, default=CATEGORICAL)
    args = ap.parse_args()

    data = pd.read_csv(MODELLING)
    if len(data) != EXPECTED_ROWS:
        fail(f"{MODELLING}: {len(data):,} righe, attese {EXPECTED_ROWS:,}")

    with_cat = not args.solo_numerico
    if with_cat:
        if not args.categorical.exists():
            fail(f"{args.categorical} non esiste")
        cat = pd.read_csv(args.categorical)
        if len(cat) != EXTRACTION_ROWS or cat.stay_id.duplicated().any():
            fail(f"{args.categorical}: attese {EXTRACTION_ROWS:,} righe con stay_id unici")
        expected_cat = set(pd.read_csv(CAT_SPEC).feature)
        got_cat = set(cat.columns) - {"stay_id"}
        if got_cat != expected_cat:
            fail(f"colonne categoriche diverse dal dizionario: "
                 f"mancano {sorted(expected_cat - got_cat)}, "
                 f"in piu' {sorted(got_cat - expected_cat)}")
        data = data.merge(cat, on="stay_id", how="left", validate="one_to_one")

    pool = pool_from_specs(with_cat)
    missing = [f for f in pool.feature if f not in data.columns]
    if missing:
        fail(f"feature del dizionario assenti dai dati: {missing}")

    out = data[KEYS + ["target"] + list(pool.feature)].copy()

    # Controlli che bloccano la scrittura.
    leak = [c for c in out.columns if c.lower() in LEAKAGE]
    if leak:
        fail(f"colonne di leakage: {leak}")
    if out.stay_id.duplicated().any():
        fail("stay_id duplicati")
    if out.subject_id.nunique() != EXPECTED_PATIENTS:
        fail(f"{out.subject_id.nunique():,} pazienti, attesi {EXPECTED_PATIENTS:,}")
    if out[KEYS].isna().any().any():
        fail("chiavi nulle")
    if not out.target.isin((0, 1)).all():
        fail("target non binario")

    path = OUT_MAIN if with_cat else OUT_NUMERIC
    out.to_csv(path, index=False)

    cov = pool.copy()
    cov["n_presenti"] = [int(out[f].notna().sum()) for f in pool.feature]
    cov["copertura_pct"] = (100 * cov.n_presenti / len(out)).round(2)
    cov_path = COVERAGE if with_cat else COVERAGE.with_name(COVERAGE.stem + "_numerico.csv")
    cov.sort_values("copertura_pct", ascending=False).to_csv(cov_path, index=False)

    n_tr = int(pool.is_treatment.sum())
    print(f"\nscritto {path}")
    print(f"  {len(out):,} stay, {out.subject_id.nunique():,} pazienti, "
          f"classe 1 {100 * out.target.mean():.2f}%")
    print(f"  {len(pool)} feature: {int((pool.ramo == 'numerico').sum())} numeriche"
          + (f" + {int((pool.ramo == 'categorico').sum())} categoriche" if with_cat else ""))
    print(f"  pool completo {len(pool)}, physiology-only {len(pool) - n_tr}")
    print(f"scritto {cov_path}")


if __name__ == "__main__":
    main()
