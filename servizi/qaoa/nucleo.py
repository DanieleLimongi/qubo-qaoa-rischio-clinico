"""Nucleo del QAOA: vale per qualunque matrice QUBO triangolare superiore.

Contiene cio' che non dipende dal vincolo sul numero di variabili:
- energie di tutte le 2^n configurazioni e hamiltoniana di Ising;
- circuito QAOA (Hadamard, poi per strato RZ, RZZ e RX) e probabilita' esatte senza errori, con un simulatore
  del vettore di stato scritto in NumPy (Qiskit Aer e' il controllo, in verifica.py);
- ricerca degli angoli: griglia sul primo strato, tre percorsi con BFGS, un nuovo strato alla volta (angoli_qubo
  per una matrice qualunque, cardinalita.Problema per la modalita' di selezione);
- rumore sintetico parametrizzato con la calibrazione di ibm_fez (schema di qubit 0/1 e intensita') e modello
  completo di ibm_fez, entrambi simulati sulla matrice densita' con Qiskit Aer. Nel modello completo il
  compilatore sceglie i qubit fisici con il primo circuito e poi gli scambi usano solo i collegamenti fra quei
  qubit, cosi' che il circuito resti su n qubit fisici.

Il codice e' quello delle campagne della tesi (reports/campagne: rilancio_20261112.py, due_angoli.py,
c2c3_schema.py, strati_lambda_fez.py, intensita_errori.py), riunito qui senza cambiare i calcoli. Convenzione dei
bit come in Qiskit: nell'indice di una configurazione il bit q, contato dal meno significativo, e' il qubit q.
"""

from __future__ import annotations

import os
import warnings
from itertools import permutations

import numpy as np
from scipy.optimize import minimize

warnings.filterwarnings("ignore", category=DeprecationWarning)

STRATI_MASSIMI = 6
N_GAMMA, N_BETA = 96, 8          # griglia del primo strato: gamma in [0, 2pi/lambda0), beta in [0, pi)
TOL, PASSO, ITERAZIONI = 1e-5, 1e-6, 200   # BFGS: gradiente massimo, differenze centrali, iterazioni
FILI = int(os.environ.get("FILI", "0"))    # fili di Aer per simulazione, 0 = tutti


# ------------------------------------------------------------------ energie

def energie(Q: np.ndarray, costante: float) -> np.ndarray:
    """L'energia di tutte le 2^n configurazioni; il bit q dell'indice e' il qubit q."""
    n = len(Q)
    indici = np.arange(1 << n, dtype=np.int64)
    x = [((indici >> q) & 1).astype(np.int8) for q in range(n)]
    d = np.full(1 << n, float(costante))
    for i in range(n):
        d += Q[i, i] * x[i]
        for j in range(i + 1, n):
            if Q[i, j]:
                d += Q[i, j] * (x[i] & x[j])
    return d


def ising(Q: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Campi h e accoppiamenti J dell'hamiltoniana di costo, con x = (1 - z)/2."""
    sopra = np.triu(Q, 1)
    return -np.diag(Q) / 2 - (sopra + sopra.T).sum(axis=1) / 4, sopra / 4


# ------------------------------------------------------- circuito senza errori

class Vettore:
    """Probabilita' esatte del QAOA senza errori sul vettore di stato.

    Lo strato applica exp(-i gamma E(x)) con E = EP + EF (penalita' e resto dell'energia, tenuti separati come
    nelle campagne) e poi RX(2 beta) su ogni qubit. d e' l'energia di cui si calcola la media."""

    def __init__(self, d: np.ndarray, EP: np.ndarray, EF: np.ndarray, n: int) -> None:
        self.d, self.EP, self.EF, self.n = d, EP, EF, n

    def prob(self, a: np.ndarray) -> np.ndarray:
        p = len(a) // 2
        g, b = a[:p], a[p:]
        psi = np.full(1 << self.n, (1 << self.n) ** -0.5, dtype=complex)
        for l in range(p):
            psi = psi * np.exp(-1j * (g[l] * self.EP + g[l] * self.EF))
            c, s = np.cos(b[l]), -1j * np.sin(b[l])
            for q in range(self.n):              # RX(2 beta) = exp(-i beta X) sul qubit q
                v = psi.reshape(-1, 2, 1 << q)
                a0, a1 = v[:, 0, :].copy(), v[:, 1, :]
                v[:, 0, :] = c * a0 + s * a1
                v[:, 1, :] = s * a0 + c * a1
        return np.abs(psi) ** 2

    def energia(self, a: np.ndarray) -> float:
        return float(self.prob(a) @ self.d)


def logico(h: np.ndarray, J: np.ndarray, a: np.ndarray):
    """Il circuito QAOA in Qiskit (H, poi per strato RZ, RZZ, RX), senza misure."""
    from qiskit import QuantumCircuit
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


# ------------------------------------------------------------- ricerca degli angoli

def _gradiente(f):
    def fg(a):
        g = np.empty(len(a))
        for j in range(len(a)):
            su, giu = a.copy(), a.copy()
            su[j] += PASSO
            giu[j] -= PASSO
            g[j] = (f(su) - f(giu)) / (2 * PASSO)
        return f(a), g
    return fg


def bfgs(f, partenze) -> tuple[np.ndarray, float, dict]:
    """BFGS da ogni partenza con differenze centrali; si tiene il migliore, mai peggiore della partenza.
    Restituisce gli angoli, l'energia e il motivo dell'arresto con il gradiente finale."""
    migliore, valore, info = None, np.inf, None
    for x0 in partenze:
        x0 = np.asarray(x0, float)
        v0 = f(x0)
        r = minimize(_gradiente(f), x0, jac=True, method="BFGS",
                     options=dict(maxiter=ITERAZIONI, gtol=TOL, norm=np.inf))
        x, e = (r.x, float(r.fun)) if r.fun <= v0 + 1e-12 else (x0, v0)
        if e < valore:
            g = float(np.max(np.abs(r.jac)))
            migliore, valore = x, e
            info = dict(convergente=g <= TOL, gradiente=g, iterazioni=int(r.nit), arresto=str(r.message))
    return migliore, valore, info


def percorsi(f, gamma: np.ndarray, beta: np.ndarray, strati: int) -> dict[int, tuple]:
    """Griglia sul primo strato, i tre punti migliori e tre percorsi fino a `strati` strati; ogni strato nuovo
    parte dall'ultimo ripetuto e da uno strato nullo. A ogni profondita' il percorso di energia minima."""
    punti = sorted((np.array([g, b]) for g in gamma for b in beta), key=f)
    per_p = {p: [] for p in range(1, strati + 1)}
    for x in punti[:3]:
        a, e, info = bfgs(f, [x])
        per_p[1].append((e, a, info))
        for p in range(2, strati + 1):
            q = len(a) // 2
            a, e, info = bfgs(f, [np.concatenate([a[:q], a[q - 1:q], a[q:], a[-1:]]),
                                  np.concatenate([a[:q], [0.0], a[q:], [0.0]])])
            per_p[p].append((e, a, info))
    return {p: min(v, key=lambda t: t[0]) for p, v in per_p.items()}


def angoli_qubo(d: np.ndarray, n: int, strati: int, scala: float) -> dict[int, tuple]:
    """Gli angoli per una matrice QUBO qualunque, senza vincoli: la stessa strategia della modalita' di selezione
    sull'energia media del circuito senza errori, con gamma in [0, 2 pi / scala) e beta in [0, pi) sulla griglia del
    primo strato. `scala` e' il coefficiente della matrice piu' grande in valore assoluto. Restituisce, per ogni
    profondita' fino a `strati`, l'energia media, gli angoli e il motivo dell'arresto di BFGS."""
    f = Vettore(d, np.zeros_like(d), d, n).energia
    return percorsi(f, np.linspace(0, 2 * np.pi / scala, N_GAMMA, endpoint=False),
                    np.linspace(0, np.pi, N_BETA, endpoint=False), strati)


def pulisci(p: np.ndarray) -> np.ndarray:
    p = np.clip(np.asarray(p, float), 0, None)
    return p / p.sum()


# --------------------------------------------------------------- calibrazione

def mediane() -> dict:
    """Errori, durate (in dt), T1 e T2 mediani di ibm_fez, dalla calibrazione del 26/02/2025 (FakeFez)."""
    from qiskit_ibm_runtime.fake_provider import FakeFez
    chip = FakeFez()
    t = chip.target
    valori = lambda nome, campo: [getattr(v, campo) for v in t[nome].values() if v and getattr(v, campo) is not None]  # noqa: E731
    errore = lambda nome: float(np.median(valori(nome, "error")))  # noqa: E731
    durata = lambda nome: int(round(np.median(valori(nome, "duration")) / chip.dt))  # noqa: E731
    return dict(dt=chip.dt, sx=errore("sx"), x=errore("x"), cz=errore("cz"), lettura=errore("measure"),
                d_sx=durata("sx"), d_x=durata("x"), d_cz=durata("cz"),
                T1=float(np.median([q.t1 for q in t.qubit_properties])),
                T2=float(np.median([min(q.t2, 2 * q.t1) for q in t.qubit_properties])))


def scalate(m: dict, cz: float) -> tuple[dict, float]:
    """Le mediane con gli errori moltiplicati per f e T1, T2 divisi per f, in modo che la CZ valga cz."""
    f = cz / m["cz"]
    return dict(m, sx=m["sx"] * f, x=m["x"] * f, cz=cz, lettura=m["lettura"] * f, T1=m["T1"] / f, T2=m["T2"] / f), f


# ------------------------------------------------------------ rumore sintetico

class Schema:
    """Probabilita' esatte delle misure con il rumore sintetico: errori di ibm_fez sui soli qubit 1 dello schema.

    Circuito tradotto nelle porte native (cz, rz, sx, x) senza vincoli di collegamento, quindi senza scambi, e
    disposto nel tempo (alap) con le durate mediane. SX e X: depolarizzante e rilassamento; CZ con almeno un
    qubit 1: depolarizzante a due qubit e rilassamento sui qubit 1; attese: rilassamento; lettura: inversione
    simmetrica applicata alle probabilita' esatte. Gli errori medi delle porte sono quelli misurati."""

    def __init__(self, uno: tuple[int, ...], m: dict) -> None:
        import qiskit.quantum_info as qi
        from qiskit.circuit import Delay
        from qiskit.transpiler import InstructionDurations, PassManager
        from qiskit.transpiler.passes import ALAPScheduleAnalysis, PadDelay, TimeUnitConversion
        from qiskit_aer import AerSimulator
        from qiskit_aer.noise import NoiseModel, RelaxationNoisePass, depolarizing_error, thermal_relaxation_error
        self._qi, self._dep, self._ril = qi, depolarizing_error, thermal_relaxation_error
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
        if FILI:
            self.sim.set_options(max_parallel_threads=FILI)
        e = m["lettura"]
        self.lettura = [np.array([[1 - e, e], [e, 1 - e]]) if u else np.eye(2) for u in uno]

    def errore(self, misurato: float, qubit: list[int], durata: int):
        """Depolarizzante seguito dal rilassamento sui qubit 1, con errore medio della porta = misurato."""
        ril = None
        for q in qubit:
            t1, t2 = (self.m["T1"], self.m["T2"]) if self.uno[q] else (np.inf, np.inf)
            r = self._ril(t1, t2, durata * self.m["dt"])
            ril = r if ril is None else ril.expand(r)
        f, dim = self._qi.average_gate_fidelity(ril), 2 ** len(qubit)
        return self._dep(dim * (misurato - (1 - f)) / (dim * f - 1), len(qubit)).compose(ril)

    def errore_medio(self) -> dict:
        """Errore medio delle porte del modello, per il controllo: SX su un qubit 1, CZ fra due 1, fra 1 e 0."""
        prova = Schema((1, 1, 0), self.m)
        medio = lambda mis, qubit, durata: 1 - self._qi.average_gate_fidelity(prova.errore(mis, qubit, durata))  # noqa: E731
        return dict(sx=medio(self.m["sx"], [0], self.m["d_sx"]), cz_11=medio(self.m["cz"], [0, 1], self.m["d_cz"]),
                    cz_10=medio(self.m["cz"], [0, 2], self.m["d_cz"]))

    def prob(self, qc) -> tuple[np.ndarray, int]:
        from qiskit import transpile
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


# ------------------------------------------------------- modello completo di ibm_fez

def limitato(t0, fisici):
    """Il bersaglio del chip con le porte a due qubit soltanto fra i qubit fisici indicati; porte a un qubit,
    durate ed errori restano quelli del chip."""
    from qiskit.transpiler import Target
    t = Target(description="ibm_fez limitato alla disposizione", num_qubits=t0.num_qubits, dt=t0.dt,
               granularity=t0.granularity, min_length=t0.min_length, pulse_alignment=t0.pulse_alignment,
               acquire_alignment=t0.acquire_alignment, qubit_properties=t0.qubit_properties,
               concurrent_measurements=t0.concurrent_measurements)
    dentro = set(fisici)
    for nome in t0.operation_names:
        op = t0.operation_from_name(nome)
        if isinstance(op, type):                      # istruzioni di controllo, valide su tutti i qubit
            t.add_instruction(op, name=nome)
        else:
            t.add_instruction(op, {q: pr for q, pr in t0[nome].items()
                                   if q is None or len(q) < 2 or set(q) <= dentro}, name=nome)
    return t


class Fez:
    """Probabilita' esatte sul modello completo di ibm_fez: collegamenti reali con gli scambi, errori di ogni qubit
    e di ogni coppia (NoiseModel.from_backend), matrice di lettura di ogni qubit. Il compilatore sceglie i qubit
    fisici con il primo circuito, sul chip intero; poi la disposizione resta fissa e gli scambi usano soltanto i
    collegamenti fra quei qubit, cosi' che il circuito resti su n qubit fisici."""

    def __init__(self, disposizione: list[int] | None = None) -> None:
        """Con `disposizione` i qubit fisici sono gia' fissati, per esempio da un calcolo precedente."""
        from qiskit_aer import AerSimulator
        from qiskit_aer.noise import NoiseModel
        from qiskit_aer.noise.device import basic_device_readout_errors
        from qiskit_ibm_runtime.fake_provider import FakeFez
        self.chip = FakeFez()
        self.sim = AerSimulator(method="density_matrix", noise_model=NoiseModel.from_backend(self.chip))
        if FILI:
            self.sim.set_options(max_parallel_threads=FILI)
        self.lettura = {q[0]: np.asarray(e.probabilities)
                        for q, e in basic_device_readout_errors(target=self.chip.target)}
        self.disposizione = None if disposizione is None else [int(q) for q in disposizione]
        self.bersaglio = None if disposizione is None else limitato(self.chip.target, self.disposizione)

    def fissa(self, qc) -> list[int]:
        """La disposizione: i qubit fisici che il compilatore sceglie per il primo circuito, sul chip intero."""
        if self.disposizione is None:
            from qiskit import transpile
            tq = transpile(qc, backend=self.chip, optimization_level=3, seed_transpiler=1,
                           scheduling_method="alap")
            self.disposizione = tq.layout.initial_index_layout(filter_ancillas=True)
            self.bersaglio = limitato(self.chip.target, self.disposizione)
        return list(self.disposizione)

    def compilato(self, qc):
        """Il circuito tradotto per il chip, sulla disposizione fissata e con i soli collegamenti fra i suoi qubit."""
        from qiskit import transpile
        self.fissa(qc)
        return transpile(qc, target=self.bersaglio, optimization_level=3, seed_transpiler=1,
                         initial_layout=self.disposizione, scheduling_method="alap")

    def tradotto(self, qc):
        tq = self.compilato(qc)
        attivi = {tq.find_bit(x).index for ins in tq.data if ins.operation.name != "delay" for x in ins.qubits}
        pulito = tq.copy_empty_like()
        for ins in tq.data:
            if ins.operation.name != "delay" or {tq.find_bit(x).index for x in ins.qubits} <= attivi:
                pulito.append(ins)
        finali = tq.layout.final_index_layout()
        pulito.save_probabilities(qubits=list(finali))
        return pulito, finali, sum(1 for ins in tq.data if ins.operation.name == "cz")

    def prob(self, qc) -> tuple[np.ndarray, int]:
        tq, finali, cz = self.tradotto(qc)
        p = np.clip(np.asarray(self.sim.run(tq).result().data()["probabilities"]), 0, None)
        n = qc.num_qubits
        t = p.reshape([2] * n)
        for i, q in enumerate(finali):          # il bit i dell'indice e' il qubit logico i: asse n-1-i
            k = n - 1 - i
            t = np.moveaxis(np.tensordot(t, self.lettura.get(q, np.eye(2)), axes=([k], [0])), -1, k)
        p = t.reshape(-1)
        return p / p.sum(), cz
