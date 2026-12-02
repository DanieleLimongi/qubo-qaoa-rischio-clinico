"""Tabella che collega ogni codice di MIMIC-IV alle colonne candidate del dataset preparato.

Una riga per colonna: nome della colonna, etichetta, tabella di MIMIC-IV, codice (itemid), forma della colonna
(minimo, media o massimo nelle prime 24 ore, indicatrice di un valore testuale, indicatrice del contesto, eta',
sesso) e valore indicato. Codici e tabelle vengono da reports/regola3_classificazione.csv, le etichette da
descrizione.json; non servono dati dei pazienti.

Dalla radice del progetto:
    python pacchetto/mappa_codici.py data/processed/preparato/descrizione.json mappa_codici_colonne.csv
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import pandas as pd

REGOLE = Path("reports/regola3_classificazione.csv")
FORME = {"min": "minimo nelle prime 24 ore", "mean": "media nelle prime 24 ore", "max": "massimo nelle prime 24 ore"}
CONTESTO = {"first_careunit": "icustays", "admission_type": "admissions", "admission_location": "admissions"}


def mappa(descrizione: Path) -> pd.DataFrame:
    etichette = json.loads(descrizione.read_text())["etichette"]
    codici = pd.read_csv(REGOLE).set_index("itemid")
    righe = []
    for colonna, etichetta in etichette.items():
        riga = dict(colonna=colonna, etichetta=etichetta, tabella="", codice="", forma="", valore="")
        if m := re.fullmatch(r"(min|mean|max)_(\d+)", colonna):
            codice = int(m.group(2))
            riga |= dict(tabella=codici.at[codice, "source_table"], codice=codice, forma=FORME[m.group(1)])
        elif m := re.fullmatch(r"txt_(\d+)=(.*)", colonna, flags=re.S):
            codice = int(m.group(1))
            riga |= dict(tabella=codici.at[codice, "source_table"], codice=codice,
                         forma="indicatrice del valore testuale nelle prime 24 ore", valore=m.group(2))
        elif m := re.fullmatch(r"(first_careunit|admission_type|admission_location)=(.*)", colonna, flags=re.S):
            riga |= dict(tabella=CONTESTO[m.group(1)], forma=f"indicatrice di {m.group(1)}", valore=m.group(2))
        elif colonna == "age":
            riga |= dict(tabella="patients, admissions", forma="eta' al ricovero (anchor_age piu' gli anni fino al "
                                                               "ricovero, al massimo 91)")
        elif colonna == "gender_m":
            riga |= dict(tabella="patients", forma="indicatrice di gender", valore="M")
        else:
            raise ValueError(f"colonna senza regola: {colonna}")
        righe.append(riga)
    return pd.DataFrame(righe)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("descrizione", type=Path)
    ap.add_argument("uscita", type=Path)
    a = ap.parse_args()
    t = mappa(a.descrizione)
    t.to_csv(a.uscita, index=False)
    print(f"{a.uscita}: {len(t)} colonne, {t.codice.replace('', pd.NA).nunique()} codici "
          f"({', '.join(f'{k} {v}' for k, v in t.tabella.value_counts().items())})")
