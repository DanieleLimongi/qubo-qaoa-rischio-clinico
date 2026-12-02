"""C2 e C3 con lo schema di errori 0 0 1 1 0 e i valori misurati di ibm_fez, a 5 e 10 qubit, 3 strati, lambda tarato.

Lo schema dice quali qubit sbagliano: "1" = qubit con gli errori mediani di ibm_fez (FakeFez di
qiskit-ibm-runtime, calibrazione del 26/02/2025, mediane calcolate dal target), "0" = qubit
perfetto. A 10 qubit lo schema si ripete: 0 0 1 1 0 0 0 1 1 0. I qubit sono tutti collegati, quindi
non servono SWAP e ogni variabile resta sul suo qubit per tutto il circuito.

Il circuito logico (H, poi per strato RZ, RZZ, RX) si traduce nelle porte native di IBM (cz, rz, sx,
x; transpile senza collegamenti, livello 3, seme 1) e si programma alap con le durate mediane del
chip, per avere le attese esplicite. Il rumore e' quello di NoiseModel.from_backend, con le mediane
al posto dei valori di ogni qubit e solo sui qubit "1":
- SX e X: depolarizzante seguito dal rilassamento termico (T1, T2, durata della porta); il parametro
  del depolarizzante si ricava dall'errore misurato tolto il contributo del rilassamento, come in
  qiskit_aer (_device_depolarizing_error), cosi' l'errore medio della porta e' quello misurato;
- CZ su una coppia con almeno un qubit "1": depolarizzante a due qubit con lo stesso calcolo,
  seguito dal rilassamento sui soli qubit "1";
- RZ virtuale, senza errore;
- attese: rilassamento termico (RelaxationNoisePass, T1 e T2 infiniti sui qubit "0");
- lettura: errore simmetrico mediano, applicato alle probabilita' esatte.

C2 e' l'istanza di riferimento con lo schema. C3 sono le 9 permutazioni di C3 del 04/11 (ripetizione
0, dal registro, come in c3_fez.py): lo schema resta sulle posizioni dei qubit e sono le variabili a
spostarsi. Gli angoli senza errori sono quelli della baseline a 3 strati (baseline_p3_20261106.json)
per ogni lam candidato; lam si tara con il criterio di taratura_lambda_errori.py e i KPI si calcolano
al lam scelto. V_var e V_qub come in c3_fez.py, rispetto a C2 al lam scelto per C2. Per ogni
configurazione si stampano anche i qubit che portano l'ottimo e quanti sono "1".

Controlli prima della prova, a ogni n: con lo schema tutto a "0" il circuito tradotto e programmato
deve dare le probabilita' del simulatore numpy senza errori; il circuito tradotto non deve avere SWAP
(CZ non piu' di 2 per coppia per strato).

Dalla radice del progetto, con il servizio di valutazione acceso:
    .venv/bin/python -u reports/campagne/c2c3_schema.py
"""

import json
import sys
import time
import warnings
from itertools import permutations
from pathlib import Path

import numpy as np
import qiskit.quantum_info as qi
from qiskit import transpile
from qiskit.circuit import Delay
from qiskit.transpiler import InstructionDurations, PassManager
from qiskit.transpiler.passes import ALAPScheduleAnalysis, PadDelay, TimeUnitConversion
from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel, RelaxationNoisePass, depolarizing_error, thermal_relaxation_error
from qiskit_ibm_runtime.fake_provider import FakeFez

warnings.filterwarnings("ignore")
S = Path(__file__).resolve().parent
sys.path.insert(0, str(S))
import mixer_xy as X  # noqa: E402
import due_angoli as D  # noqa: E402
import taratura_lambda_auto as T  # noqa: E402
import taratura_lambda_errori as E  # noqa: E402
from c3_fez import distanza, permutazioni  # noqa: E402
from strati_lambda_fez import logico  # noqa: E402
from circuito import energie, ising  # noqa: E402

SCHEMA, STRATI = (0, 0, 1, 1, 0), 3
BASE = S / "baseline_p3_20261106.json"
FEZ = S / "c3_fez_20261106.json"
USCITA = S / "c2c3_schema_20261106.json"


def mediane():
    """Errori, durate (in dt), T1 e T2 mediani di ibm_fez, dalla calibrazione di FakeFez."""
    chip = FakeFez()
    t = chip.target
    valori = lambda nome, campo: [getattr(v, campo) for v in t[nome].values() if v and getattr(v, campo) is not None]  # noqa: E731
    errore = lambda nome: float(np.median(valori(nome, "error")))  # noqa: E731
    durata = lambda nome: int(round(np.median(valori(nome, "duration")) / chip.dt))  # noqa: E731
    return dict(dt=chip.dt, sx=errore("sx"), x=errore("x"), cz=errore("cz"), lettura=errore("measure"),
                d_sx=durata("sx"), d_x=durata("x"), d_cz=durata("cz"),
                T1=float(np.median([q.t1 for q in t.qubit_properties])),
                T2=float(np.median([min(q.t2, 2 * q.t1) for q in t.qubit_properties])))


class Schema:
    """Probabilita' esatte delle misure con gli errori di ibm_fez sui soli qubit "1" dello schema."""

    def __init__(self, uno, m):
        n = len(uno)
        self.uno, self.m = uno, m
        durate = InstructionDurations([("sx", None, m["d_sx"]), ("x", None, m["d_x"]), ("rz", None, 0),
                                       ("cz", None, m["d_cz"])], dt=m["dt"])
        self.programma = PassManager([TimeUnitConversion(durate), ALAPScheduleAnalysis(durate),
                                      PadDelay(durations=durate)])
        self.attese = RelaxationNoisePass([m["T1"] if u else np.inf for u in uno],
                                          [m["T2"] if u else np.inf for u in uno], dt=m["dt"], op_types=Delay)
        rumore = NoiseModel(basis_gates=["cz", "rz", "sx", "x"])
        for q in range(n):
            if uno[q]:
                for porta in ("sx", "x"):
                    rumore.add_quantum_error(self.errore(m[porta], [q], m["d_" + porta]), porta, [q])
        for a, b in permutations(range(n), 2):
            if uno[a] or uno[b]:
                rumore.add_quantum_error(self.errore(m["cz"], [a, b], m["d_cz"]), "cz", [a, b])
        self.sim = AerSimulator(method="density_matrix", noise_model=rumore)
        e = m["lettura"]
        self.lettura = [np.array([[1 - e, e], [e, 1 - e]]) if u else np.eye(2) for u in uno]

    def errore(self, misurato, qubit, durata):
        """Depolarizzante seguito dal rilassamento sui qubit "1", con errore medio della porta = misurato."""
        ril = None
        for q in qubit:
            t1, t2 = (self.m["T1"], self.m["T2"]) if self.uno[q] else (np.inf, np.inf)
            r = thermal_relaxation_error(t1, t2, durata * self.m["dt"])
            ril = r if ril is None else ril.expand(r)
        f, dim = qi.average_gate_fidelity(ril), 2 ** len(qubit)
        return depolarizing_error(dim * (misurato - (1 - f)) / (dim * f - 1), len(qubit)).compose(ril)

    def prob(self, qc):
        tq = transpile(qc, basis_gates=["cz", "rz", "sx", "x"], optimization_level=3, seed_transpiler=1)
        assert tq.layout is None, "la traduzione ha spostato i qubit"
        pr = self.attese(self.programma.run(tq))
        pr.save_probabilities()
        p = np.clip(np.asarray(self.sim.run(pr).result().data()["probabilities"]), 0, None)
        n = qc.num_qubits
        t = p.reshape([2] * n)
        for i in range(n):                      # il bit i dell'indice e' il qubit i: asse n-1-i
            k = n - 1 - i
            t = np.moveaxis(np.tensordot(t, self.lettura[i], axes=([k], [0])), -1, k)
        p = t.reshape(-1)
        return p / p.sum(), tq.count_ops().get("cz", 0)


def main():
    m = mediane()
    print(f"mediane di ibm_fez: SX {m['sx']:.2e} ({m['d_sx'] * m['dt'] * 1e9:.0f} ns), CZ {m['cz']:.2e} "
          f"({m['d_cz'] * m['dt'] * 1e9:.0f} ns), lettura {m['lettura']:.2e}, T1 {m['T1'] * 1e6:.0f} us, "
          f"T2 {m['T2'] * 1e6:.0f} us", flush=True)
    prova = Schema((1, 1, 0), m)
    medio = lambda misurato, qubit, durata: 1 - qi.average_gate_fidelity(prova.errore(misurato, qubit, durata))  # noqa: E731
    print(f"controllo del modello, errore medio della porta: SX {medio(m['sx'], [0], m['d_sx']):.2e}, CZ fra due '1' "
          f"{medio(m['cz'], [0, 1], m['d_cz']):.2e}, CZ fra '1' e '0' {medio(m['cz'], [0, 2], m['d_cz']):.2e}", flush=True)
    base = {(r["n"], r["lam"]): r for r in json.loads(BASE.read_text())}
    fez = {r["n"]: r for r in json.loads(FEZ.read_text()) if r["permutazione"] == "riferimento"}
    uscita = []
    for n in (5, 10):
        t0 = time.time()
        uno = tuple(SCHEMA[i % len(SCHEMA)] for i in range(n))
        ist = X.istanze([n])[n]
        lam0, alfa = ist["qubo"]["peso_vincolo"], ist["conf"]["alfa"]
        QP = np.diag(np.full(n, 1.0 - 2 * X.K)) + 2 * np.triu(np.ones((n, n)), 1)
        Q, c = np.array(ist["qubo"]["matrice"]), ist["qubo"]["costante"]
        P = (np.array([bin(i).count("1") for i in range(1 << n)]) - X.K) ** 2
        F = energie(Q, c) - lam0 * P
        a = np.array(base[(n, lam0)]["angoli"])
        ideale = D.Circuito(F + lam0 * P, lam0 * P, F, n).prob(a, False)
        h, J = ising(Q)
        pulito, cz = Schema((0,) * n, m).prob(logico(h, J, a))
        scarto = np.abs(pulito - ideale / ideale.sum()).max()
        massimo_cz = 2 * STRATI * int(np.count_nonzero(np.triu(J, 1)))
        c1 = next(r for r in base.values() if r["n"] == n and r.get("scelto"))
        print(f"\nn = {n}: schema {' '.join(map(str, uno))}", flush=True)
        print(f"controlli: schema tutto a 0 contro numpy, scarto {scarto:.1e}; CZ {cz} (al massimo 2 per coppia "
              f"per strato: {massimo_cz})", flush=True)
        if scarto > 1e-8 or cz > massimo_cz:
            sys.exit("controllo non superato")
        print(f"per confronto: C1 senza errori A3 {100 * c1['A3']:.1f}% (lam {c1['lam']:.5f}); ibm_fez completo, "
              f"con i collegamenti del chip, A3 {100 * fez[n]['A3']:.1f}%", flush=True)
        sch = Schema(uno, m)
        val, rif = None, None
        print(f"{'configurazione':>14} {'lam scelto':>10} {'criterio':>9} {'A1':>6} {'P(S*)':>8} {'posto':>5} {'A3':>6} "
              f"{'gruppi':>6} {'AUC att.':>8} {'qubit S*':>9} {'su 1':>4} {'V_var':>6} {'V_qub':>6} {'s':>4}", flush=True)
        for nome, q in [("C2", ist["qubo"])] + permutazioni(n):
            t = time.time()
            Q, c = np.array(q["matrice"]), q["costante"]
            interi, dv, qb = X.gruppi_validi(Q, c, n)
            nomi = [tuple(q["variabili_per_qubit"][i] for i in riga) for riga in qb]
            j = int(np.argmin(dv))
            if val is None:          # l'AUC di un gruppo di variabili non dipende dalla permutazione
                val = X.Valutazione(ist, list(nomi[j]))
            passi = {}
            for d in range(T.MAX_DIMEZZAMENTI + 1):
                lam = lam0 / 2 ** d
                h, J = ising(Q + (lam - lam0) * QP)
                pr, _ = sch.prob(logico(h, J, np.array(base[(n, lam)]["angoli"])))
                crit, _, vuote = E.energia_attesa(pr, interi, dv, alfa, X.SEME + 1)
                passi[lam] = (crit, pr, vuote)
            lam_s = min(passi, key=lambda x: passi[x][0])
            crit, pr, vuote = passi[lam_s]
            cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, interi]
            r = X.indicatori(pr[interi], pr[interi].sum(), cont, j, nomi, val)
            lam_r = lam_s if rif is None else rif["lam"]       # le distanze al lam di C2
            pv = passi[lam_r][1][interi] / passi[lam_r][1][interi].sum()
            dvar = {frozenset(nomi[t]): float(pv[t]) for t in range(len(interi))}
            dqub = {frozenset(int(x) for x in qb[t]): float(pv[t]) for t in range(len(interi))}
            if rif is None:
                rif = dict(lam=lam_s, var=dvar, qub=dqub)
            v_var, v_qub = distanza(dvar, rif["var"]), distanza(dqub, rif["qub"])
            qs = [int(x) for x in qb[j]]
            su_uno = sum(uno[x] for x in qs)
            uscita.append(dict(n=n, campagna="C2" if nome == "C2" else "C3", permutazione=nome, schema=list(uno),
                               variabili_per_qubit=q["variabili_per_qubit"], lam=lam_s, criterio=crit,
                               esecuzioni_senza_valide=vuote, qubit_ottimo=qs, ottimo_su_uno=su_uno, V_var=v_var,
                               V_qub=v_qub, criteri={str(k): v[0] for k, v in passi.items()},
                               secondi=time.time() - t, **r))
            print(f"{nome:>14} {lam_s:10.5f} {crit:9.5f} {r['A1']:6.3f} {100 * r['p_ottimo']:7.3f}% {r['posto']:5d} "
                  f"{100 * r['A3']:5.1f}% {r['gruppi_scelti']:6d} {r['auc_attesa']:8.4f} {','.join(map(str, qs)):>9} "
                  f"{su_uno:4d} {v_var:6.3f} {v_qub:6.3f} {time.time() - t:4.0f}", flush=True)
            USCITA.write_text(json.dumps(uscita, indent=1))
        tutte = [x for x in uscita if x["n"] == n]
        perm = [x for x in tutte if x["campagna"] == "C3"]
        print(f"n = {n}: C3, A3 nelle 9 permutazioni da {100 * min(x['A3'] for x in perm):.1f}% a "
              f"{100 * max(x['A3'] for x in perm):.1f}% (media {100 * np.mean([x['A3'] for x in perm]):.1f}%); "
              f"S* primo in {sum(x['posto'] == 1 for x in perm)}/9; V_var < V_qub in "
              f"{sum(x['V_var'] < x['V_qub'] for x in perm)}/9; {time.time() - t0:.0f} s", flush=True)
        for k in sorted({x["ottimo_su_uno"] for x in tutte}):
            g = [x["A3"] for x in tutte if x["ottimo_su_uno"] == k]
            print(f"  ottimo con {k} qubit '1' (C2 e C3): {len(g)} configurazioni, A3 medio {100 * np.mean(g):.1f}%",
                  flush=True)


if __name__ == "__main__":
    main()
