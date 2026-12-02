"""Fase 5, punti 08 e 12 della revisione: valori estremi, mancanti e LASSO con i valori limitati (dati storetime).

Come reports/revisione_20261124/lasso_sensibilita.py, sui dati del rifacimento:
  - mancanti (prima dell'imputazione) delle tre variabili di S* e valori estremi di alcuni esami (calcio, MCHC, PT,
    INR): percentile 99,9, massimo, permanenze oltre il 99,9;
  - LASSO per n = 12, 10, 5 con i valori numerici limitati all'1-99% dello sviluppo (winsor, stimati sul solo
    sviluppo), confrontato con il LASSO del rifacimento (lasso_n{n}.json, preparazione primaria): stesse n variabili,
    stesso ordine, C e pesi; S* con le misure di Pearson del servizio QUBO e l'alfa del rifacimento.
Il test non si legge (lasso_pool.load lo scarta). Solo conteggi, quantili e nomi di variabili. Circa 5 minuti.
    .venv/bin/python -u reports/esperimenti_tesi/fase5/lasso_winsor.py
"""
import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np

R0 = Path(__file__).resolve().parents[3]
ESP = R0 / "reports/esperimenti_tesi"
sys.path.insert(0, str(R0 / "src"))
sys.path.insert(0, str(R0 / "servizi/lasso"))
from lasso_pool import CANDIDATI, Prep, load, variant_spec  # noqa: E402
from selezione import seleziona  # noqa: E402

t0 = time.time()
righe = []


def w(s=""):
    righe.append(s)
    print(s, flush=True)


d, meta = load(CANDIDATI)
y = d.target.values.astype(int)
w(f"righe di sviluppo {len(d)}, prevalenza {y.mean():.4f}")
ist = {n: json.loads((ESP / f"istanze_n{n}.json").read_text()) for n in (5, 10, 12)}
las = {n: json.loads((ESP / f"lasso_n{n}.json").read_text()) for n in (5, 10, 12)}
alfa = {n: json.loads((ESP / f"alfa_n{n}.json").read_text())["alfa"] for n in (5, 10, 12)}
w("mancanti e valori delle tre variabili di S*, prima dell'imputazione:")
for c in ist[5]["ottimo"]:
    v = d[c].astype(float)
    w(f"  {c}: mancanti {v.isna().mean() * 100:.2f}%  (min {v.min():g}, mediana {v.median():g}, max {v.max():g}, "
      f"percentile 99,9 {v.quantile(.999):g})")
w("valori estremi di alcuni esami (sviluppo):")
for nome, cod in {"Calcio": "50893", "MCHC": "51249", "PT": "51274", "INR": "51237"}.items():
    for a in ("max_", "min_", "mean_"):
        c = a + cod
        if c in d:
            v = d[c].astype(float)
            w(f"  {c} ({nome}): percentile 99,9 {v.quantile(.999):.1f}, max {v.max():.1f}, "
              f"permanenze oltre il 99,9: {(v > v.quantile(.999)).sum()}")

spec = dict(variant_spec("primaria", d, meta["r3"]), winsor=True)
t = time.time()
X, nomi = Prep(d, spec).fit_transform(np.arange(len(d)))
w(f"matrice con i valori limitati all'1-99%: {X.shape}, {time.time() - t:.0f} s")
out = {}
for n in (12, 10, 5):
    t = time.time()
    r = seleziona(X, y, n)
    sel = [nomi[i] for i in r["indici"]]
    Xs = X[:, r["indici"]]
    I = np.array([abs(np.corrcoef(Xs[:, j], y)[0, 1]) for j in range(n)])
    R = np.abs(np.corrcoef(Xs, rowvar=False))
    np.fill_diagonal(R, 0)
    I, R, a = I / I.max(), R / R.max(), alfa[n]
    best = max(itertools.combinations(range(n), 3),
               key=lambda g: (1 - a) * I[list(g)].mean() - a * np.mean([R[i, j] for i, j in itertools.combinations(g, 2)]))
    out[n] = dict(sel=sel, C=r["C"], esatto=bool(r["esatto"]), con_peso=int(r["con_peso"]), passi=int(r["passi"]),
                  pesi=[round(float(p), 4) for p in r["pesi"]], ottimo=[sel[i] for i in best])
    w(f"  winsor n={n}: C={r['C']:.3e} esatto={r['esatto']} passi={r['passi']} {time.time() - t:.0f} s")
for n in (5, 10, 12):
    a, b = las[n], out[n]
    w(f"\n== n = {n} ==  stesse variabili: {a['variabili'] == b['sel']} (stesso insieme: "
      f"{set(a['variabili']) == set(b['sel'])}), stesso S*: {set(ist[n]['ottimo']) == set(b['ottimo'])}; "
      f"C rifacimento {a['penalita_C']:.3e}, winsor {b['C']:.3e}")
    for i, (s, p) in enumerate(zip(a["variabili"], a["pesi"])):
        w(f"   {i + 1:2d} {a['etichette'][i][:40]:40s} {p:+.4f}"
          + ("" if b["sel"][i] == s else f"   | winsor: {b['sel'][i]} {b['pesi'][i]:+.4f}"))
    w(f"   S* rifacimento {ist[n]['ottimo']} | S* winsor {b['ottimo']}")
w(f"\n{time.time() - t0:.0f} s")
Path(__file__).with_suffix(".txt").write_text("\n".join(righe) + "\n")
Path(__file__).with_suffix(".json").write_text(json.dumps({f"winsor_{n}": v for n, v in out.items()}, indent=1))
