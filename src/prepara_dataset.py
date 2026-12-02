"""Preparazione del dataset per la pipeline a microservizi (caso di studio MIMIC-IV).

Nell'architettura (capitolo 5) la preparazione sta fuori dai microservizi ed e'
a carico di chi usa la pipeline: si esegue una volta e consegna una tabella
pulita, divisa in sviluppo e test. Le trasformazioni sono quelle di
lasso_pool.py (regole 1-8, variante primaria): vocabolari dei campi testuali,
mediane per i valori mancanti, medie e deviazioni standard, tutte stimate sul
solo sviluppo e applicate immutate al test.

Le righe di sviluppo vengono prima, nello stesso ordine di lasso_pool.py: cosi'
anche i nomi delle colonne testuali (la prima forma trovata di ogni valore)
restano gli stessi, e la matrice di sviluppo e' identica a quella usata finora.
Con --controllo lo script lo verifica ricostruendola come lasso_pool.py.

Uscita in data/processed/preparato/ (dati dei pazienti: non va su GitHub):
  sviluppo.parquet, test.parquet   una riga per permanenza (indice stay_id), le
                                   334 colonne candidate, target e subject_id
  descrizione.json                 colonna dell'esito, colonna dei gruppi ed
                                   etichette leggibili delle colonne

    .venv/bin/python src/prepara_dataset.py --controllo
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from lasso_pool import (CANDIDATI, DATASET_V5, REGOLA3, SPLIT, Prep, label_of, labels,  # noqa: E402
                        leggi_testuali, load, variant_spec)

OUT = Path("data/processed/preparato")
ESITO, GRUPPO = "target", "subject_id"


def carica_tutto() -> pd.DataFrame:
    """Come lasso_pool.load, ma con anche il test: prima lo sviluppo, poi il
    test, ciascuno in ordine di stay_id."""
    split = pd.read_csv(SPLIT)[["stay_id", "set"]]
    base = pd.read_csv(DATASET_V5, usecols=["stay_id", GRUPPO, ESITO])
    cand = pd.read_csv(CANDIDATI)
    txt = leggi_testuali()                 # "None", "N/A"... restano testo: mancante e' solo la cella vuota
    d = base.merge(split, on="stay_id").merge(cand, on="stay_id").merge(txt, on="stay_id")
    assert len(d) == len(base), "righe perse nell'unione dei file"
    d["test"] = d.set == "test"
    return d.sort_values(["test", "stay_id"]).reset_index(drop=True)


def controlla(sviluppo: pd.DataFrame, nomi: list[str]) -> None:
    """La matrice di sviluppo deve essere identica a quella di lasso_pool.py."""
    d, meta = load(CANDIDATI)
    X, nomi_orig = Prep(d, variant_spec("primaria", d, meta["r3"])).fit_transform(np.arange(len(d)))
    assert nomi == nomi_orig, "nomi delle colonne diversi da lasso_pool.py"
    assert (sviluppo.index.values == d.stay_id.values).all(), "ordine delle righe diverso"
    assert np.array_equal(sviluppo[nomi].to_numpy(), X), "valori diversi da lasso_pool.py"
    print("controllo: sviluppo identico a lasso_pool.py (stesse righe, colonne e valori)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--controllo", action="store_true",
                    help="verifica che lo sviluppo coincida con lasso_pool.py")
    args = ap.parse_args()
    t0 = time.time()

    d = carica_tutto()
    r3 = pd.read_csv(REGOLA3)
    sv = np.flatnonzero(~d.test.values)
    te = np.flatnonzero(d.test.values)
    assert (sv == np.arange(len(sv))).all(), "lo sviluppo deve stare in testa"

    # Ogni quantita' stimata dai dati (vocabolari, mediane, medie, deviazioni
    # standard) viene dalle sole righe di sviluppo.
    X, nomi = Prep(d, variant_spec("primaria", d, r3)).fit_transform(sv)
    tab = pd.DataFrame(X, columns=nomi, index=pd.Index(d.stay_id.values, name="stay_id"))
    tab[ESITO] = d[ESITO].values.astype(int)
    tab[GRUPPO] = d[GRUPPO].values
    sviluppo, test = tab.iloc[sv], tab.iloc[te]

    assert not tab[nomi].isna().any().any(), "valori mancanti dopo la preparazione"
    assert not set(sviluppo[GRUPPO]) & set(test[GRUPPO]), "pazienti in entrambi gli insiemi"
    assert np.allclose(sviluppo[nomi].mean(), 0, atol=1e-9), "sviluppo non centrato"
    assert np.allclose(sviluppo[nomi].std(ddof=0), 1), "sviluppo non standardizzato"

    OUT.mkdir(parents=True, exist_ok=True)
    sviluppo.to_parquet(OUT / "sviluppo.parquet")
    test.to_parquet(OUT / "test.parquet")
    lab = labels(r3)
    descrizione = dict(colonna_esito=ESITO, colonna_gruppo=GRUPPO, colonne_candidate=len(nomi),
                       righe_sviluppo=len(sviluppo), righe_test=len(test),
                       etichette={n: label_of(n, lab) for n in nomi})
    (OUT / "descrizione.json").write_text(json.dumps(descrizione, ensure_ascii=False, indent=1))

    for nome, t in (("sviluppo", sviluppo), ("test", test)):
        print(f"{nome}: {len(t):,} permanenze, {t[GRUPPO].nunique():,} pazienti, "
              f"{len(nomi)} colonne candidate, prevalenza {t[ESITO].mean():.1%}")
    print(f"scritto in {OUT}/ · {time.time() - t0:.0f} s")
    if args.controllo:
        controlla(sviluppo, nomi)


if __name__ == "__main__":
    main()
