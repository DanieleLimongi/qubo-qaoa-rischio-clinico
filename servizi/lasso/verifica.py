"""Verifica del microservizio LASSO sui dati del caso di studio.

1. Griglia: in ogni punto di una griglia di 161 valori di C fra 1e-5 e 10^-2,5 che conserva esattamente n
   variabili (n = 5, 10, 12), le variabili sono quelle della bisezione. Se nessun punto ne conserva esattamente n,
   la griglia si infittisce fra i due punti vicini, con 41 valori.
2. Variabili nello stesso ordine, valore di C, passi della bisezione e coefficienti sono quelli dei risultati della
   tesi (reports/esperimenti_tesi/lasso_n*.json): con il seme del risolutore fissato il calcolo si ripete uguale.
3. Gli insiemi devono essere annidati: le 5 dentro le 10, le 10 dentro le 12.
4. Con --url, il servizio in esecuzione deve restituire le stesse variabili, nello stesso ordine, con gli stessi
   coefficienti, lo stesso C e gli stessi passi, sul dataset preparato caricato nel servizio Dati con il nome
   indicato da --dataset (predefinito mimic).

Dalla radice del progetto:
    .venv/bin/python servizi/lasso/verifica.py
    .venv/bin/python servizi/lasso/verifica.py --url http://localhost:8001
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd
from joblib import Parallel, delayed

sys.path.insert(0, str(Path(__file__).resolve().parent))
from selezione import SOGLIA, seleziona, stima  # noqa: E402

DATI = Path("data/processed/preparato")
ESPERIMENTI = Path("reports/esperimenti_tesi")
GRIGLIA = np.logspace(-5, -2.5, 161)
FITTA = 41
DIMENSIONI = (5, 10, 12)
FILI = min(8, os.cpu_count() or 1)


def chiedi(url: str, richiesta: dict) -> dict:
    corpo = json.dumps(richiesta).encode()
    req = urllib.request.Request(f"{url}/seleziona", data=corpo,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=600) as risposta:
        return json.loads(risposta.read())


def insiemi(X: np.ndarray, y: np.ndarray, valori: np.ndarray) -> list[frozenset]:
    coef = Parallel(n_jobs=FILI)(delayed(stima)(X, y, C) for C in valori)
    return [frozenset(np.flatnonzero(np.abs(c) > SOGLIA).tolist()) for c in coef]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="indirizzo del servizio, per esempio http://localhost:8001")
    ap.add_argument("--dataset", default="mimic", help="nome del dataset preparato nel servizio Dati")
    args = ap.parse_args()

    desc = json.loads((DATI / "descrizione.json").read_text())
    esito, gruppo = desc["colonna_esito"], desc["colonna_gruppo"]
    d = pd.read_parquet(DATI / "sviluppo.parquet")
    candidate = [c for c in d.columns if c not in (esito, gruppo)]          # come il servizio
    X = np.ascontiguousarray(d[candidate].to_numpy(dtype=float))
    valori = np.sort(d[esito].unique())
    y = (d[esito].to_numpy() == valori[1]).astype(int)
    etichetta = desc["etichette"]
    print(f"{len(d):,} permanenze, {len(candidate)} colonne candidate\n")

    t0 = time.time()
    griglia = insiemi(X, y, GRIGLIA)
    print(f"griglia di {len(GRIGLIA)} valori di C: da {len(griglia[0])} a {len(griglia[-1])} variabili, "
          f"{time.time() - t0:.0f} s\n")

    scelte, tutto_ok = {}, True
    for n in DIMENSIONI:
        t0 = time.time()
        r = seleziona(X, y, n)
        nomi = [candidate[j] for j in r["indici"]]
        scelte[n] = nomi
        bisezione = set(r["indici"].tolist())
        print(f"n = {n}: C = {r['C']:.6e} in {r['passi']} passi, esatto {r['esatto']}, {time.time() - t0:.0f} s")

        punti = [i for i, s in enumerate(griglia) if len(s) == n]
        if punti:
            come_griglia = all(griglia[i] == bisezione for i in punti)
            print(f"   griglia: {n} variabili nei punti {punti} (C da {GRIGLIA[punti[0]]:.3e} a "
                  f"{GRIGLIA[punti[-1]]:.3e}): stesse variabili {'SI' if come_griglia else 'NO'}")
        else:
            i = max(j for j in range(len(griglia) - 1) if len(griglia[j]) < n < len(griglia[j + 1]))
            fitta = np.logspace(np.log10(GRIGLIA[i]), np.log10(GRIGLIA[i + 1]), FITTA)
            sotto = insiemi(X, y, fitta)
            esatti = [j for j, s in enumerate(sotto) if len(s) == n]
            come_griglia = bool(esatti) and all(sotto[j] == bisezione for j in esatti)
            print(f"   griglia: nessun punto con esattamente {n} variabili ({len(griglia[i])} con C = {GRIGLIA[i]:.3e}, "
                  f"{len(griglia[i + 1])} con C = {GRIGLIA[i + 1]:.3e}); infittita con {FITTA} valori: {n} variabili "
                  f"in {len(esatti)} punti" + (f" (C da {fitta[esatti[0]]:.4e} a {fitta[esatti[-1]]:.4e})" if esatti else "")
                  + f", stesse variabili {'SI' if come_griglia else 'NO'}")

        tesi = json.loads((ESPERIMENTI / f"lasso_n{n}.json").read_text())
        scarto = float(np.max(np.abs(np.asarray(r["pesi"]) - np.asarray(tesi["pesi"]))))
        come_tesi = (nomi == tesi["variabili"] and r["C"] == tesi["penalita_C"]
                     and r["passi"] == tesi["passi_bisezione"] and scarto <= 1e-12)
        print(f"   come i risultati della tesi (variabili e ordine, C, passi, coefficienti): "
              f"{'SI' if come_tesi else 'NO'}; scarto massimo dei coefficienti {scarto:.1e}")
        tutto_ok &= come_griglia and come_tesi and bool(r["esatto"])
        for nome, peso in zip(nomi, r["pesi"]):
            print(f"   {peso:+.4f}  {etichetta[nome]}")
        print()

    for a, b in ((5, 10), (10, 12)):
        dentro = set(scelte[a]) <= set(scelte[b])
        tutto_ok &= dentro
        print(f"le {a} stanno dentro le {b}: {'SI' if dentro else 'NO'}")

    if args.url:
        print()
        for n in DIMENSIONI:
            tesi = json.loads((ESPERIMENTI / f"lasso_n{n}.json").read_text())
            risposta = chiedi(args.url, dict(dataset=args.dataset, colonna_esito=esito, colonna_gruppo=gruppo, n=n))
            scarto = float(np.max(np.abs(np.asarray(risposta["pesi"]) - np.asarray(tesi["pesi"]))))
            uguale = (risposta["variabili"] == scelte[n] == tesi["variabili"]
                      and risposta["penalita_C"] == tesi["penalita_C"]
                      and risposta["passi_bisezione"] == tesi["passi_bisezione"] and scarto <= 1e-12)
            tutto_ok &= uguale
            print(f"servizio, n = {n}: {risposta['secondi']:.0f} s, {risposta['colonne_candidate']} colonne "
                  f"candidate; stesse variabili nello stesso ordine, stesso C, stessi passi e stessi coefficienti: "
                  f"{'SI' if uguale else 'NO'} (scarto {scarto:.1e})")

    print(f"\nesito: {'tutto corretto' if tutto_ok else 'CI SONO DIFFERENZE'}")
    sys.exit(0 if tutto_ok else 1)


if __name__ == "__main__":
    main()
