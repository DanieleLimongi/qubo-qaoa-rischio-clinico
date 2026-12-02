"""Il QAOA sulla matrice QUBO, con il regolatore K3 (errori dei qubit).

DAL QUBO AL CIRCUITO
--------------------
Il QUBO e' scritto su x in {0,1}^n, il circuito su spin z = 1 - 2x. Sostituendo
x = (1 - z)/2 l'energia diventa l'hamiltoniana di costo

    H = costante' + sum_i h_i Z_i + sum_{i<j} J_ij Z_i Z_j
    h_i  = -Q_ii/2 - (1/4) sum_{j != i} Q_ij
    J_ij =  Q_ij/4

come in src/qaoa_circuito.py. Il circuito parte dalla sovrapposizione uniforme
|+>^n e applica p strati: RZ(2 gamma h_i) su ogni qubit e RZZ(2 gamma J_ij) su
ogni coppia, che insieme fanno exp(-i gamma H) a meno di una fase globale, poi
RX(2 beta) su ogni qubit, il mescolamento standard. Dove un coefficiente e'
nullo la porta non c'e'. Il qubit q e' il bit q dell'indice di una
configurazione, come in Qiskit.

K3: ERRORI DEI QUBIT
--------------------
Un canale depolarizzante per qubit: dopo ogni porta che agisce sul qubit q, con
probabilita' eps_q lo stato del qubit e' sostituito da quello completamente
casuale. Nelle porte a due qubit ciascuno dei due subisce il proprio errore. Con
gli errori il circuito si simula sulla matrice densita' (Qiskit Aer), che da'
le probabilita' esatte delle configurazioni: il caso entra solo nelle misure.

ANGOLI
------
Con uno strato gli angoli sono due: griglia di N_GAMMA valori di gamma in
[0, 2pi/lam) e 8 di beta in [0, pi), poi BFGS dai tre punti migliori. lam e' il
peso del vincolo, che arriva dal QUBO: la penalita', parte dominante
dell'energia, ha periodo 2pi/lam in gamma, e con lam = 0,5 l'intervallo e'
[0, 4pi). Senza lam l'intervallo e' [0, 2pi). N_GAMMA viene dalla verifica di
convergenza del 30/10: il doppio del numero minimo di valori che trova sempre lo
stesso minimo. Dai tre punti della griglia si mantengono tre percorsi ideali,
fino a sei strati. Ogni percorso avanza dal proprio risultato precedente:
BFGS prova sia l'ultimo strato ripetuto sia il nuovo strato nullo. La seconda
partenza riproduce il circuito precedente e conserva la sua energia come
candidato. Si sceglie il percorso di energia minima alla profondita' richiesta.
Con gli errori la garanzia non vale: le porte dello strato aggiunto portano
errori anche con gli angoli a zero.

Con gli errori la ricerca si fa sul circuito ideale e poi si rifinisce con
BFGS sul circuito con errori, partendo dagli angoli ideali. Con errori deboli
gli angoli migliori restano vicini a quelli ideali (Xue et al. 2021), e a 12
qubit una valutazione con errori costa secondi invece di millisecondi.
Dal controllo del 03/11, BFGS usa differenze centrali sulle probabilita' esatte
e richiede un gradiente massimo non superiore a TOL_GRADIENTE. Il motivo
dell'arresto e il gradiente finale sono registrati; il limite di iterazioni
non viene scambiato per convergenza. La precedente ricerca COBYLA a budget
400 sul circuito ideale e 25 per angolo con errori resta nei risultati storici.

Dal 03/11 la rifinitura con errori si ferma alla tolleranza o dopo
PASSI_CON_ERRORI valutazioni di energia e gradiente, e tiene il punto di
energia minore fra quelli valutati. Il tetto contiene il calcolo: a 12 qubit e
4 strati una valutazione costa circa 5 minuti (17 circuiti, misura del 03/11),
e nella taratura a 10 qubit 25 valutazioni davano il 99% del miglioramento
dell'energia. Il motivo dell'arresto e il gradiente finale sono restituiti; la
ricerca ideale invece deve convergere.

Gli angoli possono anche arrivare gia' pronti: allora non si cercano e si
simula soltanto il circuito. Nelle campagne su K2 con errori le permutazioni
usano gli angoli della configurazione senza permutazione (capitolo 4).

MISURE E INDICATORI
-------------------
Le misure si estraggono dalle probabilita' esatte con un seme. La selezione S_Q
e' la configurazione valida, cioe' con esattamente k qubit a 1, misurata piu'
spesso; a parita' vince quella con l'indice piu' basso. L'ottimo S* si trova
provando tutte le configurazioni valide. Indicatori del capitolo 4:

    A1 valide            quota delle misure valide; a caso C(n,k)/2^n
    A2 eccesso           C(n,k) * (misure uguali a S*) / (misure valide):
                         1 = estrazione a caso fra le valide, C(n,k) = sempre S*
    A3 percentile medio  per ogni misura valida, la quota delle altre
                         configurazioni valide con energia piu' alta, in media
    A4 esito             se S_Q coincide con S*, e la posizione di S_Q per energia

In simulazione le probabilita' sono note in modo esatto: oltre ad A1 e A2
calcolati da esse, si restituisce il gruppo preferito dal circuito, cioe' la
configurazione valida piu' probabile, con la sua posizione per energia. S_Q ne e'
la stima attraverso le misure.

Dalle energie di tutte le configurazioni vengono anche due indicatori del QUBO,
proprieta' della matrice che non dipendono dal circuito:

    Q2 banda utile       quota della scala delle energie occupata dai gruppi validi
    Q3 risoluzione       salto fra il primo e il secondo gruppo valido, sulla stessa scala
"""

from __future__ import annotations

from collections.abc import Iterator
import os

import numpy as np
from qiskit import QuantumCircuit
from qiskit_aer import AerSimulator
from qiskit_aer.noise import NoiseModel, depolarizing_error
from scipy.optimize import minimize

N_GAMMA = 96  # valori di gamma in [0, 2pi/lam): la verifica del 30/10 trova sempre lo stesso
              # minimo da 48 valori a n = 5, 10, 12; se ne usa il doppio
STRATI_MASSIMI = 6
TOL_GRADIENTE = 1e-5
PASSO_GRADIENTE = 1e-6
ITERAZIONI_BFGS = 200
PASSI_CON_ERRORI = 25  # tetto della rifinitura con errori: valutazioni di energia e gradiente

PORTE_UN_QUBIT = ["h", "rz", "rx"]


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


def circuito(h: np.ndarray, J: np.ndarray, angoli: np.ndarray) -> QuantumCircuit:
    """Il circuito QAOA con p = len(angoli)/2 strati, che salva le probabilita'."""
    n, p = len(h), len(angoli) // 2
    coppie = [(i, j) for i in range(n) for j in range(i + 1, n) if J[i, j]]
    qc = QuantumCircuit(n)
    qc.h(range(n))
    for gamma, beta in zip(angoli[:p], angoli[p:]):
        for q in range(n):
            if h[q]:
                qc.rz(2 * gamma * h[q], q)
        for i, j in coppie:
            qc.rzz(2 * gamma * J[i, j], i, j)
        qc.rx(2 * beta, range(n))
    qc.save_probabilities()
    return qc


def modello_rumore(errori: list[float]) -> NoiseModel | None:
    """Il canale depolarizzante di ciascun qubit dopo ogni porta; None senza errori."""
    if not any(errori):
        return None
    m = NoiseModel()
    for q, e in enumerate(errori):
        if e:
            m.add_quantum_error(depolarizing_error(e, 1), PORTE_UN_QUBIT, [q])
    n = len(errori)
    for i in range(n):
        for j in range(i + 1, n):
            if errori[i] or errori[j]:
                # expand: il primo errore agisce sul primo qubit della porta (i), il secondo su j
                doppio = depolarizing_error(errori[i], 1).expand(depolarizing_error(errori[j], 1))
                m.add_quantum_error(doppio, ["rzz"], [i, j])
    return m


class Simulatore:
    """Le probabilita' esatte delle configurazioni, sul circuito ideale o con gli errori."""

    def __init__(self, Q: np.ndarray, errori: list[float]):
        self.h, self.J = ising(Q)
        self.ideale = AerSimulator(method="statevector")
        rumore = modello_rumore(errori)
        self.con_errori = AerSimulator(method="density_matrix", noise_model=rumore) if rumore else None

    def probabilita(self, angoli, errori: bool = True) -> np.ndarray:
        sim = self.con_errori if errori and self.con_errori is not None else self.ideale
        r = sim.run(circuito(self.h, self.J, np.asarray(angoli, float))).result()
        return np.asarray(r.data()["probabilities"], dtype=float)

    def probabilita_molte(self, angoli: np.ndarray, errori: bool = True) -> np.ndarray:
        """Stesso simulatore, piu' circuiti in una chiamata; memoria limitata per il rumore."""
        sim = self.con_errori if errori and self.con_errori is not None else self.ideale
        n = len(self.h)
        memoria_stato = 16 * (4 ** n if sim is self.con_errori else 2 ** n)
        threads = sim.options.max_parallel_threads or os.cpu_count() or 1
        # Quattro matrici di lavoro per circuito, entro circa 512 MiB;
        # a 12 qubit si esegue un circuito alla volta.
        parallele = max(1, min(threads, 16, (512 * 1024 ** 2) // (4 * memoria_stato)))
        circuiti = [circuito(self.h, self.J, a) for a in np.asarray(angoli, float)]
        r = sim.run(circuiti, max_parallel_experiments=parallele).result()
        return np.asarray([r.data(i)["probabilities"] for i in range(len(circuiti))], dtype=float)


def energia_gradiente(sim: Simulatore, d: np.ndarray, angoli: np.ndarray,
                      errori: bool = True, passo: float = PASSO_GRADIENTE) -> tuple[float, np.ndarray]:
    """Energia esatta e gradiente numerico centrale, senza rumore di campionamento."""
    a = np.asarray(angoli, dtype=float)
    punti = np.repeat(a[None, :], 1 + 2 * len(a), axis=0)
    for j in range(len(a)):
        punti[1 + 2 * j, j] += passo
        punti[2 + 2 * j, j] -= passo
    e = sim.probabilita_molte(punti, errori=errori) @ d
    return float(e[0]), (e[1::2] - e[2::2]) / (2 * passo)


class RicercaNonConvergente(RuntimeError):
    """Il budget e' terminato prima del criterio numerico richiesto."""


class _Tetto(Exception):
    """La ricerca ha esaurito le valutazioni concesse."""


def bfgs(sim: Simulatore, d: np.ndarray, partenze, errori: bool = False,
         maxiter: int = ITERAZIONI_BFGS, diagnostica: list | None = None,
         progresso=None, passi: int | None = None) -> tuple[np.ndarray, float, int]:
    """Minimizzazione dell'energia esatta fino a gradiente piccolo.

    Le differenze centrali sono calcolate su probabilita' esatte, non su misure
    campionate. Il conteggio restituito e' quello dei circuiti simulati, inclusi
    quelli necessari per il gradiente. Il limite di iterazioni resta una
    protezione: un arresto per budget non viene trattato come convergenza.
    Con `passi`, ogni partenza fa al piu' quel numero di valutazioni di energia
    e gradiente; al tetto si tiene il punto di energia minore fra quelli valutati.
    """
    if passi is not None and passi < 1:
        raise ValueError("serve almeno una valutazione di energia e gradiente")
    migliore, valore, totale, scelto = None, np.inf, 0, None
    risultati = []
    for j, x0 in enumerate(partenze):
        x0 = np.asarray(x0, float)
        v0 = float(sim.probabilita(x0, errori=errori) @ d)
        contatore, fatti, iterazioni = 1, 0, 0
        visto = None  # il punto valutato con l'energia minore: angoli, energia, gradiente

        def obiettivo(a):
            nonlocal contatore, fatti, visto
            if passi is not None and fatti >= passi:
                raise _Tetto
            e, g = energia_gradiente(sim, d, a, errori=errori)
            contatore += 1 + 2 * len(a)
            fatti += 1
            if visto is None or e < visto[1]:
                visto = (np.array(a, dtype=float), e, g)
            if progresso is not None:
                progresso(dict(energia=e, gradiente_massimo=float(np.max(np.abs(g))),
                               valutazioni_circuiti=contatore, partenza=j))
            return e, g

        def conta(_):
            nonlocal iterazioni
            iterazioni += 1

        try:
            r = minimize(obiettivo, x0, jac=True, method="BFGS", callback=conta,
                         options=dict(maxiter=maxiter, gtol=TOL_GRADIENTE, norm=np.inf))
            x, fun, jac = r.x, r.fun, r.jac
            stato, messaggio, successo = int(r.status), str(r.message), bool(r.success)
            arresto = ("convergenza" if r.success else "limite di iterazioni" if r.status == 1
                       else "altro")
        except _Tetto:
            x, fun, jac = visto
            stato, messaggio, successo = -1, f"tetto di {passi} valutazioni", False
            arresto = "tetto"
        grad = float(np.max(np.abs(jac)))
        convergente = bool(np.isfinite(fun) and np.isfinite(grad) and grad <= TOL_GRADIENTE)
        if convergente:
            arresto = "convergenza"
        # La tolleranza evita di scartare una soluzione convergente per un
        # arrotondamento dell'energia nell'ordine di precisione macchina.
        usa_finale = bool(np.isfinite(fun) and fun <= v0 + 1e-12)
        a, e = (np.asarray(x), float(fun)) if usa_finale else (x0, v0)
        info = dict(metodo="BFGS", successo_scipy=successo, convergente=convergente and usa_finale,
                    arresto=arresto, stato=stato, messaggio=messaggio, iterazioni=iterazioni,
                    limite_iterazioni=maxiter, tetto_valutazioni=passi, valutazioni_funzione_gradiente=fatti,
                    valutazioni_circuiti=contatore, energia_iniziale=v0, energia_finale=e,
                    gradiente_massimo=grad, tolleranza_gradiente=TOL_GRADIENTE,
                    passo_gradiente=PASSO_GRADIENTE, selezionata=False)
        risultati.append(info)
        totale += contatore
        if e < valore:
            migliore, valore, scelto = a.copy(), e, j
    risultati[scelto]["selezionata"] = True
    if diagnostica is not None:
        diagnostica.extend(risultati)
    return migliore, valore, totale


def convergente(diagnostica: list) -> bool:
    return any(r.get("selezionata") and r.get("convergente") for r in diagnostica)


def griglia(f, periodo_gamma: float, n_gamma: int = N_GAMMA, n_beta: int = 8) -> tuple[list[np.ndarray], int]:
    """Scansione dei due angoli di uno strato, gamma in [0, periodo_gamma); i tre punti migliori."""
    punti = []
    for g in np.linspace(0, periodo_gamma, n_gamma, endpoint=False):
        for b in np.linspace(0, np.pi, n_beta, endpoint=False):
            a = np.array([g, b])
            punti.append((f(a), a))
    punti.sort(key=lambda t: t[0])
    return [a for _, a in punti[:3]], len(punti)


def cobyla(f, partenze, maxiter: int, rhobeg: float, tol: float,
           diagnostica: list | None = None) -> tuple[np.ndarray, float, int]:
    """COBYLA da ogni partenza; salva anche il motivo dell'arresto se richiesto.

    `maxiter` e' il numero massimo di valutazioni, non una prova di convergenza.
    Il miglior candidato non e' mai peggiore della partenza.
    """
    migliore, valore, valutazioni = None, np.inf, 0
    for x0 in partenze:
        x0 = np.asarray(x0, float)
        v0 = f(x0)
        valutazioni += 1
        if v0 < valore:
            migliore, valore = x0, v0
        r = minimize(f, x0, method="COBYLA", options=dict(maxiter=maxiter, rhobeg=rhobeg, tol=tol))
        valutazioni += int(r.nfev)
        if diagnostica is not None:
            diagnostica.append(dict(successo=bool(r.success), stato=int(r.status), messaggio=str(r.message),
                                    valutazioni=int(r.nfev), limite_valutazioni=maxiter,
                                    energia_iniziale=float(v0), energia_finale=float(r.fun),
                                    rhobeg=rhobeg, tol=tol))
        if r.fun < valore:
            migliore, valore = np.asarray(r.x, float), float(r.fun)
    return migliore, valore, valutazioni


def interpola(angoli: np.ndarray) -> np.ndarray:
    """Angoli a p strati -> partenza a p+1, ripetendo l'ultimo strato."""
    p = len(angoli) // 2
    g, b = angoli[:p], angoli[p:]
    return np.concatenate([g, g[-1:], b, b[-1:]])


def percorsi_ideali(sim: Simulatore, d: np.ndarray, strati: int, periodo_gamma: float,
                    n_gamma: int = N_GAMMA, riprendi: dict | None = None) -> Iterator[dict]:
    """Tre percorsi deterministici; restituisce ciascuna profondita' senza rifare le precedenti.

    Le due partenze di ogni avanzamento sono cercate separatamente per ciascun
    percorso. Anche se due percorsi convergono allo stesso minimo, restano tre.
    `riprendi` e' un risultato gia' salvato da questa funzione, sullo stesso QUBO.
    """
    if not 1 <= strati <= STRATI_MASSIMI:
        raise ValueError(f"gli strati vanno da 1 a {STRATI_MASSIMI}")

    def ideale(a):
        return float(sim.probabilita(a, errori=False) @ d)

    percorsi, valutazioni, avvii = [], 0, 0
    if riprendi is None:
        partenze, valutazioni = griglia(ideale, periodo_gamma, n_gamma)
        primo = 1
    else:
        primo = int(riprendi["strati"]) + 1
        percorsi = [dict(r, angoli=np.asarray(r["angoli"], dtype=float))
                    for r in riprendi["percorsi"]]
        if len(percorsi) != 3 or any(len(r["angoli"]) != 2 * (primo - 1) for r in percorsi):
            raise ValueError("il punto di ripresa non contiene tre percorsi della profondita' indicata")
        valutazioni, avvii = int(riprendi["valutazioni"]), int(riprendi["avvii"])

    for p in range(primo, strati + 1):
        nuove, v_strato, avvii_strato = [], 0, 0
        for j in range(3):
            if p == 1:
                inizi = [partenze[j]]
            else:
                a = percorsi[j]["angoli"]
                q = p - 1
                inizi = [interpola(a), np.concatenate([a[:q], [0.0], a[q:], [0.0]])]
            diagnostica = []
            angoli, energia, v = bfgs(sim, d, inizi, errori=False, diagnostica=diagnostica)
            nuove.append(dict(percorso=j, angoli=angoli, energia=float(energia), valutazioni=v,
                               diagnostica=diagnostica, convergente=convergente(diagnostica)))
            v_strato += v
            avvii_strato += len(inizi)
        percorsi = nuove
        valutazioni += v_strato
        avvii += avvii_strato
        migliore = min(percorsi, key=lambda r: r["energia"])
        yield dict(strati=p, angoli=migliore["angoli"].copy(), energia=migliore["energia"],
                   percorso=migliore["percorso"], percorsi=percorsi, valutazioni=valutazioni,
                   valutazioni_strato=v_strato, avvii=avvii, avvii_strato=avvii_strato,
                   convergente=migliore["convergente"])


def rifinisci_errori(sim: Simulatore, d: np.ndarray, angoli: np.ndarray,
                    maxiter: int | None = None, diagnostica: list | None = None,
                    progresso=None, passi: int | None = PASSI_CON_ERRORI) -> tuple[np.ndarray, int]:
    """Una sola rifinitura rumorosa, dal vincitore ideale; tutti gli angoli sono liberi.
    Si ferma alla tolleranza o dopo `passi` valutazioni di energia e gradiente."""
    if sim.con_errori is None:
        return np.asarray(angoli, dtype=float).copy(), 0

    migliori, _, valutazioni = bfgs(sim, d, [angoli], errori=True,
                                   maxiter=maxiter if maxiter is not None else ITERAZIONI_BFGS,
                                   diagnostica=diagnostica, progresso=progresso, passi=passi)
    return migliori, valutazioni


def cerca_angoli(sim: Simulatore, d: np.ndarray, strati: int, periodo_gamma: float,
                 n_gamma: int = N_GAMMA) -> tuple[np.ndarray, dict]:
    """Tre percorsi ideali, poi una rifinitura del solo vincitore se ci sono errori.
    La ricerca ideale deve convergere; la rifinitura puo' fermarsi al tetto."""
    for risultato in percorsi_ideali(sim, d, strati, periodo_gamma, n_gamma):
        pass
    if not risultato["convergente"]:
        raise RicercaNonConvergente("Ricerca degli angoli sul circuito ideale non convergente: il gradiente "
                                    f"finale supera {TOL_GRADIENTE:g}. Il risultato non e' una scelta validata.")
    diagnostica = []
    angoli, con_errori = rifinisci_errori(sim, d, risultato["angoli"], diagnostica=diagnostica)
    finale = next((r for r in diagnostica if r["selezionata"]), None)
    return angoli, dict(ideale=risultato["valutazioni"], con_errori=con_errori,
                        passi_con_errori=finale["valutazioni_funzione_gradiente"] if finale else 0,
                        arresto_con_errori=finale["arresto"] if finale else None,
                        gradiente_con_errori=finale["gradiente_massimo"] if finale else None,
                        angoli_dati=False, convergente=finale is None or finale["convergente"],
                        diagnostica_ideale=risultato["percorsi"], diagnostica_con_errori=diagnostica)


def misura(prob: np.ndarray, misure: int, seme: int) -> np.ndarray:
    """Quante volte esce ciascuna configurazione in `misure` misure."""
    prob = np.clip(prob, 0.0, None)
    return np.random.default_rng(seme).multinomial(misure, prob / prob.sum())


def qubit_a_uno(indice: int, n: int) -> list[int]:
    return [q for q in range(n) if indice >> q & 1]


def stringa(indice: int, n: int) -> str:
    """La configurazione come n bit; il primo carattere e' il qubit 0."""
    return "".join("1" if indice >> q & 1 else "0" for q in range(n))


def indicatori(d: np.ndarray, n: int, k: int, conteggi: np.ndarray, prob: np.ndarray) -> dict:
    """Selezione, ottimo e indicatori A1-A4, dalle misure; piu' i valori esatti."""
    peso = np.zeros(1 << n, dtype=np.int64)
    for q in range(n):
        peso += (np.arange(1 << n) >> q) & 1
    valide = np.flatnonzero(peso == k)
    G = len(valide)
    e = d[valide]
    ottimo = int(valide[np.argmin(e)])
    ordinate = np.sort(e)
    # quota delle altre configurazioni valide con energia piu' alta
    percentile = (G - np.searchsorted(ordinate, e, side="right")) / max(G - 1, 1)

    c = conteggi[valide]
    tot = int(c.sum())
    misure = int(conteggi.sum())
    risultato = dict(
        ottimo=qubit_a_uno(ottimo, n), energia_ottimo=float(d[ottimo]),
        misure_valide=tot, selezione=None, pari_merito=0,
        conteggi_validi={stringa(int(v), n): int(x) for v, x in zip(valide, c) if x},
        indicatori=dict(valide=tot / misure, valide_caso=G / (1 << n), eccesso=None,
                        percentile_medio=None, esito=None, posizione=None))
    if tot:
        i = int(np.argmax(c))
        scelta = int(valide[i])
        risultato.update(selezione=qubit_a_uno(scelta, n), pari_merito=int((c == c[i]).sum()) - 1)
        risultato["indicatori"].update(
            eccesso=G * int(conteggi[ottimo]) / tot,
            percentile_medio=float((c * percentile).sum() / tot),
            esito=scelta == ottimo,
            posizione=1 + int((e < d[scelta]).sum()))
    p_valide = float(prob[valide].sum())
    preferito = int(valide[np.argmax(prob[valide])])
    risultato["esatto"] = dict(valide=p_valide,
                               eccesso=G * float(prob[ottimo]) / p_valide if p_valide > 0 else None,
                               preferito=qubit_a_uno(preferito, n),
                               posizione_preferito=1 + int((e < d[preferito]).sum()))
    return risultato


def indicatori_qubo(d: np.ndarray, n: int, k: int) -> dict:
    """Q2 e Q3 dalle energie di tutte le configurazioni; la scala va dalla minima alla media."""
    peso = np.zeros(1 << n, dtype=np.int64)
    for q in range(n):
        peso += (np.arange(1 << n) >> q) & 1
    e = np.sort(d[peso == k])
    scala = float(d.mean() - d.min())
    if scala <= 0:
        return dict(banda_utile=None, risoluzione=None)
    return dict(banda_utile=float(e[-1] - e[0]) / scala, risoluzione=float(e[1] - e[0]) / scala)


def risolvi(Q: np.ndarray, costante: float, errori: list[float], strati: int,
            peso_vincolo: float | None = None, n_gamma: int = N_GAMMA,
            angoli: list[float] | None = None) -> dict:
    """La parte deterministica del QAOA: angoli e probabilita' esatte delle configurazioni.
    Con il peso del vincolo gamma si cerca in [0, 2pi/peso), senza in [0, 2pi).
    Con `angoli` (prima i gamma, poi i beta) la ricerca non si fa."""
    d = energie(Q, costante)
    sim = Simulatore(Q, errori)
    if angoli is None:
        periodo = 2 * np.pi / peso_vincolo if peso_vincolo else 2 * np.pi
        angoli, valutazioni = cerca_angoli(sim, d, strati, periodo, n_gamma)
    else:
        angoli = np.asarray(angoli, dtype=float)
        if angoli.shape != (2 * strati,) or not np.isfinite(angoli).all():
            raise ValueError(f"con {strati} strati servono {2 * strati} angoli finiti, prima i gamma e poi i beta")
        valutazioni = dict(ideale=0, con_errori=0, passi_con_errori=0, arresto_con_errori=None,
                           gradiente_con_errori=None, angoli_dati=True, convergente=None)
    prob = sim.probabilita(angoli)
    return dict(angoli=angoli, prob=prob, energie=d, energia_attesa=float(prob @ d), valutazioni=valutazioni)
