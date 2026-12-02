"""Fase 5, punti 13 e 21 della revisione: candidati e numero di misure, sugli stessi circuiti (dati storetime).

Stessi circuiti delle campagne del rifacimento (strati e pesi scelti, nessuna nuova taratura), stessi semi; cambia
solo la lettura delle misure:
  - candidati m = 1, 3, 5, 10 (fra gli m gruppi validi piu' frequenti si restituisce quello di energia QUBO minima;
    m = 1 = solo il piu' frequente), a 100.000 misure: C1, C2, le 9 permutazioni di C3 e il caso (misure uniformi sui
    gruppi validi, stessa regola);
  - misure 4.096 (valore predefinito del Sampler), 8.192, 16.384, 32.768, 65.536, 100.000 con la regola dei candidati
    (1 a 5 qubit, 3 a 10 e 12): C1, C2, media di C3 e il caso.
Distribuzioni: C1 con NumPy al peso di C1; C2 salvata dalla campagna (c2_n{n}_parte*.json); C3 rifatta con lo schema
al peso di C2 (come fase_c3: deve coincidere con quella salvata). Controllo: con la regola e 100.000 misure tornano
gli A3 delle campagne. Solo aggregati.
    FILI=16 .venv/bin/python -u reports/esperimenti_tesi/fase5/candidati_misure.py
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

C, X, RL = G.C, G.X, G.RL
CANDIDATI = (1, 3, 5, 10)
MISURE = (4096, 8192, 16384, 32768, 65536, 100000)
t0 = time.time()
righe, out = [], {}


def w(s=""):
    righe.append(s)
    print(s, flush=True)


def scelta(cont, dv, m):
    m = min(m, cont.shape[1])
    ordine = np.argsort(-cont, axis=1, kind="stable")[:, :m]
    e = np.where(np.take_along_axis(cont, ordine, 1) > 0, dv[ordine], np.inf)
    return ordine[np.arange(len(ordine)), np.argmin(e, 1)]


def a3(pr, cf, misure, m):
    it, dv = cf["interi"], np.asarray(cf["dv"])
    cont = np.random.default_rng(X.SEME).multinomial(misure, pr, size=X.B)[:, it]
    return float(np.mean(scelta(cont, dv, m) == cf["j"]))


for n in (5, 10, 12):
    t = time.time()
    C.CANDIDATI = m0 = G.candidati(n)
    pb = C.Problema(n)
    c2 = pb.conf[0]
    c1 = G.leggi(f"c1_n{n}.json")["c1"]
    camp = G.leggi(f"errori_n{n}.json")
    assert camp[0]["campagna"] == "C2" and all(x["campagna"] == "C3" for x in camp[1:])
    d2 = camp[0]["d"]
    salvata = {x["d"]: np.array(x["prob"]) for f in sorted(G.QUI.glob(f"c2_n{n}_parte*.json"))
               for x in json.loads(f.read_text()) if not x.get("controllo")}
    uv = np.zeros(1 << n)
    uv[c2["interi"]] = 1 / len(c2["interi"])
    dist = [("C1", c2, C.pulisci(pb.ideale(c1["d"], pb.angoli[c1["d"]])), c1["A3"]),
            ("C2", c2, salvata[d2], camp[0]["A3"]), ("caso", c2, uv, None)]
    sch = G.Schema(G.schema(n), G.mediane())
    RL.fili(sch.sim)
    valide = {y["indice"]: y["valide"][str(d2)] for f in sorted(G.QUI.glob(f"errori_n{n}_parte*.json"))
              for y in json.loads(f.read_text())}            # le distribuzioni salvate di C3 stanno nelle parti
    scarto = 0.0
    for x in camp[1:]:
        cf = pb.conf[x["indice"]]
        pr = C.pulisci(sch.prob(pb.logico(cf, d2, pb.angoli[d2]))[0])
        scarto = max(scarto, float(np.abs(pr[cf["interi"]] / pr[cf["interi"]].sum()
                                         - np.asarray(valide[x["indice"]])).max()))
        dist.append((f"C3 {x['permutazione']}", cf, pr, x["A3"]))
    w(f"\nn = {n}, p = {pb.p}, regola: {m0} candidati; C3 rifatta, scarto dalle distribuzioni salvate {scarto:.1e}")
    ris = []
    for nome, cf, pr, corsa in dist:
        cand = {str(m): a3(pr, cf, X.MISURE, m) for m in CANDIDATI}
        mis = {str(s): a3(pr, cf, s, m0) for s in MISURE}
        if corsa is not None:
            assert abs(cand[str(m0)] - corsa) < 1e-12 and abs(mis[str(X.MISURE)] - corsa) < 1e-12, (n, nome)
        ris.append(dict(nome=nome, candidati=cand, misure=mis))
    w("  candidati (100.000 misure):   " + "".join(f"{m:>8}" for m in CANDIDATI))
    for r in ris[:3]:
        w(f"    {r['nome']:<26}" + "".join(f"{100 * r['candidati'][str(m)]:7.1f}%" for m in CANDIDATI))
    c3 = [r for r in ris if r["nome"].startswith("C3")]
    w(f"    {'C3 media (peggiore)':<26}" + "".join(
        f"{100 * np.mean([r['candidati'][str(m)] for r in c3]):7.1f}%" for m in CANDIDATI)
      + "   (" + ", ".join(f"{100 * min(r['candidati'][str(m)] for r in c3):.1f}" for m in CANDIDATI) + ")")
    w(f"  misure ({m0} candidati):       " + "".join(f"{s:>8}" for s in MISURE))
    for r in ris[:3]:
        w(f"    {r['nome']:<26}" + "".join(f"{100 * r['misure'][str(s)]:7.1f}%" for s in MISURE))
    w(f"    {'C3 media':<26}" + "".join(f"{100 * np.mean([r['misure'][str(s)] for r in c3]):7.1f}%" for s in MISURE))
    w(f"  controllo: con {m0} candidati e 100.000 misure tornano gli A3 delle campagne; {time.time() - t:.0f} s")
    out[n] = dict(regola=m0, scarto_C3=scarto, righe=ris)
w(f"\nfatto in {time.time() - t0:.0f} s")
Path(__file__).with_suffix(".txt").write_text("\n".join(righe) + "\n")
Path(__file__).with_suffix(".json").write_text(json.dumps(dict(B=X.B, seme=X.SEME, dimensioni=out), indent=1))
