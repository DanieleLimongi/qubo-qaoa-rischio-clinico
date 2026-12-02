"""Punto 02, controllo piu' pulito (26/11/2026): regola 2 decisa dal solo censimento di sviluppo.

Legge l'uscita di sql/48_censimento_sviluppo_storetime.sql (conteggi per codice calcolati in BigQuery sulle sole
59.417 permanenze di sviluppo, con storetime) e applica la regola 2 (copertura >= 80%) a TUTTI i codici, senza alcun
conteggio dell'intera coorte. Confronta l'elenco con quello usato nella pipeline
(reports/revisione_20261125/copertura_storetime_sviluppo.csv, colonna resta: 133 codici). Scrive solo aggregati.
    .venv/bin/python reports/revisione_20261126/censimento_sviluppo.py [percorso del CSV]
"""
import math
import sys
from pathlib import Path

import pandas as pd

R = Path(__file__).resolve().parents[2]
CSV = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "censimento_sviluppo_storetime.csv"

q = pd.read_csv(CSV)
n_dev = int(q.loc[q.tabella == "coorte", "n_charttime"].iloc[0])
assert n_dev == 59417, n_dev
soglia = math.ceil(0.8 * n_dev)
q = q[q.tabella != "coorte"].copy()
q["itemid"] = q.itemid.astype(int)
assert q.itemid.is_unique, "codice ripetuto in piu' tabelle"
q = q.set_index("itemid")
assert (q.n_storetime <= q.n_charttime).all() and (q.num_storetime <= q.n_storetime).all()

usati = pd.read_csv(R / "reports/revisione_20261125/copertura_storetime_sviluppo.csv").set_index("itemid")
print(f"censimento di sviluppo: {n_dev} permanenze, {len(q)} codici nella finestra; soglia {soglia} permanenze (80%)")


def conteggio(it, tipo):
    """Come la regola 2: numerici con almeno un valore numerico, testuali con almeno una riga."""
    if it not in q.index:
        return 0
    return int(q.loc[it, "num_storetime" if tipo == "numerico" else "n_storetime"])


# controllo: per i 136 codici i conteggi coincidono con quelli della query 44 (stessa regola, altra query)
uguali = sum(conteggio(it, r.tipo) == int(r.dev_storetime) for it, r in usati.iterrows())
print(f"controllo: conteggi uguali alla query 44 per {uguali} codici su {len(usati)}")
for it, r in usati.iterrows():
    if conteggio(it, r.tipo) != int(r.dev_storetime):
        print(f"  {it} {r.label}: query 48 {conteggio(it, r.tipo)}, query 44 {int(r.dev_storetime)}")

# regola 2 sul solo sviluppo, per tutti i codici
nuovo_usati = {it for it, r in usati.iterrows() if conteggio(it, r.tipo) >= soglia}
altri = q[~q.index.isin(usati.index)]
# come la pipeline (src/build_categorical_spec.py): un codice con valori numerici sta nel ramo numerico e si conta con
# i valori numerici; il ramo testuale e' fatto dai soli codici senza alcun valore numerico
passano_numerici = set(altri.index[altri.num_storetime >= soglia])
passano_testuali = set(altri.index[(altri.num_storetime == 0) & (altri.n_storetime >= soglia)])
misti = altri[(altri.n_storetime >= soglia) & (altri.num_storetime > 0) & (altri.num_storetime < soglia)]
for it, r in misti.iterrows():
    print(f"codice misto {it}: righe {int(r.n_storetime)} ({100 * r.n_storetime / n_dev:.2f}%), con valore numerico "
          f"{int(r.num_storetime)} ({100 * r.num_storetime / n_dev:.2f}%): ramo numerico, sotto la soglia, escluso come prima")
dubbi = set()
elenco = nuovo_usati | passano_numerici | passano_testuali
vecchio = set(usati.index[usati.resta])
print(f"\nregola 2 dal solo censimento di sviluppo: {len(elenco)} codici; elenco usato nella pipeline: {len(vecchio)}")
print(f"codici nuovi che passerebbero la soglia: {len(elenco - vecchio)}; codici usati che non la passerebbero: "
      f"{len(vecchio - elenco)}; codici misti (numerici sotto soglia): {len(misti)}")
for it in sorted(elenco ^ vecchio | dubbi):
    r = q.loc[it] if it in q.index else None
    print(f"  {it}: righe {int(r.n_storetime) if r is not None else 0}, numerici {int(r.num_storetime) if r is not None else 0}")
testuali_num = [it for it, r in usati.iterrows() if r.tipo == "testuale" and it in q.index and q.loc[it, "num_storetime"] > 0]
print(f"testuali con valori numerici nello sviluppo: {len(testuali_num)}")
vicini = q[(q.n_storetime >= 0.75 * n_dev) & (q.n_storetime < soglia)].sort_values("n_storetime", ascending=False)
print("\ncodici piu' vicini alla soglia senza superarla (sviluppo, storetime, righe qualunque):")
for it, r in vicini.head(8).iterrows():
    print(f"  {it} {r.tabella:12s} {100 * r.n_storetime / n_dev:.2f}%")
print(f"\nCODICI CHE CAMBIANO DECISIONE: {len(elenco ^ vecchio) + len(dubbi)}")
