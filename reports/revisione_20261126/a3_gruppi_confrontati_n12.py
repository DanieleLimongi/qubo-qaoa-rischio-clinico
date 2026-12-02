"""Sensibilita' della regola dei gruppi confrontati (m) a 12 candidate, modello completo, p = 4, d = 6: stesse
probabilita', stesse misure (seme della pipeline). Solo un controllo: la regola resta m = 3."""
import sys, time
from pathlib import Path
import numpy as np
R0 = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(R0 / 'reports/esperimenti_tesi'))
sys.argv = sys.argv[:1]
import regia as G
N = 12
G.C.CANDIDATI = G.candidati(N)
pb = G.C.Problema(N, con_angoli=False); c2 = pb.conf[0]
fez = G.C.Fez(); G.RL.fili(fez.sim)
fez.disposizione = G.leggi(f"disposizione_n{N}.json")["qubit_fisici"]
x = [a for a in G.leggi(f"angoli_n{N}.json") if a['p'] == 4 and a['d'] == 6][0]
scelta = [a for a in G.leggi(f"strati_n{N}.json") if a['p'] == 4 and a['d'] == 6][0]
t = time.time()
pr, cz = fez.prob(pb.logico(c2, x['d'], np.array(x['angoli']))); pr = G.C.pulisci(pr)
it = c2['interi']
cont = np.random.default_rng(G.X.SEME).multinomial(G.X.MISURE, pr, size=G.X.B)[:, it]
print(f"A3 nel file della griglia (p 4, d 6): {100 * scelta['A3']:.2f}%  (CZ {cz}, {time.time() - t:.0f} s)")
for m in (1, 2, 3, 4, 5):
    G.C.CANDIDATI = m
    r = G.C.indicatori(pr[it], pr[it].sum(), cont, c2['j'], c2['nomi'], c2['dv'])
    print(f"m = {m}: A3 {100 * r['A3']:.2f}%  riferimento uniforme teorico {100 * m / 220:.2f}%")
