"""Compone il pacchetto di riproducibilita' in pacchetto/pacchetto_riproducibilita/ e lo comprime in
pacchetto/pacchetto_riproducibilita.zip.

Copia i file elencati qui sotto con gli stessi percorsi del progetto, cosi' che i programmi funzionino senza modifiche,
e genera la tabella dei codici, la calibrazione di ibm_fez e l'elenco delle librerie. Non copia
dati di MIMIC-IV ne' dati derivati a livello di permanenza, ne' le cartelle di archivio o di prova: alla fine
controlla che nel pacchetto non ci siano file di dati veri, numeri che somigliano agli identificativi di MIMIC-IV
(permanenze, ricoveri, pazienti) o percorsi personali.

Dalla radice del progetto:
    .venv/bin/python pacchetto/costruisci.py
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pandas as pd

RADICE = Path(__file__).resolve().parents[1]
USCITA = RADICE / "pacchetto" / "pacchetto_riproducibilita"
SPLIT = RADICE / "data/processed/split_v4.csv"                # solo per il controllo degli identificativi
ESPERIMENTI = "reports/esperimenti_tesi"

FILE = [
    "sql/05_mortalita_coorte.sql", "sql/10_chart_staging_24h.sql", "sql/11_lab_staging_24h.sql", "sql/12_treatment_output_24h.sql",
    "sql/13_assemble_features.sql", "sql/14_validate_features.sql", "sql/15_categorical_staging_24h.sql",
    "sql/16_categorical_vocab_check.sql", "sql/17_categorical_assemble_24h.sql", "sql/run_all.sql",
    "sql/44_copertura_sviluppo_storetime.sql", "sql/45_candidati_storetime.sql", "sql/46_testuali_storetime.sql",
    "sql/47_censimento_storetime.sql",   # la 48c contiene gli stay_id di sviluppo: c'e' solo il suo generatore
    "src/build_cohort.py", "src/build_feature_spec.py", "src/build_categorical_spec.py",
    "src/apply_composite_target.py", "src/build_modelling_dataset.py", "src/evaluate_baseline.py",
    "src/build_lasso_sql.py", "src/lasso_pool.py", "src/prepara_dataset.py",
    "src/qubo.py", "src/qubo_matrici.py", "src/qubo_risolutori.py",   # codice di ottobre, confronto di servizi/qubo/verifica.py
    "reports/regola3_classificazione.csv", "reports/feature_spec.csv", "reports/feature_spec_itemids.csv",
    "reports/categorical_spec.csv",
    f"{ESPERIMENTI}/regia.py", f"{ESPERIMENTI}/regia.sh", f"{ESPERIMENTI}/fase6/test_finale.py",
    f"{ESPERIMENTI}/fase6/test_finale.json", f"{ESPERIMENTI}/fase6/test_finale.txt", f"{ESPERIMENTI}/fase6/test_finale.log",
    "data/esecuzioni_storetime/registro.jsonl", "data/esecuzioni_storetime/tarature.jsonl",
    "pacchetto/mappa_codici.py", "pacchetto/costruisci.py",        # nessun dato di esempio nel pacchetto
    "verifica_risultati.py", "test/test_qubo_qaoa.py",              # verifiche che girano senza dati
] + [f"reports/campagne/{m}.py" for m in (
    "analisi_campagne", "c2c3_schema", "c3_fez", "campagne_20261113", "due_angoli", "intensita_errori", "mixer_xy",
    "rilancio_20261112", "strati_lambda_fez", "taratura_lambda_auto", "taratura_lambda_errori")]
CARTELLE = ["servizi", f"{ESPERIMENTI}/log", f"{ESPERIMENTI}/fase5", "reports/revisione_20261126"]
ESCLUSI = re.compile(r"(__pycache__|/_archivio/|/archivio/|\.pyc$)")
SOSPETTI = re.compile(r"(?<![\d.])[123]\d{7}(?![\d.])")   # numeri come stay_id, hadm_id e subject_id di MIMIC-IV
DATA = re.compile(r"202[4-7](0[1-9]|1[0-2])(0[1-9]|[12]\d|3[01])")  # date nei nomi dei file, per esempio 20261126


def copia(rel: str) -> None:
    dove = USCITA / rel
    dove.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(RADICE / rel, dove)


def main() -> None:
    if USCITA.exists():
        shutil.rmtree(USCITA)
    for rel in FILE:
        copia(rel)
    for cartella in CARTELLE:
        for f in sorted((RADICE / cartella).rglob("*")):
            rel = f.relative_to(RADICE).as_posix()
            if f.is_file() and not ESCLUSI.search("/" + rel):
                copia(rel)
    for f in sorted((RADICE / ESPERIMENTI).glob("*")):              # risultati aggregati e riassunti
        if f.is_file() and f.suffix in (".json", ".txt"):
            copia(f.relative_to(RADICE).as_posix())
    shutil.copy2(RADICE / "pacchetto/README.md", USCITA / "README.md")
    shutil.copy2(RADICE / "pacchetto/LICENSE", USCITA / "LICENSE")
    (USCITA / ".github/workflows").mkdir(parents=True)                # verifiche su GitHub a ogni modifica
    shutil.copy2(RADICE / "pacchetto/verifica.yml", USCITA / ".github/workflows/verifica.yml")
    shutil.copy2(RADICE / "pacchetto/gitignore", USCITA / ".gitignore")
    for nome in ("avvia.sh", "ferma.sh"):                          # avvio e arresto in un comando dalla radice
        shutil.copy2(RADICE / "pacchetto" / nome, USCITA / nome)
        (USCITA / nome).chmod(0o755)

    py = RADICE / ".venv/bin/python"
    subprocess.run([py, "pacchetto/mappa_codici.py", "data/processed/preparato/descrizione.json",
                    USCITA / "mappa_codici_colonne.csv"], cwd=RADICE, check=True)
    import qiskit_ibm_runtime
    fez = Path(qiskit_ibm_runtime.__file__).parent / "fake_provider/backends/fez"
    licenza = next(Path(qiskit_ibm_runtime.__file__).parent.parent.glob("qiskit_ibm_runtime-*.dist-info/licenses/LICENSE.txt"))
    (USCITA / "calibrazione_ibm_fez").mkdir()
    for f in (fez / "conf_fez.json", fez / "props_fez.json", licenza):
        shutil.copy2(f, USCITA / "calibrazione_ibm_fez" / f.name)
    versione = subprocess.run([py, "--version"], capture_output=True, text=True, check=True).stdout.strip()
    librerie = subprocess.run([py, "-m", "pip", "freeze"], capture_output=True, text=True, check=True).stdout
    (USCITA / "requisiti").mkdir()
    (USCITA / "requisiti/ambiente.txt").write_text(f"# {versione}\n{librerie}")

    # controlli: niente dati veri, niente uscite del test, niente archivi, niente identificativi di MIMIC-IV
    tutti = [f for f in USCITA.rglob("*") if f.is_file()]
    vietati = [f for f in tutti if re.search(r"(data/raw|data/processed|archivio|/prova/)",
                                              f.relative_to(USCITA).as_posix())]
    vietati += [f for f in tutti if f.suffix in (".parquet", ".csv.gz")]
    if vietati:
        sys.exit(f"file che non devono stare nel pacchetto: {vietati}")
    # identificativi: in OGNI file (anche .sql, .py, .sh), nessun numero che coincide con uno stay_id o subject_id
    # della coorte (confronto con data/processed/split_v4.csv, che resta locale) e, fuori dalla calibrazione di
    # IBM, nessun numero che gli somiglia, date escluse. Il numero trovato non si stampa.
    reali = set()
    if SPLIT.exists():
        s = pd.read_csv(SPLIT, usecols=["stay_id", "subject_id"])
        reali = set(s.stay_id.astype(str)) | set(s.subject_id.astype(str))
    for f in tutti:
        if f.suffix in (".parquet", ".png", ".pdf", ".zip"):
            continue
        numeri = SOSPETTI.findall(f.read_text(errors="ignore"))
        if set(numeri) & reali:
            sys.exit(f"{f.relative_to(USCITA)}: contiene {len(set(numeri) & reali)} identificativi reali di MIMIC-IV")
        simili = [x for x in numeri if not DATA.fullmatch(x)]
        if simili and "calibrazione" not in f.parts[-2]:
            sys.exit(f"{f.relative_to(USCITA)}: {len(simili)} numeri simili a identificativi di MIMIC-IV")
    if not reali:
        print("attenzione: split_v4.csv assente, confronto con gli identificativi reali non eseguito")
    for f in tutti:                                              # nessun percorso personale nel codice
        if (f.suffix in (".py", ".sh", ".sql", ".md", ".txt", ".yml", ".js", ".json") and "calibrazione" not in f.parts[-2]
                and f.name != "costruisci.py"):                  # questo file contiene il controllo stesso
            if re.search(r"/home/|/mnt/c/Users/|icloud", f.read_text(errors="ignore")):
                sys.exit(f"{f.relative_to(USCITA)}: contiene un percorso personale")

    zip_ = USCITA.with_suffix(".zip")
    zip_.unlink(missing_ok=True)
    with zipfile.ZipFile(zip_, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(tutti):
            z.write(f, Path(USCITA.name) / f.relative_to(USCITA))
    print(f"{USCITA.relative_to(RADICE)}: {len(tutti)} file, "
          f"{sum(f.stat().st_size for f in tutti) / 2 ** 20:.1f} MB; {zip_.relative_to(RADICE)} "
          f"{zip_.stat().st_size / 2 ** 20:.1f} MB")


if __name__ == "__main__":
    os.chdir(RADICE)
    main()
