"""Fase 5, punto 17 della revisione: effetto del solo rumore, a parita' di peso e di angoli (dati storetime).

Il confronto C1-C2 cambia insieme il rumore e il peso del vincolo (con i suoi angoli): C1 sceglie il peso senza
errori, C2 con gli errori. Qui le quattro celle {senza, con errori} x {peso di C1, peso di C2}, stessa disposizione,
stessi angoli (quelli senza errori di ogni peso, come nelle campagne), strati scelti, 100.000 misure, B = 2.000, seme
2026, regola dei candidati. Nessuna nuova simulazione: le distribuzioni con errori di tutti i 9 pesi sono gia' salvate
da C2 (c2_n{n}_parte*.json), quelle senza errori si ricalcolano con NumPy. Controllo: (senza, peso di C1) = C1 e
(con, peso di C2) = C2. Richiesto a n = 10; a n = 12 per completezza (a n = 5 C1 e C2 hanno lo stesso peso).
    .venv/bin/python -u reports/esperimenti_tesi/fase5/rumore_isolato.py
"""
import json
import sys
import time
from pathlib import Path

import numpy as np

R0 = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(R0 / "reports/esperimenti_tesi"))
sys.argv = sys.argv[:1]
import regia as G  # noqa: E402

C, X = G.C, G.X
t0 = time.time()
righe, out = [], {}


def w(s=""):
    righe.append(s)
    print(s, flush=True)


for n in (10, 12):
    C.CANDIDATI = G.candidati(n)
    pb = C.Problema(n)
    cf = pb.conf[0]
    it, j = cf["interi"], cf["j"]
    c1 = G.leggi(f"c1_n{n}.json")["c1"]
    c2 = G.leggi(f"errori_n{n}_c2.json")[0]
    con = {x["d"]: np.array(x["prob"]) for f in sorted(G.QUI.glob(f"c2_n{n}_parte*.json"))
           for x in json.loads(f.read_text()) if not x.get("controllo")}
    w(f"n = {n}, p = {pb.p}, alfa = {pb.alfa}, candidati {C.CANDIDATI}; C1 lam {c1['lam']:.5f} (d {c1['d']}), "
      f"C2 lam {c2['lam']:.5f} (d {c2['d']})")
    celle = {}
    for errori in (False, True):
        for d in (c1["d"], c2["d"]):
            pr = con[d] if errori else C.pulisci(pb.ideale(d, pb.angoli[d]))
            cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, it]
            r = C.indicatori(pr[it], pr[it].sum(), cont, j, cf["nomi"], cf["dv"])
            r.update(lam=pb.lam(d), d=d, errori=errori, P_Sstar=r["A1"] * r["p_ottimo"])
            r.pop("scelte")
            celle[f"{'con' if errori else 'senza'}_d{d}"] = r
            w(f"  {'con  ' if errori else 'senza'} errori, lam {pb.lam(d):.5f}: A1 {100 * r['A1']:.2f}%  A2 "
              f"{100 * r['p_ottimo']:.2f}%  P(S*) {100 * r['P_Sstar']:.3f}%  posto {r['posto']}  A3 {100 * r['A3']:.1f}% "
              f"(solo il piu' frequente: {100 * r['A3_stretto']:.1f}%)")
    for nome, rif in ((f"senza_d{c1['d']}", c1), (f"con_d{c2['d']}", c2)):
        for k in ("A1", "p_ottimo", "A3", "A3_stretto", "posto"):
            assert abs(celle[nome][k] - rif[k]) < 1e-9, (n, nome, k, celle[nome][k], rif[k])
    w("  controllo: (senza errori, peso di C1) = C1 e (con errori, peso di C2) = C2 delle campagne")
    out[n] = dict(p=pb.p, alfa=pb.alfa, candidati=C.CANDIDATI, celle=celle)
w(f"fatto in {time.time() - t0:.0f} s")
Path(__file__).with_suffix(".txt").write_text("\n".join(righe) + "\n")
Path(__file__).with_suffix(".json").write_text(json.dumps(dict(misure=X.MISURE, B=X.B, seme=X.SEME, dimensioni=out),
                                                          indent=1))
