"""Strati e lambda scelti insieme, con il modello di rumore del chip IBM ibm_fez, a 5 e 10 qubit.

Il modello di rumore non e' piu' lo schema per qubit del servizio, ma quello che Qiskit Aer
costruisce dalla calibrazione di ibm_fez (NoiseModel.from_backend su FakeFez di qiskit-ibm-runtime,
calibrazione del 26/02/2025): depolarizzante e rilassamento (T1, T2, durata) su SX, X e CZ con i valori
di ogni qubit e di ogni coppia, rilassamento durante le attese, errore di lettura di ogni qubit; la
RZ e' virtuale, senza errore. Il circuito logico (H, RZ, RZZ, RX) si traduce nelle porte native e
sui collegamenti del chip (transpile, livello 3, seme 1) e si programma con le attese esplicite
(alap); le attese sui qubit che il circuito non usa si tolgono. I qubit fisici sono quelli scelti per
il primo circuito di ogni n e restano fissi. Le probabilita' esatte si leggono sui qubit fisici
finali, nell'ordine dei qubit logici; l'errore di lettura si applica poi qubit per qubit con le
matrici del chip.

Per ogni numero di strati p da 1 a 6:
1. angoli senza errori come nella versione veloce della taratura di lambda: ricerca del servizio per
   lam0 (tre percorsi fino a 6 strati, a ogni p il percorso di energia minima), poi ogni candidato
   lam0/2^d riparte dagli angoli del precedente con la stessa BFGS;
2. misure dal circuito con il rumore di ibm_fez;
3. criterio di taratura_lambda_errori.py: energia media del gruppo restituito su 2.000 esecuzioni da
   8.192 misure, alfa se un'esecuzione non ha misure valide.
Si sceglie la coppia (p, lam) con il criterio piu' basso; A3 e gli altri KPI si guardano dopo.

Dalla radice del progetto, con il servizio di valutazione acceso:
    .venv/bin/python -u reports/campagne/strati_lambda_fez.py
"""

import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel
from qiskit_aer.noise.device import basic_device_readout_errors
from qiskit_ibm_runtime.fake_provider import FakeFez

warnings.filterwarnings("ignore")
S = Path(__file__).resolve().parent
sys.path.insert(0, str(S))
import mixer_xy as X  # noqa: E402
import due_angoli as D  # noqa: E402
import taratura_lambda_auto as T  # noqa: E402
import taratura_lambda_errori as E  # noqa: E402
from circuito import energie, ising  # noqa: E402

STRATI_MASSIMI = 6
USCITA = S / "strati_lambda_fez_20261106.json"


def percorsi(f, gamma, beta, strati=STRATI_MASSIMI):
    """Come X.ricerca, ma gli angoli migliori a ogni profondita' da 1 a strati."""
    punti = sorted((np.array([g, b]) for g in gamma for b in beta), key=f)
    per_p = {p: [] for p in range(1, strati + 1)}
    for x in punti[:3]:
        a, e, conv = X.bfgs(f, [x])
        per_p[1].append((e, a, conv))
        for p in range(2, strati + 1):
            q = len(a) // 2
            a, e, conv = X.bfgs(f, [np.concatenate([a[:q], a[q - 1:q], a[q:], a[-1:]]),
                                    np.concatenate([a[:q], [0.0], a[q:], [0.0]])])
            per_p[p].append((e, a, conv))
    return {p: min(v, key=lambda t: t[0]) for p, v in per_p.items()}


def logico(h, J, a):
    """Il circuito del servizio (H, poi per strato RZ, RZZ, RX), senza misure."""
    n, p = len(h), len(a) // 2
    qc = QuantumCircuit(n)
    qc.h(range(n))
    for g, b in zip(a[:p], a[p:]):
        for i in range(n):
            if h[i]:
                qc.rz(2 * g * h[i], i)
        for i in range(n):
            for j in range(i + 1, n):
                if J[i, j]:
                    qc.rzz(2 * g * J[i, j], i, j)
        qc.rx(2 * b, range(n))
    return qc


class Fez:
    """Probabilita' esatte delle misure sul chip simulato, con l'errore di lettura."""

    def __init__(self):
        self.chip = FakeFez()
        self.sim = AerSimulator(method="density_matrix", noise_model=NoiseModel.from_backend(self.chip))
        self.lettura = {q[0]: np.asarray(e.probabilities) for q, e in basic_device_readout_errors(target=self.chip.target)}
        self.disposizione = None

    def tradotto(self, qc, attese=True):
        tq = transpile(qc, backend=self.chip, optimization_level=3, seed_transpiler=1,
                       initial_layout=self.disposizione, scheduling_method="alap" if attese else None)
        if self.disposizione is None:
            self.disposizione = tq.layout.initial_index_layout(filter_ancillas=True)
        attivi = {tq.find_bit(x).index for ins in tq.data if ins.operation.name != "delay" for x in ins.qubits}
        pulito = tq.copy_empty_like()
        for ins in tq.data:
            if ins.operation.name != "delay" or {tq.find_bit(x).index for x in ins.qubits} <= attivi:
                pulito.append(ins)
        finali = tq.layout.final_index_layout()
        pulito.save_probabilities(qubits=list(finali))
        return pulito, finali, sum(1 for ins in tq.data if ins.operation.name == "cz")

    def prob(self, qc, attese=True):
        tq, finali, cz = self.tradotto(qc, attese)
        p = np.clip(np.asarray(self.sim.run(tq).result().data()["probabilities"]), 0, None)
        n = qc.num_qubits
        t = p.reshape([2] * n)
        for i, q in enumerate(finali):          # il bit i dell'indice e' il qubit logico i: asse n-1-i
            k = n - 1 - i
            t = np.moveaxis(np.tensordot(t, self.lettura.get(q, np.eye(2)), axes=([k], [0])), -1, k)
        p = t.reshape(-1)
        return p / p.sum(), cz


def main():
    fez = Fez()
    uscita, sintesi = [], []
    for n, ist in sorted(X.istanze([5, 10]).items()):
        t0 = time.time()
        fez.disposizione = None
        q = ist["qubo"]
        Q, c, lam0, alfa = np.array(q["matrice"]), q["costante"], q["peso_vincolo"], ist["conf"]["alfa"]
        interi, dv, qb = X.gruppi_validi(Q, c, n)
        nomi = [tuple(q["variabili_per_qubit"][i] for i in riga) for riga in qb]
        j = int(np.argmin(dv))
        val = X.Valutazione(ist, list(nomi[j]))
        m = np.array([bin(i).count("1") for i in range(1 << n)])
        P = (m - X.K) ** 2
        F = energie(Q, c) - lam0 * P
        QP = np.diag(np.full(n, 1.0 - 2 * X.K)) + 2 * np.triu(np.ones((n, n)), 1)
        print(f"\nn = {n}: {len(interi)} gruppi validi, A3 a caso {100 / len(interi):.2f}%; energia di S* {dv[j]:.5f}",
              flush=True)
        angoli = {}
        for d in range(T.MAX_DIMEZZAMENTI + 1):
            lam = lam0 / 2 ** d
            circ = D.Circuito(F + lam * P, lam * P, F, n)
            f = lambda x: circ.energia(x, False)  # noqa: E731
            if d == 0:
                n_g = int(round(X.N_GAMMA * X.LAM_SERVIZIO / lam))
                migliori = percorsi(f, np.linspace(0, 2 * np.pi / lam, n_g, endpoint=False),
                                    np.linspace(0, np.pi, X.N_BETA, endpoint=False))
                for p, (_, a, conv) in migliori.items():
                    angoli[(p, d)] = (a, conv)
            else:
                for p in range(1, STRATI_MASSIMI + 1):
                    a, _, conv = X.bfgs(f, [angoli[(p, d - 1)][0]])
                    angoli[(p, d)] = (a, conv)
        print(f"angoli senza errori pronti in {time.time() - t0:.0f} s", flush=True)
        if not uscita:                          # le attese portano rumore? un controllo sul primo circuito
            h, J = ising(Q)
            con, _ = fez.prob(logico(h, J, angoli[(1, 0)][0]), True)
            senza, _ = fez.prob(logico(h, J, angoli[(1, 0)][0]), False)
            print(f"controllo: scarto fra con e senza attese {np.abs(con - senza).max():.1e}", flush=True)
        print(f"{'p':>2} {'lam':>9} {'CZ':>5} {'crit. ideale':>12} {'crit. Fez':>9} {'A1':>6} {'P(S*)':>8} {'A2xG':>5} "
              f"{'posto':>5} {'A3':>6} {'gruppi':>6} {'AUC att.':>8} {'s':>4}", flush=True)
        passi = []
        for p in range(1, STRATI_MASSIMI + 1):
            for d in range(T.MAX_DIMEZZAMENTI + 1):
                t = time.time()
                lam = lam0 / 2 ** d
                a, conv = angoli[(p, d)]
                Ql = Q + (lam - lam0) * QP
                h, J = ising(Ql)
                ideale = D.Circuito(F + lam * P, lam * P, F, n).prob(a, False)
                crit_id, _, _ = E.energia_attesa(ideale / ideale.sum(), interi, dv, alfa, X.SEME + 1)
                pr, cz = fez.prob(logico(h, J, a))
                if fez.disposizione is not None and not passi:
                    print(f"qubit fisici di ibm_fez: {fez.disposizione}", flush=True)
                crit, dev, vuote = E.energia_attesa(pr, interi, dv, alfa, X.SEME + 1)
                cont = np.random.default_rng(X.SEME).multinomial(X.MISURE, pr, size=X.B)[:, interi]
                r = X.indicatori(pr[interi], pr[interi].sum(), cont, j, nomi, val)
                passi.append(dict(n=n, p=p, lam=lam, cz=cz, criterio_ideale=crit_id, criterio=crit, deviazione=dev,
                                  esecuzioni_senza_valide=vuote, convergente=bool(conv), angoli=np.asarray(a).tolist(),
                                  secondi=time.time() - t, **r))
                print(f"{p:2d} {lam:9.5f} {cz:5d} {crit_id:12.5f} {crit:9.5f} {r['A1']:6.3f} {100 * r['p_ottimo']:7.3f}% "
                      f"{r['A2xG']:5.2f} {r['posto']:5d} {100 * r['A3']:5.1f}% {r['gruppi_scelti']:6d} "
                      f"{r['auc_attesa']:8.4f} {time.time() - t:4.0f}", flush=True)
                USCITA.write_text(json.dumps(uscita + passi, indent=1))
        s = min(passi, key=lambda x: x["criterio"])
        for x in passi:
            x["scelto"] = x is s
        uscita.extend(passi)
        USCITA.write_text(json.dumps(uscita, indent=1))
        rif = next(x for x in passi if x["p"] == 4 and x["lam"] == lam0)
        sintesi.append((n, s, rif, [min((x for x in passi if x["p"] == p), key=lambda x: x["criterio"])
                                    for p in range(1, STRATI_MASSIMI + 1)]))
        print(f"n = {n}: scelti p = {s['p']}, lam = {s['lam']:.5f}; {time.time() - t0:.0f} s", flush=True)
    print("\nRiepilogo con il rumore di ibm_fez")
    for n, s, rif, per_p in sintesi:
        print(f"\nn = {n}: scelta p = {s['p']}, lam = {s['lam']:.5f}: A3 {100 * s['A3']:.1f}%, posto di S* {s['posto']}, "
              f"A1 {s['A1']:.3f}, AUC attesa {s['auc_attesa']:.4f}; riferimento p = 4, lam = 0,5: A3 {100 * rif['A3']:.1f}%, "
              f"posto {rif['posto']}, AUC attesa {rif['auc_attesa']:.4f}")
        print(f"{'p':>3} {'lam migliore':>12} {'CZ':>5} {'criterio':>9} {'A3':>6} {'posto':>5} {'A1':>6}")
        for x in per_p:
            print(f"{x['p']:3d} {x['lam']:12.5f} {x['cz']:5d} {x['criterio']:9.5f} {100 * x['A3']:5.1f}% {x['posto']:5d} "
                  f"{x['A1']:6.3f}")


if __name__ == "__main__":
    main()
