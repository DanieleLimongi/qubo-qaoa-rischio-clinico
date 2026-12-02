"""Regola con 5 gruppi confrontati a 12 candidate (26/11/2026, prova chiesta da Daniele): criterio di lambda e strati
rifatto con la nuova regola sulle 6 coppie vicine alla scelta attuale (3 e 4 strati, d = 5, 6, 7), modello completo.
Con 1-4 strati i circuiti con il collegamento limitato ai 12 qubit sono identici a quelli sul chip intero (verificato
in servizi/qaoa/verifica.py), quindi qui non serve il bersaglio limitato. Stessi angoli (non dipendono dalla regola),
stessi semi della pipeline (criterio 2027, indicatori 2026). I file ufficiali non si toccano."""
import json, sys, time
from pathlib import Path
import numpy as np
R0 = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(R0 / 'reports/esperimenti_tesi'))
sys.argv = sys.argv[:1]
import regia as G
N, M = 12, 5
G.C.CANDIDATI = M
pb = G.C.Problema(N, con_angoli=False); c2 = pb.conf[0]
fez = G.C.Fez(); G.RL.fili(fez.sim)
fez.disposizione = G.leggi(f"disposizione_n{N}.json")["qubit_fisici"]
angoli = {(a['p'], a['d']): a for a in G.leggi(f"angoli_n{N}.json")}
vecchie = {(a['p'], a['d']): a for a in G.leggi(f"strati_n{N}.json")}
it = c2['interi']
righe = []
for p in (3, 4):
    for d in (5, 6, 7):
        t = time.time()
        pr, cz = fez.prob(pb.logico(c2, d, np.array(angoli[(p, d)]['angoli']))); pr = G.C.pulisci(pr)
        crit, dev, vuote = G.C.energia_attesa(pr, it, c2['dv'], pb.alfa, G.X.SEME + 1)
        cont = np.random.default_rng(G.X.SEME).multinomial(G.X.MISURE, pr, size=G.X.B)[:, it]
        r = G.C.indicatori(pr[it], pr[it].sum(), cont, c2['j'], c2['nomi'], c2['dv'])
        v = vecchie[(p, d)]
        righe.append(dict(p=p, d=d, lam=pb.lam(d), cz=cz, criterio_m5=crit, A3_m5=r['A3'],
                          criterio_m3=v['criterio'], A3_m3=v['A3']))
        print(f"p {p} d {d} (lam {pb.lam(d):.5f}): criterio con 5 gruppi {crit:.5f} (con 3: {v['criterio']:.5f}), "
              f"A3 con 5 gruppi {100 * r['A3']:.2f}% (con 3: {100 * v['A3']:.2f}%)  {time.time() - t:.0f} s", flush=True)
(R0 / 'reports/revisione_20261126/regola5_n12_coppie.json').write_text(json.dumps(righe, indent=1))
b = min(sorted(righe, key=lambda x: (x['p'], x['d'])), key=lambda x: x['criterio_m5'])
print(f"scelta con 5 gruppi fra le 6 coppie: p {b['p']} d {b['d']} (lam {b['lam']:.5f}), criterio {b['criterio_m5']:.5f}, "
      f"A3 {100 * b['A3_m5']:.2f}%")
