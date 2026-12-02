#!/usr/bin/env python3
"""Build the MIMIC-IV ICU length-of-stay cohort.

This module only performs cohort definition. It does not extract predictors or
fit any machine-learning/quantum model.
"""

from __future__ import annotations

import argparse
import hashlib
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd


DEFAULT_INPUT = Path("data/raw/icustays.csv.gz")
DEFAULT_OUTPUT = Path("data/processed/icu_cohort.csv.gz")
DEFAULT_FIGURES_DIR = Path("reports/figures")
DEFAULT_SUMMARY_OUTPUT = Path("reports/cohort_summary.csv")
LOS_TOLERANCE_DAYS = 1e-6

REQUIRED_COLUMNS = (
    "subject_id",
    "hadm_id",
    "stay_id",
    "intime",
    "outtime",
    "los",
)
OUTPUT_COLUMNS = (*REQUIRED_COLUMNS, "target")
ID_COLUMNS = ("subject_id", "hadm_id", "stay_id")
DATETIME_COLUMNS = ("intime", "outtime")


@dataclass(frozen=True)
class CohortSummary:
    """Counts used to document the cohort construction."""

    original_stays: int
    incomplete_stays: int
    stays_under_24h: int
    final_stays: int
    unique_patients: int
    class_0_count: int
    class_1_count: int

    @property
    def class_0_pct(self) -> float:
        return 100 * self.class_0_count / self.final_stays

    @property
    def class_1_pct(self) -> float:
        return 100 * self.class_1_count / self.final_stays


@dataclass(frozen=True)
class ValidationCheck:
    """Outcome and diagnostic detail for one final-cohort validation."""

    name: str
    passed: bool
    details: str


def compute_file_sha256(file_path: Path) -> str:
    """Return a SHA-256 digest without modifying the file."""

    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def load_icustays(input_path: Path) -> pd.DataFrame:
    """Load ``icustays.csv.gz`` and assign analysis-friendly data types.

    Reading is non-destructive: the source file is never opened for writing.
    Values that cannot be parsed are converted to missing values and are then
    exposed by the data-quality report.
    """

    if not input_path.is_file():
        raise FileNotFoundError(f"File di input non trovato: {input_path}")

    data = pd.read_csv(input_path, compression="gzip", low_memory=False)
    validate_columns(data)

    for column in ID_COLUMNS:
        data[column] = pd.to_numeric(data[column], errors="coerce").astype("Int64")
    for column in DATETIME_COLUMNS:
        data[column] = pd.to_datetime(data[column], errors="coerce")
    data["los"] = pd.to_numeric(data["los"], errors="coerce")

    return data


def load_final_cohort(output_path: Path) -> pd.DataFrame:
    """Reload the persisted cohort so validation covers the generated file."""

    if not output_path.is_file():
        raise FileNotFoundError(f"File della coorte non trovato: {output_path}")

    cohort = pd.read_csv(output_path, compression="gzip", low_memory=False)
    missing_columns = [column for column in OUTPUT_COLUMNS if column not in cohort]
    if missing_columns:
        raise ValueError(
            "Colonne assenti dalla coorte salvata: " + ", ".join(missing_columns)
        )

    for column in ID_COLUMNS:
        cohort[column] = pd.to_numeric(cohort[column], errors="coerce").astype("Int64")
    for column in DATETIME_COLUMNS:
        cohort[column] = pd.to_datetime(cohort[column], errors="coerce")
    cohort["los"] = pd.to_numeric(cohort["los"], errors="coerce")
    cohort["target"] = pd.to_numeric(cohort["target"], errors="coerce").astype(
        "Int64"
    )
    return cohort.loc[:, OUTPUT_COLUMNS]


def validate_columns(data: pd.DataFrame) -> None:
    """Raise an informative error if a required source column is absent."""

    missing_columns = [column for column in REQUIRED_COLUMNS if column not in data]
    if missing_columns:
        raise ValueError(
            "Colonne obbligatorie assenti da icustays: "
            + ", ".join(missing_columns)
        )


def print_dataset_inspection(data: pd.DataFrame) -> pd.Series:
    """Print columns, shape, dtypes, and missing values in required fields."""

    missing = data.loc[:, REQUIRED_COLUMNS].isna().sum()

    print("\n=== STRUTTURA DEL DATASET ORIGINALE ===")
    print(f"Colonne ({len(data.columns)}): {list(data.columns)}")
    print(f"Dimensioni (righe, colonne): {data.shape}")
    print("\nTipi delle variabili:")
    print(data.dtypes.to_string())
    print("\nValori mancanti nelle colonne obbligatorie:")
    print(missing.to_string())

    return missing


def describe_los(data: pd.DataFrame, label: str) -> pd.Series:
    """Print and return descriptive LOS statistics, excluding missing values."""

    statistics = data["los"].describe(
        percentiles=[0.25, 0.50, 0.75, 0.90, 0.95, 0.99]
    )
    print(f"\nStatistiche descrittive della LOS - {label} (giorni):")
    print(statistics.to_string(float_format=lambda value: f"{value:.4f}"))
    return statistics


def build_cohort(data: pd.DataFrame) -> tuple[pd.DataFrame, CohortSummary]:
    """Apply completeness/LOS criteria and create the binary outcome.

    Rows missing any required cohort field are reported and excluded because
    their eligibility or output record cannot be defined. Among complete rows,
    stays shorter than 24 hours are excluded. The 72-hour boundary belongs to
    class 0, exactly as specified by ``1 <= los <= 3``.
    """

    incomplete_mask = data.loc[:, REQUIRED_COLUMNS].isna().any(axis=1)
    complete_data = data.loc[~incomplete_mask].copy()

    if (complete_data["los"] < 0).any():
        invalid_count = int((complete_data["los"] < 0).sum())
        raise ValueError(f"Trovate {invalid_count} LOS negative; coorte non creata.")

    under_24h_mask = complete_data["los"] < 1.0
    cohort = complete_data.loc[~under_24h_mask, REQUIRED_COLUMNS].copy()
    if cohort.empty:
        raise ValueError("Nessun ICU stay soddisfa i criteri della coorte.")
    cohort["target"] = (cohort["los"] > 3.0).astype("int8")

    class_counts = cohort["target"].value_counts().reindex([0, 1], fill_value=0)
    summary = CohortSummary(
        original_stays=len(data),
        incomplete_stays=int(incomplete_mask.sum()),
        stays_under_24h=int(under_24h_mask.sum()),
        final_stays=len(cohort),
        unique_patients=cohort["subject_id"].nunique(),
        class_0_count=int(class_counts.loc[0]),
        class_1_count=int(class_counts.loc[1]),
    )

    expected_final = (
        summary.original_stays
        - summary.incomplete_stays
        - summary.stays_under_24h
    )
    if summary.final_stays != expected_final:
        raise RuntimeError("Il controllo interno sui conteggi della coorte è fallito.")

    return cohort.loc[:, OUTPUT_COLUMNS], summary


def print_cohort_summary(summary: CohortSummary) -> None:
    """Print the cohort flow and class balance."""

    print("\n=== RIEPILOGO DELLA COORTE ===")
    print(f"ICU stays originali:                 {summary.original_stays:,}")
    print(
        "ICU stays incomplete escluse:       "
        f"{summary.incomplete_stays:,}"
    )
    print(f"ICU stays escluse perché LOS < 24h: {summary.stays_under_24h:,}")
    print(f"ICU stays finali:                    {summary.final_stays:,}")
    print(f"Pazienti unici nella coorte:         {summary.unique_patients:,}")
    print(
        f"Classe 0 (1 <= LOS <= 3 giorni):    {summary.class_0_count:,} "
        f"({summary.class_0_pct:.2f}%)"
    )
    print(
        f"Classe 1 (LOS > 3 giorni):          {summary.class_1_count:,} "
        f"({summary.class_1_pct:.2f}%)"
    )


def compute_repeated_stay_statistics(
    cohort: pd.DataFrame,
) -> dict[str, int | float]:
    """Compute patient-level ICU-stay and hospital-admission multiplicity."""

    if cohort.empty:
        raise ValueError("Impossibile analizzare ICU stay ripetuti: coorte vuota.")

    stays_per_patient = cohort.groupby("subject_id")["stay_id"].nunique()
    admissions_per_patient = cohort.groupby("subject_id")["hadm_id"].nunique()

    patients_with_1_stay = int(stays_per_patient.eq(1).sum())
    patients_with_multiple_stays = int(stays_per_patient.gt(1).sum())
    patients_with_multiple_hadm_ids = int(admissions_per_patient.gt(1).sum())
    patient_count = len(stays_per_patient)

    if patients_with_1_stay + patients_with_multiple_stays != patient_count:
        raise RuntimeError("Il controllo interno sugli ICU stay ripetuti è fallito.")

    return {
        "patients_with_1_stay": patients_with_1_stay,
        "patients_with_multiple_stays": patients_with_multiple_stays,
        "patients_with_multiple_stays_percentage": (
            100 * patients_with_multiple_stays / patient_count
        ),
        "mean_stays_per_patient": stays_per_patient.mean(),
        "median_stays_per_patient": stays_per_patient.median(),
        "max_stays_per_patient": int(stays_per_patient.max()),
        "unique_hadm_ids": int(cohort["hadm_id"].nunique()),
        "patients_with_multiple_hadm_ids": patients_with_multiple_hadm_ids,
        "patients_with_multiple_hadm_ids_percentage": (
            100 * patients_with_multiple_hadm_ids / patient_count
        ),
    }


def print_repeated_stay_statistics(statistics: dict[str, int | float]) -> None:
    """Print the patient-level longitudinal structure of the final cohort."""

    print("\n=== ICU STAY RIPETUTI PER PAZIENTE ===")
    print(
        "Pazienti con esattamente 1 ICU stay:    "
        f"{statistics['patients_with_1_stay']:,}"
    )
    print(
        "Pazienti con più di 1 ICU stay:         "
        f"{statistics['patients_with_multiple_stays']:,} "
        f"({statistics['patients_with_multiple_stays_percentage']:.2f}%)"
    )
    print(
        "Media ICU stay per paziente:            "
        f"{statistics['mean_stays_per_patient']:.4f}"
    )
    print(
        "Mediana ICU stay per paziente:          "
        f"{statistics['median_stays_per_patient']:.4f}"
    )
    print(
        "Massimo ICU stay per singolo paziente:  "
        f"{statistics['max_stays_per_patient']:,}"
    )
    print(
        "hadm_id unici nella coorte:              "
        f"{statistics['unique_hadm_ids']:,}"
    )
    print(
        "Pazienti con più di un hadm_id:          "
        f"{statistics['patients_with_multiple_hadm_ids']:,} "
        f"({statistics['patients_with_multiple_hadm_ids_percentage']:.2f}%)"
    )


def validate_final_cohort(
    cohort: pd.DataFrame,
    summary: CohortSummary,
    raw_path: Path,
    raw_sha256_before: str,
    los_tolerance_days: float = LOS_TOLERANCE_DAYS,
) -> list[ValidationCheck]:
    """Run the requested integrity checks without changing cohort records."""

    checks: list[ValidationCheck] = []

    raw_sha256_after = compute_file_sha256(raw_path)
    checks.append(
        ValidationCheck(
            "raw_file_unchanged",
            raw_sha256_after == raw_sha256_before,
            f"SHA-256: {raw_sha256_after}",
        )
    )

    duplicate_stay_mask = cohort["stay_id"].duplicated(keep=False)
    duplicate_stay_rows = int(duplicate_stay_mask.sum())
    checks.append(
        ValidationCheck(
            "unique_stay_id",
            duplicate_stay_rows == 0,
            f"righe con stay_id duplicato: {duplicate_stay_rows}",
        )
    )

    missing_counts = cohort.loc[:, OUTPUT_COLUMNS].isna().sum()
    total_missing = int(missing_counts.sum())
    missing_details = ", ".join(
        f"{column}={int(count)}" for column, count in missing_counts.items()
    )
    checks.append(
        ValidationCheck(
            "no_missing_required_fields",
            total_missing == 0,
            missing_details,
        )
    )

    invalid_los_mask = cohort["los"].isna() | cohort["los"].lt(1.0)
    invalid_los_count = int(invalid_los_mask.sum())
    checks.append(
        ValidationCheck(
            "los_at_least_1_day",
            invalid_los_count == 0,
            f"record non conformi: {invalid_los_count}",
        )
    )

    target_for_comparison = cohort["target"].fillna(-1)
    class_0_mask = cohort["los"].between(1.0, 3.0, inclusive="both")
    class_0_mismatches = int(
        (class_0_mask & target_for_comparison.ne(0)).sum()
    )
    checks.append(
        ValidationCheck(
            "target_0_for_los_1_to_3",
            class_0_mismatches == 0,
            f"record non conformi: {class_0_mismatches}",
        )
    )

    class_1_mask = cohort["los"].gt(3.0)
    class_1_mismatches = int(
        (class_1_mask & target_for_comparison.ne(1)).sum()
    )
    checks.append(
        ValidationCheck(
            "target_1_for_los_above_3",
            class_1_mismatches == 0,
            f"record non conformi: {class_1_mismatches}",
        )
    )

    invalid_target_count = int((~cohort["target"].isin([0, 1])).sum())
    checks.append(
        ValidationCheck(
            "binary_target_only",
            invalid_target_count == 0,
            f"record con target non binario: {invalid_target_count}",
        )
    )

    expected_final_stays = (
        summary.original_stays
        - summary.incomplete_stays
        - summary.stays_under_24h
    )
    row_count_is_consistent = (
        len(cohort) == summary.final_stays == expected_final_stays
    )
    checks.append(
        ValidationCheck(
            "final_row_count_consistent",
            row_count_is_consistent,
            (
                f"osservate={len(cohort)}, summary={summary.final_stays}, "
                f"attese={expected_final_stays}"
            ),
        )
    )

    invalid_time_order_mask = (
        cohort["intime"].isna()
        | cohort["outtime"].isna()
        | cohort["intime"].ge(cohort["outtime"])
    )
    invalid_time_order_count = int(invalid_time_order_mask.sum())
    checks.append(
        ValidationCheck(
            "intime_before_outtime",
            invalid_time_order_count == 0,
            f"record non conformi: {invalid_time_order_count}",
        )
    )

    derived_los = (
        (cohort["outtime"] - cohort["intime"]).dt.total_seconds() / 86_400
    )
    los_absolute_difference = cohort["los"].sub(derived_los).abs()
    los_mismatch_mask = (
        los_absolute_difference.isna()
        | los_absolute_difference.gt(los_tolerance_days)
    )
    los_mismatch_count = int(los_mismatch_mask.sum())
    max_los_difference = float(los_absolute_difference.max())
    checks.append(
        ValidationCheck(
            "los_matches_time_difference",
            los_mismatch_count == 0,
            (
                f"record oltre tolleranza: {los_mismatch_count}; "
                f"tolleranza={los_tolerance_days:.1e} giorni; "
                f"scarto massimo={max_los_difference:.3e} giorni"
            ),
        )
    )

    if los_mismatch_count:
        mismatch_records = cohort.loc[
            los_mismatch_mask,
            ["subject_id", "hadm_id", "stay_id", "intime", "outtime", "los"],
        ].copy()
        mismatch_records["derived_los"] = derived_los.loc[los_mismatch_mask]
        mismatch_records["absolute_difference_days"] = los_absolute_difference.loc[
            los_mismatch_mask
        ]
        print("\nRecord con LOS non coerente (nessuna riga è stata modificata):")
        print(mismatch_records.to_string(index=False))
        print(
            "La LOS dichiarata differisce dalla durata outtime-intime oltre la "
            "tolleranza; è richiesta una verifica prima di modificare i dati."
        )

    return checks


def print_validation_report(checks: Sequence[ValidationCheck]) -> None:
    """Print PASS/FAIL for every final validation and stop on failures."""

    print("\n=== VALIDAZIONE FINALE DELLA COORTE ===")
    for check in checks:
        status = "PASS" if check.passed else "FAIL"
        print(f"[{status}] {check.name}: {check.details}")

    failed_checks = [check.name for check in checks if not check.passed]
    if failed_checks:
        raise RuntimeError(
            "Validazione finale fallita: " + ", ".join(failed_checks)
        )


def plot_los_distribution(data: pd.DataFrame, output_path: Path) -> None:
    """Save a readable LOS histogram with cohort thresholds marked.

    The x axis stops at the 99th percentile so that the 1- and 3-day cut-offs
    remain visible despite the long right tail. Omitted tail observations are
    explicitly reported inside the figure; their values remain in all printed
    statistics and in the cohort output.
    """

    los = data["los"].dropna()
    upper_limit = float(los.quantile(0.99))
    displayed_los = los.loc[los <= upper_limit]
    tail_count = len(los) - len(displayed_los)

    figure, axis = plt.subplots(figsize=(9, 5.5))
    axis.hist(
        displayed_los,
        bins=60,
        color="#2878B5",
        edgecolor="white",
        linewidth=0.4,
    )
    axis.axvline(1, color="#D95319", linestyle="--", label="24 ore (1 giorno)")
    axis.axvline(3, color="#2A9D8F", linestyle="--", label="72 ore (3 giorni)")
    axis.set_title("Distribuzione della length of stay in ICU (fino al 99° percentile)")
    axis.set_xlabel("LOS (giorni)")
    axis.set_ylabel("Numero di ICU stays")
    axis.text(
        0.99,
        0.78,
        f"Coda oltre {upper_limit:.2f} giorni: {tail_count:,} stays",
        transform=axis.transAxes,
        ha="right",
        va="top",
        fontsize=9,
    )
    axis.legend()
    axis.grid(axis="y", alpha=0.2)
    figure.tight_layout()
    figure.savefig(output_path, dpi=160)
    plt.close(figure)


def plot_target_distribution(cohort: pd.DataFrame, output_path: Path) -> None:
    """Save target class counts and percentages as a bar chart."""

    counts = cohort["target"].value_counts().reindex([0, 1], fill_value=0)
    percentages = 100 * counts / len(cohort)

    figure, axis = plt.subplots(figsize=(7, 5.5))
    bars = axis.bar(
        ["0: 1–3 giorni", "1: >3 giorni"],
        counts.values,
        color=["#4C78A8", "#F58518"],
    )
    axis.bar_label(
        bars,
        labels=[
            f"{count:,}\n({percentage:.2f}%)"
            for count, percentage in zip(counts, percentages)
        ],
        padding=4,
    )
    axis.set_title("Distribuzione del target")
    axis.set_xlabel("Classe")
    axis.set_ylabel("Numero di ICU stays")
    axis.set_ylim(0, max(counts) * 1.15)
    axis.grid(axis="y", alpha=0.2)
    figure.tight_layout()
    figure.savefig(output_path, dpi=160)
    plt.close(figure)


def save_cohort(cohort: pd.DataFrame, output_path: Path) -> None:
    """Save the selected fields as a reproducible gzip-compressed CSV."""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    cohort.to_csv(
        output_path,
        index=False,
        date_format="%Y-%m-%d %H:%M:%S",
        compression={"method": "gzip", "compresslevel": 6, "mtime": 0},
    )


def save_cohort_summary(
    cohort: pd.DataFrame,
    summary: CohortSummary,
    repeated_stay_statistics: dict[str, int | float],
    output_path: Path,
) -> pd.DataFrame:
    """Save cohort, LOS, and patient-level longitudinal statistics."""

    los = cohort["los"]
    summary_data = pd.DataFrame(
        [
            {
                "original_stays": summary.original_stays,
                "incomplete_stays": summary.incomplete_stays,
                "excluded_under_24h": summary.stays_under_24h,
                "final_stays": summary.final_stays,
                "unique_patients": summary.unique_patients,
                "class_0_count": summary.class_0_count,
                "class_0_percentage": summary.class_0_pct,
                "class_1_count": summary.class_1_count,
                "class_1_percentage": summary.class_1_pct,
                "los_mean": los.mean(),
                "los_median": los.median(),
                "los_q1": los.quantile(0.25),
                "los_q3": los.quantile(0.75),
                "los_p90": los.quantile(0.90),
                "los_p95": los.quantile(0.95),
                "los_p99": los.quantile(0.99),
                "los_min": los.min(),
                "los_max": los.max(),
                **repeated_stay_statistics,
            }
        ]
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    summary_data.to_csv(output_path, index=False, float_format="%.6f")
    return summary_data


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line paths while preserving sensible project defaults."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--figures-dir", type=Path, default=DEFAULT_FIGURES_DIR)
    parser.add_argument(
        "--summary-output",
        type=Path,
        default=DEFAULT_SUMMARY_OUTPUT,
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> None:
    """Run the complete, cohort-only workflow."""

    args = parse_args(argv)
    if args.input.resolve() == args.output.resolve():
        raise ValueError("Input raw e output della coorte devono essere distinti.")

    raw_sha256_before = compute_file_sha256(args.input)
    data = load_icustays(args.input)
    print_dataset_inspection(data)
    describe_los(data, "dataset originale")

    cohort, summary = build_cohort(data)
    print_cohort_summary(summary)
    describe_los(cohort, "coorte finale")
    repeated_stay_statistics = compute_repeated_stay_statistics(cohort)
    print_repeated_stay_statistics(repeated_stay_statistics)

    args.figures_dir.mkdir(parents=True, exist_ok=True)
    los_figure = args.figures_dir / "los_distribution.png"
    target_figure = args.figures_dir / "target_distribution.png"
    plot_los_distribution(data, los_figure)
    plot_target_distribution(cohort, target_figure)
    save_cohort(cohort, args.output)
    save_cohort_summary(
        cohort,
        summary,
        repeated_stay_statistics,
        args.summary_output,
    )
    persisted_cohort = load_final_cohort(args.output)
    validation_checks = validate_final_cohort(
        persisted_cohort,
        summary,
        args.input,
        raw_sha256_before,
    )

    print("\n=== FILE GENERATI ===")
    print(f"Coorte: {args.output}")
    print(f"Riepilogo coorte: {args.summary_output}")
    print(f"Grafico LOS: {los_figure}")
    print(f"Grafico classi: {target_figure}")
    print_validation_report(validation_checks)
    print("\nFase cohort definition conclusa.")


if __name__ == "__main__":
    main()
