#!/usr/bin/env python3
"""Build the modelling dataset: composite target, minus the deaths that
precede the prediction time.

Two corrections to the length-of-stay label, both about the same instant: the
prediction is made at intime + 24 hours, and everything the label says must lie
in that instant's future.

1. Composite target. LOS alone treats death as a short stay: a patient who dies
   at hour 30 lands in class 0, next to a patient discharged alive on day two.
   The two are opposite outcomes, and a model trained on that label learns to
   call the dying patient "low risk".

       target = 1  if  ICU LOS > 72h  OR  hospital death within 72h of intime
       target = 0  otherwise

2. Deaths before the prediction time are dropped. Excluding stays under 24
   hours does NOT exclude them: MIMIC's registered outtime can run past the
   recorded deathtime, so a stay whose patient died at hour 19 can carry a LOS
   of 75 hours and be labelled class 1 by the LOS rule alone. Predicting at
   hour 24 an event already recorded as past is not prediction. Those stays are
   removed and listed in a report, not relabelled.

This script never writes its own input. The phase-4 extraction stays exactly as
SQL produced it, so rerunning the extraction cannot undo the target and
rerunning this script cannot destroy an earlier state: the modelling dataset is
always rebuilt from scratch out of two immutable inputs.

    python src/apply_composite_target.py --mortality data/raw/icu_cohort_mortality.csv
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

DEFAULT_DATASET = Path("data/raw/icu_features_v5.csv")
DEFAULT_MORTALITY = Path("data/raw/icu_cohort_mortality.csv")
DEFAULT_OUTPUT = Path("data/processed/icu_modelling_v5.csv")
DEFAULT_SUMMARY = Path("reports/target_composite_summary.csv")
DEFAULT_EXCLUDED = Path("reports/excluded_death_before_prediction.csv")

# The frozen phase-4 extraction. These are the counts of the input, not of the
# output: the output is smaller by exactly the excluded stays.
EXPECTED_ROWS = 74829
EXPECTED_PATIENTS = 54551

PREDICTION_HOUR = 24.0
HORIZON_HOUR = 72.0

# Present in the mortality export, but they must never reach the dataset:
# deathtime is after the prediction time and hours_to_death encodes the outcome.
FORBIDDEN = ("deathtime", "hours_to_death", "died_in_icu", "died_within_72h",
             "target_los_only")


def load_mortality(path: Path) -> pd.DataFrame:
    if not path.exists():
        sys.exit(f"{path} non esiste. Esporta prima la tabella di sql/06_mortality_flag.sql")
    frame = pd.read_csv(path)
    required = {"stay_id", "hours_to_death", "died_within_72h"}
    missing = required - set(frame.columns)
    if missing:
        sys.exit(f"Colonne mancanti nell'export: {sorted(missing)}")
    if frame.stay_id.duplicated().any():
        sys.exit("stay_id duplicati nell'export della mortalità.")
    if not frame.died_within_72h.isin((0, 1)).all():
        sys.exit("died_within_72h non è binaria.")

    # A death recorded with no timing cannot be placed relative to the
    # prediction time, so it cannot be trusted to build the label.
    if "deathtime" in frame.columns:
        orphan = frame.deathtime.notna() & frame.hours_to_death.isna()
        if orphan.any():
            sys.exit(f"{int(orphan.sum())} decessi senza hours_to_death.")

    # The flag is recomputed here from the timing rather than trusted as
    # exported, so that the boundary convention lives in one place and an
    # export produced by an older revision of the SQL cannot silently impose a
    # different one. A disagreement is reported, not accepted.
    derived = (frame.hours_to_death <= HORIZON_HOUR).fillna(False).astype(int)
    diff = int((derived != frame.died_within_72h.astype(int)).sum())
    if diff:
        print(f"Nota: {diff} stay in cui died_within_72h dell'export differisce "
              f"dalla soglia <= {HORIZON_HOUR:g}h applicata qui. Vale questa.")
    frame = frame.assign(died_within_72h=derived)

    return frame[["stay_id", "hours_to_death", "died_within_72h"]]


def build(data: pd.DataFrame, mortality: pd.DataFrame):
    merged = data.merge(mortality, on="stay_id", how="left", validate="one_to_one")
    if merged.died_within_72h.isna().any():
        n = int(merged.died_within_72h.isna().sum())
        sys.exit(f"{n:,} stay della coorte non trovati nell'export della mortalità.")

    # The prediction is made at intime + 24h, and the label must describe that
    # instant's future. A death falling exactly on it is simultaneous with the
    # prediction, not subsequent to it, so the bound is inclusive and the stay
    # is dropped. The two bounds are deliberately opposite: hour 24 is the
    # instant the prediction is made and is excluded from the future, hour 72
    # is the last instant of the horizon and is included in the event.
    dead_before = merged.hours_to_death <= PREDICTION_HOUR
    excluded = merged.loc[dead_before, ["subject_id", "hadm_id", "stay_id",
                                        "hours_to_death", "target"]].copy()
    excluded = excluded.rename(columns={"target": "target_los_only"})
    excluded["reason"] = "death_before_prediction_time"
    excluded = excluded.sort_values("hours_to_death")

    kept = merged.loc[~dead_before].copy()

    old = kept.target.astype(int)
    new = ((old == 1) | (kept.died_within_72h == 1)).astype(int)

    # A death beyond 72h in a stay already longer than 72h changes nothing:
    # every flip must go from 0 to 1, never the other way.
    if (new < old).any():
        sys.exit("Il target composito non può abbassare un'etichetta da 1 a 0.")

    stats = {
        "n_rows_extraction": len(merged),
        "n_excluded_death_before_prediction": len(excluded),
        "n_excluded_negative_hours": int((merged.hours_to_death < 0).sum()),
        "n_excluded_already_class_1": int((excluded.target_los_only == 1).sum()),
        "n_rows_modelling": len(kept),
        "n_patients_modelling": int(kept.subject_id.nunique()),
        "n_deaths_within_72h_kept": int(kept.died_within_72h.sum()),
        "n_flips": int((new != old).sum()),
        "class_1_before": int(old.sum()),
        "class_1_after": int(new.sum()),
        "class_1_pct_before": round(100 * old.mean(), 3),
        "class_1_pct_after": round(100 * new.mean(), 3),
    }

    kept["target"] = new
    return kept.drop(columns=["hours_to_death", "died_within_72h"]), excluded, stats


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mortality", type=Path, default=DEFAULT_MORTALITY,
                        help="CSV esportato da sql/06_mortality_flag.sql")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET,
                        help="estrazione di fase 4, mai riscritta")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--summary-output", type=Path, default=DEFAULT_SUMMARY)
    parser.add_argument("--excluded-output", type=Path, default=DEFAULT_EXCLUDED)
    parser.add_argument("--dry-run", action="store_true",
                        help="stampa l'impatto senza scrivere nulla")
    args = parser.parse_args()

    if args.output.resolve() == args.dataset.resolve():
        sys.exit("--output non può coincidere con l'estrazione di fase 4.")

    data = pd.read_csv(args.dataset)
    columns_before = list(data.columns)

    if len(data) != EXPECTED_ROWS:
        sys.exit(f"{args.dataset}: {len(data):,} righe, attese {EXPECTED_ROWS:,}. "
                 "L'input deve essere l'estrazione di fase 4 non modificata.")
    if data.subject_id.nunique() != EXPECTED_PATIENTS:
        sys.exit(f"{args.dataset}: {data.subject_id.nunique():,} pazienti, "
                 f"attesi {EXPECTED_PATIENTS:,}.")

    updated, excluded, stats = build(data, load_mortality(args.mortality))

    leaked = [c for c in FORBIDDEN if c in updated.columns]
    if leaked:
        sys.exit(f"Colonne di leakage arrivate al dataset: {leaked}")
    if list(updated.columns) != columns_before:
        sys.exit("Lo schema del dataset è cambiato: atteso identico all'estrazione.")
    if len(updated) + len(excluded) != EXPECTED_ROWS:
        sys.exit("Righe tenute ed escluse non ricompongono l'estrazione.")

    print("=== ESCLUSIONE DECESSI PRIMA DEL PREDICTION TIME ===")
    print(f"Stay esclusi: {stats['n_excluded_death_before_prediction']:,} "
          f"(di cui {stats['n_excluded_negative_hours']} con decesso precedente "
          f"all'ingresso in ICU)")
    print(f"  fra questi, gia in classe 1 per la sola LOS: "
          f"{stats['n_excluded_already_class_1']:,}")
    print(f"Coorte di modellazione: {stats['n_rows_modelling']:,} stay, "
          f"{stats['n_patients_modelling']:,} pazienti")

    print("\n=== TARGET COMPOSITO ===")
    print(f"Decessi entro 72h nella coorte tenuta: {stats['n_deaths_within_72h_kept']:,}")
    print(f"Etichette che passano da 0 a 1:        {stats['n_flips']:,}")
    print(f"Classe 1: {stats['class_1_before']:,} "
          f"({stats['class_1_pct_before']}%)  ->  "
          f"{stats['class_1_after']:,} ({stats['class_1_pct_after']}%)")

    if args.dry_run:
        print("\nDry-run: nessun file scritto.")
        return

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.summary_output.parent.mkdir(parents=True, exist_ok=True)
    updated.to_csv(args.output, index=False, na_rep="")
    excluded.to_csv(args.excluded_output, index=False)
    pd.DataFrame([stats]).to_csv(args.summary_output, index=False)

    print("\n=== FILE GENERATI ===")
    print(f"Dataset di modellazione: {args.output}")
    print(f"Stay esclusi:            {args.excluded_output}")
    print(f"Riepilogo:               {args.summary_output}")
    print(f"\nEstrazione di fase 4 non modificata: {args.dataset}")


if __name__ == "__main__":
    main()
