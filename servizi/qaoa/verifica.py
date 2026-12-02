"""Verifica del microservizio 3 (QAOA).

1. Nucleo, in locale, su matrici QUBO casuali: l'energia di ogni configurazione coincide con la diagonale
   dell'hamiltoniana di Ising; le probabilita' del simulatore NumPy coincidono con quelle di Qiskit Aer; con lo schema
   tutto a 0 il circuito tradotto e disposto nel tempo da' le stesse probabilita' senza scambi; gli errori medi delle
   porte del modello sono quelli della calibrazione, anche con l'intensita' scalata; gli indicatori coincidono con due
   casi calcolati a mano; senza errori l'energia non peggiora con gli strati.
2. Generalita' (punto 26 della revisione), con il servizio acceso:
   - /nucleo su QUBO casuali senza vincolo: le energie delle configurazioni coincidono con quelle di
     un'enumerazione indipendente, l'energia media e' inferiore a quella dell'estrazione uniforme, la stessa matrice
     scritta simmetrica da' lo stesso risultato, e con il rumore sintetico le probabilita' cambiano;
   - /esegui su un QUBO indipendente dalla tesi, la scelta di k titoli fra n con il vincolo come penalita': il
     servizio restituisce l'ottimo trovato per enumerazione.
3. Riproduzione della tesi (con --esperimenti): C1, C2, la permutazione peggiore di C3 (A3, V_var e V_qub), C4 con
   la CZ allo 0,3% e la scelta del peso sul modello completo di ibm_fez alla profondita' scelta, contro i risultati
   della regia (reports/esperimenti_tesi), a 5 e 10 variabili e con --dodici anche a 12. I numeri devono coincidere.
4. Collegamento limitato (con --esperimenti, in locale): la disposizione che il compilatore sceglie per il primo
   circuito e' quella della regia; dei 162 circuiti della scelta di strati e peso (54 per dimensione), i 144 con 1-6
   strati a 5 e 10 variabili e 1-4 a 12, compilati per ibm_fez sulla disposizione della regia, sono identici
   istruzione per istruzione con il chip intero e con i soli collegamenti fra i qubit della disposizione; a 12
   variabili con 5 e 6 strati il circuito resta su 12 qubit fisici, con le CZ dei risultati.

Dalla radice del progetto, con il servizio acceso (in Docker o in locale):
    .venv/bin/python servizi/qaoa/verifica.py --url http://localhost:8003 \
        --esperimenti reports/esperimenti_tesi [--dodici]
"""

from __future__ import annotations

import argparse
import itertools
import json
import sys
import time
import urllib.request
from math import comb
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cardinalita import Problema, candidati  # noqa: E402
from nucleo import Fez, Schema, Vettore, energie, ising, logico, mediane, scalate  # noqa: E402

ESITO = []
SCHEMA = (0, 0, 1, 1, 0)                                 # qubit con gli errori, ripetuto: come nella regia


def controlla(nome: str, ok: bool, dettaglio: str = "") -> None:
    ESITO.append(bool(ok))
    print(f"[{'ok' if ok else 'NO'}] {nome}" + (f": {dettaglio}" if dettaglio else ""), flush=True)


def chiama(url: str, percorso: str, corpo: dict) -> dict:
    req = urllib.request.Request(url + percorso, data=json.dumps(corpo).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3 * 3600) as r:
        return json.loads(r.read())


def leggi(percorso: Path):
    return json.loads(percorso.read_text())


def schema(n: int) -> list[int]:
    return [SCHEMA[i % len(SCHEMA)] for i in range(n)]


# ------------------------------------------------------------------ 1. nucleo

def nucleo() -> None:
    rng = np.random.default_rng(1)
    n = 6
    Q = np.triu(rng.normal(size=(n, n)))
    c = 0.7
    d = energie(Q, c)
    h, J = ising(Q)
    z = 1 - 2 * ((np.arange(1 << n)[:, None] >> np.arange(n)) & 1)
    diag = (c + Q.diagonal().sum() / 2 + np.triu(Q, 1).sum() / 4 + z @ h
            + np.einsum("si,ij,sj->s", z, np.triu(J, 1), z))
    controlla("energie = diagonale dell'hamiltoniana di Ising", np.abs(d - diag).max() < 1e-12,
              f"scarto {np.abs(d - diag).max():.1e}")

    from qiskit_aer import AerSimulator
    a = rng.uniform(0, np.pi, 4)
    qc = logico(h, J, a)
    qc.save_probabilities()
    aer = np.asarray(AerSimulator(method="statevector").run(qc).result().data()["probabilities"])
    mio = Vettore(d, np.zeros_like(d), d, n).prob(a)
    controlla("simulatore NumPy = Qiskit Aer, senza errori", np.abs(mio - aer).max() < 1e-12,
              f"scarto {np.abs(mio - aer).max():.1e}")

    m = mediane()
    zero = Schema((0,) * n, m)
    pr, cz = zero.prob(logico(h, J, a))
    massimo = 2 * 2 * int(np.count_nonzero(np.triu(J, 1)))
    controlla("schema tutto a 0, circuito tradotto = senza errori, senza scambi",
              np.abs(pr - mio / mio.sum()).max() < 1e-8 and cz <= massimo,
              f"scarto {np.abs(pr - mio / mio.sum()).max():.1e}, CZ {cz} (al massimo {massimo})")

    for nome, mm in (("calibrazione", m), ("CZ allo 0,2%", scalate(m, 0.002)[0])):
        e = Schema((1, 0), mm).errore_medio()
        ok = all(abs(e[k] - v) < 1e-9 for k, v in (("sx", mm["sx"]), ("cz_11", mm["cz"]), ("cz_10", mm["cz"])))
        controlla(f"errori medi delle porte = valori voluti ({nome})", ok,
                  f"SX {100 * e['sx']:.4f}%, CZ {100 * e['cz_11']:.4f}% e {100 * e['cz_10']:.4f}%")
    sch = Schema((0, 0, 1, 1, 0, 0), m)
    pr1, _ = sch.prob(logico(h, J, a))
    controlla("con lo schema le probabilita' cambiano", np.abs(pr1 - pr).max() > 1e-4,
              f"scarto massimo dal circuito senza errori {np.abs(pr1 - pr).max():.1e}")

    # indicatori a mano: n = 4, k = 2, 6 sottoinsiemi validi
    Q4 = np.diag([-1.0, -0.5, -0.2, 0.0])
    pb = Problema(Q4, 0.0, 2, 1.0, 0.0)
    tutto = np.zeros(16)
    tutto[0b0011] = 1.0                                  # tutta la probabilita' sull'ottimo {0, 1}
    r = pb.indicatori(tutto, 100, 50, 0)
    controlla("indicatori, tutto sull'ottimo: A1 = A2 = A3 = 1", r["A1"] == r["A2"] == r["A3"] == 1.0
              and pb.qubit(pb.j) == [0, 1], f"A1 {r['A1']}, A2 {r['A2']}, A3 {r['A3']}")
    r = pb.indicatori(np.full(16, 1 / 16), 10**6, 50, 0)
    controlla("indicatori, misure uniformi: A1 = 6/16, A2 = 1/6, m = 1",
              abs(r["A1"] - 6 / 16) < 1e-12 and abs(r["A2"] - 1 / 6) < 1e-12 and pb.m == 1,
              f"A1 {r['A1']:.4f}, A2 {r['A2']:.4f}, m {pb.m}")
    controlla("candidati m: 1 con C(5,3), 3 con C(10,3) e C(12,3)",
              (candidati(5, 3), candidati(10, 3), candidati(12, 3)) == (1, 3, 3))

    # uno strato in piu' non peggiora l'energia senza errori (lo strato nuovo puo' partire nullo)
    Qc, cc, lam0, limite, _ = portafoglio(6, 2, 3)
    pc = Problema(Qc, cc, 2, lam0, limite)
    e = [v[0] for _, v in sorted(pc.angoli_primo_peso(4).items())]
    controlla("senza errori l'energia non peggiora con gli strati", all(b <= a + 1e-12 for a, b in zip(e, e[1:])),
              "energie da 1 a 4 strati " + ", ".join(f"{x:.5f}" for x in e))


# ------------------------------------------------------------- 2. generalita'

def nucleo_servizio(url: str) -> None:
    """/nucleo su QUBO casuali senza vincolo, contro un'enumerazione scritta a parte."""
    for seme, n, p in ((11, 6, 2), (12, 8, 3)):
        rng = np.random.default_rng(seme)
        Q = np.triu(rng.normal(size=(n, n)))
        c = float(rng.normal())
        stati = ((np.arange(1 << n)[:, None] >> np.arange(n)) & 1).astype(float)
        E = np.einsum("si,ij,sj->s", stati, Q, stati) + c
        t = time.time()
        r = chiama(url, "/nucleo", dict(matrice=Q.tolist(), costante=c, strati=p, migliori=1 << n))
        conf = r["configurazioni"]
        scarto = max(abs(x["energia"] - E[x["indice"]]) for x in conf)
        qubit = all(x["qubit"] == [q for q in range(n) if x["indice"] >> q & 1] for x in conf)
        controlla(f"/nucleo, {n} qubit e {p} strati: energie = enumerazione",
                  len(conf) == 1 << n and scarto < 1e-12 and qubit and abs(r["energia_minima"] - E.min()) < 1e-12,
                  f"{len(conf)} configurazioni, scarto {scarto:.1e}, {time.time() - t:.1f} s")
        pr = np.asarray(r["probabilita"])
        media = float(pr @ E)
        controlla(f"/nucleo, {n} qubit: energia media sotto quella dell'estrazione uniforme",
                  r["energia_media"] < E.mean() and abs(r["energia_media"] - media) < 1e-9
                  and abs(r["energia_uniforme"] - E.mean()) < 1e-12 and abs(pr.sum() - 1) < 1e-9,
                  f"media {r['energia_media']:.4f} contro {E.mean():.4f}, minimo {E.min():.4f}; probabilita' del "
                  f"minimo {pr[int(E.argmin())]:.3f} contro {1 / 2 ** n:.3f}")
        simmetrica = (Q + Q.T) / 2                       # x^T M x: ogni coppia meta' sopra e meta' sotto
        r2 = chiama(url, "/nucleo", dict(matrice=simmetrica.tolist(), costante=c, strati=p, migliori=1 << n))
        diff = float(np.abs(np.asarray(r2["probabilita"]) - pr).max())
        controlla(f"/nucleo, {n} qubit: la stessa matrice scritta simmetrica da' lo stesso risultato", diff < 1e-12,
                  f"scarto delle probabilita' {diff:.1e}")
    r3 = chiama(url, "/nucleo", dict(matrice=Q.tolist(), costante=c, strati=p, errori=dict(schema=schema(n)),
                                     migliori=5))
    diff = float(np.abs(np.asarray(r3["probabilita"]) - pr).max())
    controlla(f"/nucleo con il rumore sintetico ({n} qubit): stessi angoli, probabilita' diverse",
              r3["cz"] > 0 and diff > 1e-4 and abs(r3["energia_media_senza_errori"] - r["energia_media"]) < 1e-12
              and abs(sum(r3["probabilita"]) - 1) < 1e-9,
              f"CZ {r3['cz']}, scarto dalle probabilita' senza errori {diff:.1e}, energia media "
              f"{r3['energia_media']:.4f} (senza errori {r['energia_media']:.4f})")


def portafoglio(n: int, k: int, seme: int) -> tuple[np.ndarray, float, float, float, list[int]]:
    """Scelta di k titoli fra n: minimizza rischio - rendimento, con il vincolo come penalita' lambda0 (sum x - k)^2.
    lambda0 supera il guadagno massimo di una violazione di un titolo (Lucas 2014), con un margine 1,5."""
    rng = np.random.default_rng(seme)
    mu = rng.uniform(0.02, 0.12, n)
    A = rng.normal(size=(n, n))
    S = A @ A.T / n * 0.01
    f = np.diag(S - np.diag(mu)).copy()                  # x_i^2 = x_i: diagonale sigma_ii - mu_i
    Q = np.diag(f) + 2 * np.triu(S, 1)
    lam0 = 1.5 * max(np.abs(f).max() + np.abs(2 * np.triu(S, 1) + 2 * np.tril(S, -1)).sum(1).max(), 1e-9)
    Qp = Q + lam0 * (np.diag(np.full(n, 1.0 - 2 * k)) + 2 * np.triu(np.ones((n, n)), 1))
    costante = lam0 * k * k
    valide = [c for c in itertools.combinations(range(n), k)]
    e = [sum(Q[i, i] for i in c) + sum(Q[i, j] for i, j in itertools.combinations(c, 2)) for c in valide]
    limite = float(max(e))                               # il valore piu' alto di un sottoinsieme valido
    return Qp, costante, lam0, limite, list(valide[int(np.argmin(e))])


def generalita(url: str) -> None:
    nucleo_servizio(url)
    n, k = 8, 3
    Q, c, lam0, limite, ottimo = portafoglio(n, k, 7)
    d = energie(Q, c)
    pop = np.array([bin(i).count("1") for i in range(1 << n)])
    minimo = int(np.argmin(d))
    controlla("portafoglio: il minimo su tutte le 2^n configurazioni ha k titoli (vincolo rispettato)",
              pop[minimo] == k, f"{pop[minimo]} titoli")
    corpo = dict(matrice=Q.tolist(), costante=c, k=k, peso_vincolo=lam0, limite=limite, strati=3)
    t = time.time()
    r = chiama(url, "/esegui", corpo)
    caso = comb(n, k)
    controlla("portafoglio senza errori: il servizio restituisce l'ottimo enumerato",
              r["ottimo"] == ottimo and r["A3"] > r["caso"]["A3"],
              f"ottimo {r['ottimo']} (enumerato {ottimo}), A1 {r['A1']:.3f} (caso {caso / 2 ** n:.3f}), "
              f"A2 {r['A2']:.3f} (caso {1 / caso:.3f}), A3 {100 * r['A3']:.1f}% (caso {100 * r['caso']['A3']:.1f}%), "
              f"peso {r['peso']:.4f}, {time.time() - t:.0f} s")
    r2 = chiama(url, "/esegui", corpo | dict(errori=dict(schema=[0, 0, 1, 1, 0, 0, 0, 1])))
    controlla("portafoglio con il rumore sintetico: risposta completa", r2["ottimo"] == ottimo and r2["cz"] > 0,
              f"A1 {r2['A1']:.3f}, A2 {r2['A2']:.3f}, A3 {100 * r2['A3']:.1f}%, CZ {r2['cz']}")


# ---------------------------------------------------------- 3. riproduzione

def distanza(a: dict, b: dict) -> float:
    """Distanza di variazione totale fra due distribuzioni sui sottoinsiemi validi."""
    return 0.5 * sum(abs(a.get(s, 0.0) - b.get(s, 0.0)) for s in set(a) | set(b))


def per_qubit(r: dict) -> dict:
    return {tuple(x["qubit"]): x["probabilita"] for x in r["distribuzione"]}


def per_variabile(r: dict, variabili: list[str]) -> dict:
    return {frozenset(variabili[q] for q in x["qubit"]): x["probabilita"] for x in r["distribuzione"]}


def uguale(r: dict, atteso: dict) -> bool:
    return (abs(r["peso"] - atteso["lam"]) < 1e-12 and abs(r["A1"] - atteso["A1"]) < 1e-9
            and abs(r["A2"] - atteso["p_ottimo"]) < 1e-9 and r["A3"] == atteso["A3"]
            and r["posto_ottimo"] == atteso["posto"])


def riproduzione(url: str, cartella: Path, dimensioni: tuple[int, ...]) -> None:
    for n in dimensioni:
        ist = leggi(cartella / f"istanze_n{n}.json")
        rif = ist["configurazioni"][0]                   # C2: la disposizione di riferimento, senza permutazione
        q = rif["qubo"]
        st = {(x["p"], x["d"]): x for x in leggi(cartella / f"strati_n{n}.json")}
        scelto = next(x for x in st.values() if x.get("scelto"))
        p = scelto["p"]
        base = dict(matrice=q["matrice"], costante=q["costante"], k=3, peso_vincolo=q["peso_vincolo"],
                    limite=ist["alfa"], strati=p)
        righe = leggi(cartella / f"errori_n{n}.json")    # C2, poi le nove permutazioni di C3
        assert righe[0]["permutazione"] == "C2" and righe[0]["schema"] == schema(n)

        t = time.time()
        atteso = leggi(cartella / f"c1_n{n}.json")["c1"]
        r = chiama(url, "/esegui", base)
        controlla(f"n = {n}, C1 come nella tesi", uguale(r, atteso),
                  f"peso {r['peso']:.5f}, A1 {r['A1']:.4f}, A2 {r['A2']:.4f}, A3 {100 * r['A3']:.2f}% (tesi "
                  f"{100 * atteso['A3']:.2f}%), posto {r['posto_ottimo']}, {time.time() - t:.0f} s")
        a = np.array(r["angoli_gamma"] + r["angoli_beta"])
        scarto = float(np.abs(a - np.array(st[(p, r["d"])]["angoli"])).max())
        controlla(f"n = {n}, angoli come nella tesi", scarto < 1e-9, f"scarto {scarto:.1e}")

        t = time.time()
        c2 = chiama(url, "/esegui", base | dict(errori=dict(schema=schema(n))))
        controlla(f"n = {n}, C2 come nella tesi", uguale(c2, righe[0]),
                  f"peso {c2['peso']:.5f}, A3 {100 * c2['A3']:.2f}% (tesi {100 * righe[0]['A3']:.2f}%), posto "
                  f"{c2['posto_ottimo']}, {time.time() - t:.0f} s")
        gia = dict(peso=c2["peso"], angoli=c2["angoli_gamma"] + c2["angoli_beta"])

        peggiore = min(righe[1:], key=lambda x: x["A3"])
        conf = next(x for x in ist["configurazioni"] if x["nome"] == peggiore["permutazione"])
        t = time.time()
        r = chiama(url, "/esegui", base | gia | dict(matrice=conf["qubo"]["matrice"], costante=conf["qubo"]["costante"],
                                                    errori=dict(schema=schema(n))))
        v_var = distanza(per_variabile(r, conf["qubo"]["variabili_per_qubit"]),
                         per_variabile(c2, q["variabili_per_qubit"]))
        v_qub = distanza(per_qubit(r), per_qubit(c2))
        controlla(f"n = {n}, C3 {peggiore['permutazione']} con peso e angoli di C2",
                  uguale(r, peggiore) and abs(v_var - peggiore["V_var"]) < 1e-9
                  and abs(v_qub - peggiore["V_qub"]) < 1e-9,
                  f"A3 {100 * r['A3']:.2f}% (tesi {100 * peggiore['A3']:.2f}%), V_var {v_var:.3f}, V_qub {v_qub:.3f} "
                  f"(tesi {peggiore['V_var']:.3f}, {peggiore['V_qub']:.3f}), {time.time() - t:.0f} s")

        atteso = leggi(cartella / f"c4_n{n}_cz3.json")[0]
        t = time.time()
        r = chiama(url, "/esegui", base | gia | dict(errori=dict(schema=schema(n), cz=atteso["intensita_cz"])))
        controlla(f"n = {n}, C4 con la CZ allo 0,3% con peso e angoli di C2", uguale(r, atteso),
                  f"A3 {100 * r['A3']:.2f}% (tesi {100 * atteso['A3']:.2f}%), {time.time() - t:.0f} s")

        t = time.time()
        rs = chiama(url, "/strati", base | dict(coppie=[(p, d) for d in range(9)]))
        scarto = max(abs(x["criterio"] - st[(x["strati"], x["d"])]["criterio"]) for x in rs["coppie"])
        cz = all(x["cz"] == st[(x["strati"], x["d"])]["cz"] for x in rs["coppie"])
        disp = leggi(cartella / f"disposizione_n{n}.json")["qubit_fisici"]
        controlla(f"n = {n}, modello completo di ibm_fez a {p} strati come nella tesi",
                  scarto < 1e-12 and cz and abs(rs["scelta"]["peso"] - scelto["lam"]) < 1e-12
                  and rs["disposizione"] == disp,
                  f"scarto del criterio {scarto:.1e}, CZ uguali {cz}, peso migliore {rs['scelta']['peso']:.5f} "
                  f"(tesi {scelto['lam']:.5f}), disposizione uguale {rs['disposizione'] == disp}, "
                  f"{time.time() - t:.0f} s")


# --------------------------------------------------- 4. collegamento limitato

def firma(tq) -> list[tuple]:
    return [(i.operation.name, tuple(tq.find_bit(x).index for x in i.qubits),
             tuple(float(v) for v in i.operation.params)) for i in tq.data]


def collegamento(cartella: Path) -> None:
    from qiskit import transpile
    totale = 0
    for n, strati in ((5, range(1, 7)), (10, range(1, 7)), (12, range(1, 7))):
        t = time.time()
        ist = leggi(cartella / f"istanze_n{n}.json")
        q = ist["configurazioni"][0]["qubo"]
        pb = Problema(np.array(q["matrice"]), q["costante"], 3, q["peso_vincolo"], ist["alfa"])
        disp = leggi(cartella / f"disposizione_n{n}.json")["qubit_fisici"]
        angoli = {(x["p"], x["d"]): np.array(x["angoli"]) for x in leggi(cartella / f"angoli_n{n}.json")}
        primo = Fez().fissa(pb.circuito(angoli[(1, 0)], pb.lam0))
        controlla(f"n = {n}: la disposizione scelta con il primo circuito e' quella della regia", primo == disp,
                  f"{primo}")
        fez = Fez(disposizione=disp)
        kw = dict(optimization_level=3, seed_transpiler=1, initial_layout=disp, scheduling_method="alap")
        nuovi = ({(x["p"], x["d"]): x["cz"] for x in leggi(cartella / "strati_n12.json") if x["p"] >= 5}
                 if n == 12 else {})
        uguali, provati, su_n, cz_ok = 0, 0, True, True
        for (p, d), a in sorted(angoli.items()):
            if p not in strati:
                continue
            qc = pb.circuito(a, pb.lam(d))
            limitato = fez.compilato(qc)
            usati = {limitato.find_bit(x).index for i in limitato.data if i.operation.name != "delay"
                     for x in i.qubits}
            su_n &= len(usati) == n
            if (p, d) in nuovi:                          # 12 variabili, 5 e 6 strati: calcolati solo cosi'
                cz_ok &= limitato.count_ops().get("cz", 0) == nuovi[(p, d)]
                continue
            provati += 1
            uguali += firma(transpile(qc, backend=fez.chip, **kw)) == firma(limitato)
        totale += uguali
        controlla(f"n = {n}: circuiti identici con il chip intero e con il collegamento limitato",
                  uguali == provati and su_n and cz_ok,
                  f"{uguali} su {provati}; tutti su {n} qubit fisici: {su_n}"
                  + (f"; 5 e 6 strati con le CZ dei risultati: {cz_ok}" if nuovi else "") + f"; {time.time() - t:.0f} s")
    controlla("circuiti identici con il chip intero e con il collegamento limitato: 144", totale == 144, f"{totale}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", default="http://localhost:8003")
    ap.add_argument("--esperimenti", type=Path, help="cartella dei risultati della regia (reports/esperimenti_tesi)")
    ap.add_argument("--dodici", action="store_true", help="riproduzione anche a 12 variabili (circa 15 minuti)")
    a = ap.parse_args()
    t0 = time.time()
    print("1. Nucleo", flush=True)
    nucleo()
    print("\n2. Generalita'", flush=True)
    generalita(a.url)
    if a.esperimenti:
        print("\n3. Riproduzione della tesi", flush=True)
        riproduzione(a.url, a.esperimenti, (5, 10, 12) if a.dodici else (5, 10))
        print("\n4. Collegamento limitato ai qubit della disposizione", flush=True)
        collegamento(a.esperimenti)
    print(f"\n{sum(ESITO)}/{len(ESITO)} controlli superati in {time.time() - t0:.0f} s")
    sys.exit(0 if all(ESITO) else 1)


if __name__ == "__main__":
    main()
