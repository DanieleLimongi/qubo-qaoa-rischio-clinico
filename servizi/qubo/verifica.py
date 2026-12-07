"""Verifica del microservizio QUBO sui dati del caso di studio.

Le variabili sono quelle che il LASSO sceglie con n = 5, 10 e 12, in ordine di
peso, come nei risultati della tesi (reports/esperimenti_tesi/lasso_n*.json;
servizi/lasso/verifica.py controlla che il LASSO le ritrovi). Per ogni n si
prova k = 5, se minore di n, e k pari a meta' di n, con l'ordine ricevuto e con
le permutazioni al 10, 30 e 100%, tre per ampiezza.

1. Rilevanza e ridondanza sono uguali a quelle del codice di ottobre
   (src/qubo_risolutori.py, versione con la correlazione di Pearson) e la
   parte della matrice che viene dall'obiettivo e' uguale a quella di
   src/qubo.py. Il peso del vincolo invece e' quello nuovo (dal 30/10),
   1,5 * max{(1-alfa)/k, 2*alfa/k}, al posto di quello calcolato sui dati.
2. La penalita' funziona: fra tutte le 2^n configurazioni, quella con
   l'energia minima ha esattamente k variabili accese.
3. Ogni permutazione sposta il numero previsto di variabili, le permutazioni
   di una stessa dimensione sono tutte diverse fra loro, anche fra ampiezze
   che spostano lo stesso numero di variabili (repliche numerate di seguito,
   come nel portale), e una seconda richiesta da' la stessa permutazione.
4. La permutazione non cambia il problema: ogni configurazione, letta per nomi
   di variabili, ha la stessa energia nella matrice permutata e in quella con
   l'ordine ricevuto, e il gruppo migliore e la sua energia restano gli stessi.
5. Con --url, il servizio in esecuzione restituisce la stessa matrice e la
   stessa permutazione, e rifiuta le richieste sbagliate. Il servizio lavora sul
   dataset preparato caricato nel servizio Dati con il nome indicato da
   --dataset (predefinito mimic).
6. Con --url, la taratura di alfa (/tara) da' con 5, 10 e 12 variabili gli
   stessi valori dei risultati della tesi (reports/esperimenti_tesi/alfa_n*.json):
   alfa scelto, pari merito e AUC media di ogni valore della griglia.

Dalla radice del progetto:
    .venv/bin/python servizi/qubo/verifica.py
    .venv/bin/python servizi/qubo/verifica.py --url http://localhost:8002
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI))
sys.path.insert(1, str(QUI.parents[1] / "src"))
from matrice import MARGINE, costruisci, ingredienti, limite, permutazione, possibili, spostate  # noqa: E402
from qubo import costruisci as costruisci_ottobre, minimo_esatto  # noqa: E402
from qubo_risolutori import ingredienti as ingredienti_ottobre  # noqa: E402

DATI = Path("data/processed/preparato")
ESPERIMENTI = QUI.parents[1] / "reports/esperimenti_tesi"   # risultati della tesi
DIMENSIONI = (5, 10, 12)
ALFA = 0.5
SEME = 2026
AMPIEZZE = {0: 1, 10: 3, 30: 3, 100: 3}  # ampiezza in percentuale: numero di repliche
TOLLERANZA = 1e-12


def chiedi(url: str, richiesta: dict, percorso: str = "/costruisci") -> tuple[int, dict]:
    corpo = json.dumps(richiesta).encode()
    req = urllib.request.Request(f"{url}{percorso}", data=corpo,
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=3600) as risposta:
            return risposta.status, json.loads(risposta.read())
    except urllib.error.HTTPError as errore:
        return errore.code, json.loads(errore.read())


def tutte_le_energie(Q: np.ndarray, costante: float) -> np.ndarray:
    """L'energia di tutte le 2^n configurazioni; il bit j dell'indice e' la posizione j."""
    n = len(Q)
    stati = ((np.arange(2 ** n)[:, None] >> np.arange(n)) & 1).astype(float)
    return np.einsum("si,ij,sj->s", stati, Q, stati) + costante


def minimo_su_tutte(Q: np.ndarray, costante: float) -> tuple[float, np.ndarray]:
    """Energia minima fra tutte le 2^n configurazioni, e la configurazione che la da'."""
    n = len(Q)
    energie = tutte_le_energie(Q, costante)
    j = int(energie.argmin())
    return float(energie[j]), ((j >> np.arange(n)) & 1).astype(int)


def stessa_energia(Q: np.ndarray, c: float, Qp: np.ndarray, cp: float, perm: np.ndarray) -> float:
    """Scarto massimo fra l'energia di ogni configurazione della matrice permutata, dove il qubit q porta la
    variabile perm[q], e quella della stessa scelta di variabili nella matrice con l'ordine ricevuto."""
    n = len(Q)
    bit = (np.arange(2 ** n)[:, None] >> np.arange(n)) & 1
    stessa_scelta = bit @ (np.int64(1) << perm.astype(np.int64))
    return float(np.abs(tutte_le_energie(Qp, cp) - tutte_le_energie(Q, c)[stessa_scelta]).max())


def si(vero: bool) -> str:
    return "SI" if vero else "NO"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", help="indirizzo del servizio, per esempio http://localhost:8002")
    ap.add_argument("--dataset", default="mimic", help="nome del dataset preparato nel servizio Dati")
    args = ap.parse_args()

    desc = json.loads((DATI / "descrizione.json").read_text())
    esito, etichetta = desc["colonna_esito"], desc["etichette"]
    d = pd.read_parquet(DATI / "sviluppo.parquet")
    candidate = [c for c in d.columns if c not in (esito, desc["colonna_gruppo"])]
    X_tutte = np.ascontiguousarray(d[candidate].to_numpy(dtype=float))
    y = d[esito].to_numpy()
    print(f"{len(d):,} permanenze, {len(candidate)} colonne candidate\n")

    tutto_ok, elenchi = True, {}
    for n in DIMENSIONI:
        nomi = elenchi[n] = json.loads((ESPERIMENTI / f"lasso_n{n}.json").read_text())["variabili"]
        if len(nomi) != n or not set(nomi) <= set(candidate):
            sys.exit(f"le variabili del LASSO con n = {n} non sono {n} colonne del dataset")
        X = np.ascontiguousarray(d[nomi].to_numpy(dtype=float))
        I, R = ingredienti(X, y)
        I_ott, R_ott = ingredienti_ottobre(X, y)["pearson"]
        diff_ingr = max(np.abs(I - I_ott).max(), np.abs(R - R_ott).max())
        print(f"===== n = {n}: le variabili del LASSO, in ordine di peso")
        for j, nome in enumerate(nomi):
            print(f"   {j:2d}  {etichetta[nome]}")

        for k in sorted({kk for kk in (5, n // 2) if 2 <= kk < n}):
            t0 = time.time()
            Q, c, lam = costruisci(I, R, k, ALFA)
            Q_ott, c_ott, g_ott = costruisci_ottobre(I_ott, R_ott, k, ALFA)
            # ottobre usava un peso del vincolo calcolato sui dati: si rimette nella matrice
            # di ottobre il peso nuovo e si confronta la parte che viene dall'obiettivo
            P = np.triu(np.full((n, n), 2.0), 1)
            np.fill_diagonal(P, 1 - 2 * k)
            Q_ott, c_ott = Q_ott + (lam - g_ott) * P, c_ott + (lam - g_ott) * k ** 2
            diff_q = max(np.abs(Q - Q_ott).max(), abs(c - c_ott), abs(lam - MARGINE * limite(k, ALFA)))
            come_ottobre = diff_ingr <= TOLLERANZA and diff_q <= TOLLERANZA

            E_tutte, stato = minimo_su_tutte(Q, c)
            E0, S0, gruppi = minimo_esatto(Q, c, n, k)
            vincolo = (stato.sum() == k and abs(E_tutte - E0) <= TOLLERANZA
                       and set(np.flatnonzero(stato)) == set(S0))
            migliori = {nomi[j] for j in S0}

            corrette = invariato = servizio = True
            diff_servizio, diff_energie, richieste, secondi = 0.0, 0.0, 0, 0.0
            spostamenti = []
            viste: list[np.ndarray] = []
            usate: dict[int, int] = {}
            for ampiezza, repliche in AMPIEZZE.items():
                primo = usate.get(spostate(n, ampiezza), 0)  # come piano_campagna nel portale
                usate[spostate(n, ampiezza)] = primo + repliche
                for replica in range(primo, primo + repliche):
                    perm = permutazione(n, ampiezza, replica, SEME)
                    corrette &= (sorted(perm.tolist()) == list(range(n))
                                 and int((perm != np.arange(n)).sum()) == spostate(n, ampiezza)
                                 and np.array_equal(perm, permutazione(n, ampiezza, replica, SEME))
                                 and not any(np.array_equal(perm, v) for v in viste))
                    viste.append(perm)
                    Qp, cp, _ = costruisci(I[perm], R[np.ix_(perm, perm)], k, ALFA)
                    Ep, Sp, _ = minimo_esatto(Qp, cp, n, k)
                    scarto = stessa_energia(Q, c, Qp, cp, perm)
                    diff_energie = max(diff_energie, scarto)
                    invariato &= ({nomi[perm[q]] for q in Sp} == migliori and abs(Ep - E0) <= TOLLERANZA
                                  and scarto <= TOLLERANZA)

                    if args.url:
                        codice, risp = chiedi(args.url, dict(
                            dataset=args.dataset, colonna_esito=esito, variabili=nomi, k=k,
                            alfa=ALFA, ampiezza=ampiezza, replica=replica))
                        richieste += 1
                        if codice != 200:
                            servizio = False
                            print(f"   servizio: errore {codice} {risp}")
                            continue
                        secondi += risp["secondi"]
                        diff = max(np.abs(np.array(risp["matrice"]) - Qp).max(), abs(risp["costante"] - cp))
                        diff_servizio = max(diff_servizio, diff)
                        servizio &= (diff <= TOLLERANZA and risp["permutazione"] == perm.tolist()
                                     and risp["variabili_per_qubit"] == [nomi[j] for j in perm]
                                     and risp["variabili_spostate"] == spostate(n, ampiezza))
                spostamenti.append(f"{ampiezza}% -> {spostate(n, ampiezza)}")

            tutto_ok &= come_ottobre and vincolo and corrette and invariato and (servizio or not args.url)
            print(f"\n   n = {n}, k = {k}  ({time.time() - t0:.1f} s)")
            print(f"   uguale al codice di ottobre: {si(come_ottobre)} "
                  f"(differenza massima {max(diff_ingr, diff_q):.1e})")
            print(f"   la penalita' funziona: {si(vincolo)} (minimo fra {2 ** n:,} configurazioni, "
                  f"con {int(stato.sum())} variabili accese)")
            print(f"   permutazioni corrette: {si(corrette)} (variabili spostate: {', '.join(spostamenti)})")
            print(f"   stessa energia per ogni configurazione e stesso gruppo migliore con ogni permutazione: "
                  f"{si(invariato)} ({2 ** n:,} configurazioni, scarto massimo {diff_energie:.1e}; gruppo cercato "
                  f"fra {gruppi:,})")
            if args.url:
                print(f"   servizio uguale: {si(servizio)} ({richieste} richieste, "
                      f"{secondi / max(richieste, 1):.3f} s l'una, differenza massima {diff_servizio:.1e})")
            print("   gruppo migliore: " + "; ".join(etichetta[v] for v in nomi if v in migliori))
        print()

    if args.url:
        nomi5 = elenchi[5]
        prove = {
            "k uguale a n": dict(variabili=nomi5, k=5),
            "variabile inesistente": dict(variabili=nomi5[:4] + ["non_esiste"], k=2),
            "variabile ripetuta": dict(variabili=nomi5[:4] + nomi5[:1], k=2),
            "replica oltre quelle possibili": dict(variabili=nomi5, k=2, ampiezza=10,
                                                   replica=possibili(5, spostate(5, 10))),
        }
        print("richieste sbagliate, il servizio deve rifiutarle:")
        for nome, campi in prove.items():
            codice, risp = chiedi(args.url, dict(dataset=args.dataset, colonna_esito=esito, alfa=ALFA, **campi))
            tutto_ok &= codice == 422
            print(f"   {nome}: {si(codice == 422)} ({codice}, {risp.get('detail')})")
        codice, risp = chiedi(args.url, dict(dataset=args.dataset, colonna_esito=esito, variabili=nomi5, k=2))
        tutto_ok &= codice == 422
        print(f"   alfa mancante: {si(codice == 422)} ({codice})")
        codice, risp = chiedi(args.url, dict(dataset=args.dataset, impronta="0" * 64, colonna_esito=esito,
                                             variabili=nomi5, k=2, alfa=ALFA))
        tutto_ok &= codice == 409
        print(f"   impronta diversa da quella del dataset: {si(codice == 409)} ({codice}, {risp.get('detail')})")

        print("\ntaratura di alfa con /tara, contro i risultati della tesi:")
        for n in DIMENSIONI:
            rif = json.loads((ESPERIMENTI / f"alfa_n{n}.json").read_text())
            codice, risp = chiedi(args.url, dict(dataset=args.dataset, colonna_esito=esito,
                                                 colonna_gruppo=desc["colonna_gruppo"], variabili=elenchi[n], k=3),
                                  "/tara")
            if codice != 200:
                tutto_ok = False
                print(f"   n = {n}: errore {codice} {risp}")
                continue
            scarto = max(abs(a["auc_media"] - b["auc_media"]) for a, b in zip(risp["curva"], rif["curva"]))
            uguale = (risp["alfa"] == rif["alfa"] and risp["alfa_a_pari_merito"] == rif["alfa_a_pari_merito"]
                      and len(risp["curva"]) == len(rif["curva"]) and scarto < TOLLERANZA
                      and risp["centro_come_estremi"] == rif["centro_come_estremi"])
            tutto_ok &= uguale
            print(f"   n = {n}: {si(uguale)} (alfa {risp['alfa']}, tesi {rif['alfa']}; pari merito "
                  f"{risp['alfa_a_pari_merito']}; scarto massimo delle AUC {scarto:.1e}; {risp['secondi']:.0f} s)")

    print(f"\nesito: {'tutto corretto' if tutto_ok else 'CI SONO DIFFERENZE'}")
    sys.exit(0 if tutto_ok else 1)


if __name__ == "__main__":
    main()
