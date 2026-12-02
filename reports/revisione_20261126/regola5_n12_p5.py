"""Regola con 5 gruppi a 12 candidate (26/11/2026): criterio rifatto con 5 strati, d = 5, 6, 7, modello completo con il
collegamento limitato ai 12 qubit della disposizione (lo stesso del servizio QAOA e della regia). Confronto con
la scelta fra le 6 coppie a 3 e 4 strati (regola5_n12_coppie.json); i valori con 3 gruppi vengono da strati_n12.json.
I file ufficiali non si toccano."""
import json, sys, time
from pathlib import Path
import numpy as np
from qiskit.transpiler import Target
R0 = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(R0 / 'reports/esperimenti_tesi'))
sys.argv = sys.argv[:1]
import regia as G
import strati_lambda_fez as SLF
N, M = 12, 5
G.C.CANDIDATI = M
S = G.leggi(f"disposizione_n{N}.json")["qubit_fisici"]
libero, _b = SLF.transpile, {}
def bersaglio_12(t0):
    t = Target(description="ibm_fez limitato alla disposizione", num_qubits=t0.num_qubits, dt=t0.dt,
               granularity=t0.granularity, min_length=t0.min_length, pulse_alignment=t0.pulse_alignment,
               acquire_alignment=t0.acquire_alignment, qubit_properties=t0.qubit_properties,
               concurrent_measurements=t0.concurrent_measurements)
    for nome in t0.operation_names:
        op = t0.operation_from_name(nome)
        if isinstance(op, type):
            t.add_instruction(op, name=nome)
        else:
            t.add_instruction(op, {q: pr for q, pr in t0[nome].items() if q is None or len(q) < 2 or set(q) <= set(S)}, name=nome)
    return t
def transpile_12(qc, backend=None, **kw):
    assert list(kw["initial_layout"]) == list(S)
    if id(backend) not in _b:
        _b[id(backend)] = bersaglio_12(backend.target)
    return libero(qc, target=_b[id(backend)], **kw)
SLF.transpile = transpile_12
pb = G.C.Problema(N, con_angoli=False); c2 = pb.conf[0]
fez = G.C.Fez(); G.RL.fili(fez.sim); fez.disposizione = S
angoli = {(a['p'], a['d']): a for a in G.leggi(f"angoli_n{N}.json")}
vecchie = {(a['p'], a['d']): a for a in G.leggi(f"strati_n{N}.json") if a['p'] >= 5}
it = c2['interi']; righe = []
for d in (5, 6, 7):
    t = time.time(); p = 5
    pr, cz = fez.prob(pb.logico(c2, d, np.array(angoli[(p, d)]['angoli']))); pr = G.C.pulisci(pr)
    crit, dev, vuote = G.C.energia_attesa(pr, it, c2['dv'], pb.alfa, G.X.SEME + 1)
    cont = np.random.default_rng(G.X.SEME).multinomial(G.X.MISURE, pr, size=G.X.B)[:, it]
    r = G.C.indicatori(pr[it], pr[it].sum(), cont, c2['j'], c2['nomi'], c2['dv'])
    v = vecchie[(p, d)]
    righe.append(dict(p=p, d=d, lam=pb.lam(d), cz=cz, criterio_m5=crit, A3_m5=r['A3'], criterio_m3=v['criterio'], A3_m3=v['A3']))
    print(f"p {p} d {d} (lam {pb.lam(d):.5f}): CZ {cz}, criterio con 5 gruppi {crit:.5f} (con 3: {v['criterio']:.5f}), "
          f"A3 con 5 gruppi {100 * r['A3']:.2f}% (con 3: {100 * v['A3']:.2f}%)  {time.time() - t:.0f} s", flush=True)
(R0 / 'reports/revisione_20261126/regola5_n12_p5.json').write_text(json.dumps(righe, indent=1))
tutte = righe + json.loads((R0 / 'reports/revisione_20261126/regola5_n12_coppie.json').read_text())
b = min(sorted(tutte, key=lambda x: (x['p'], x['d'])), key=lambda x: x['criterio_m5'])
print(f"scelta con 5 gruppi fra le 9 coppie (3, 4 e 5 strati): p {b['p']} d {b['d']}, criterio {b['criterio_m5']:.5f}, A3 {100 * b['A3_m5']:.2f}%")
