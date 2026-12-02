"""Analisi di sensibilita' su alfa (capitolo 4, analisi complementari).

Per n = 5, 10 e 12 variabili del LASSO e k = 3 si cerca il gruppo migliore della
funzione obiettivo del QUBO provando tutti i gruppi, per alfa da 0 a 1 a passi
di 0,05, e se ne misura l'AUC sullo sviluppo con le parti della valutazione
(cinque, per paziente, seme 2026) e la stessa regressione logistica. Niente
QAOA: il gruppo migliore e' quello che il QAOA dovrebbe trovare. L'analisi
descrive quanto il risultato dipende da alfa e non serve a ritararlo: alfa
resta 0,5. Il test non si usa.

Le variabili sono quelle delle istanze salvate il 03/11 dalla verifica della
griglia, con lo stesso LASSO della pipeline. Per confronto si misurano anche
l'AUC delle prime 3 variabili del LASSO e quella di tutte le n.

Controllo: su ogni gruppo di k variabili l'energia del QUBO (matrice.costruisci)
vale esattamente -F, per ogni alfa; il gruppo migliore e' quindi lo stesso.

Dalla radice del progetto:
    .venv/bin/python servizi/qubo/sensibilita_alfa.py
"""

from __future__ import annotations

import itertools
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

RADICE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RADICE / "servizi/qubo"))
sys.path.insert(1, str(RADICE / "servizi/valutazione"))
from matrice import costruisci, ingredienti  # noqa: E402
from valuta import auc, parti  # noqa: E402

DATI = RADICE / "data/processed/preparato"
ISTANZE = RADICE / "reports/qaoa/verifica_griglia_bfgs_20261103"
USCITA = RADICE / "reports/qubo/sensibilita_alfa_20261103"
DIMENSIONI = (5, 10, 12)
K = 3
ALFE = [round(0.05 * i, 2) for i in range(21)]
RIFERIMENTO = 0.5
SEME_PARTI = 2026
TOLLERANZA = 1e-12


def obiettivo(I: np.ndarray, R: np.ndarray, gruppi: list[tuple[int, ...]], alfa: float) -> np.ndarray:
    """F(S) = (1 - alfa) * rilevanza media - alfa * ridondanza media, per ogni gruppo."""
    rilevanza = np.array([I[list(g)].mean() for g in gruppi])
    ridondanza = np.array([np.mean([R[i, j] for i, j in itertools.combinations(g, 2)]) for g in gruppi])
    return (1 - alfa) * rilevanza - alfa * ridondanza


def energia_gruppi(I: np.ndarray, R: np.ndarray, gruppi: list[tuple[int, ...]], alfa: float) -> np.ndarray:
    """L'energia del QUBO della pipeline su ciascun gruppo, cioe' con esattamente k variabili accese."""
    Q, costante, _ = costruisci(I, R, K, alfa)
    e = []
    for g in gruppi:
        x = np.zeros(len(I))
        x[list(g)] = 1
        e.append(x @ np.triu(Q) @ x + costante)
    return np.array(e)


def main() -> None:
    t0 = time.time()
    desc = json.loads((DATI / "descrizione.json").read_text())
    esito, gruppo, etichetta = desc["colonna_esito"], desc["colonna_gruppo"], desc["etichette"]
    d = pd.read_parquet(DATI / "sviluppo.parquet")
    valori = np.sort(d[esito].unique())
    y = (d[esito].to_numpy() == valori[1]).astype(int)
    divisione = parti(y, d[gruppo].to_numpy(), SEME_PARTI)
    print(f"{len(d):,} permanenze dello sviluppo, 5 parti per paziente\n", flush=True)

    variabili = {n: json.loads((ISTANZE / f"istanza_n{n}.json").read_text())["variabili"] for n in DIMENSIONI}
    if not set(variabili[5]) <= set(variabili[10]) <= set(variabili[12]):
        sys.exit("le variabili del LASSO non sono annidate: istanze diverse da quelle attese")

    righe, riepilogo, controllo = [], {}, 0.0
    for n in DIMENSIONI:
        nomi = variabili[n]
        X = np.ascontiguousarray(d[nomi].to_numpy(dtype=float))
        I, R = ingredienti(X, y)
        gruppi = list(itertools.combinations(range(n), K))
        misurate: dict[tuple[int, ...], tuple[float, float]] = {}

        def auc_di(g: tuple[int, ...]) -> tuple[float, float]:
            if g not in misurate:
                misurate[g] = auc(X[:, list(g)], y, divisione)
            return misurate[g]

        scelti = {}
        for alfa in ALFE:
            F = obiettivo(I, R, gruppi, alfa)
            controllo = max(controllo, float(np.abs(energia_gruppi(I, R, gruppi, alfa) + F).max()))
            j = int(np.argmax(F))
            g = gruppi[j]
            scelti[alfa] = g
            media, sd = auc_di(g)
            righe.append(dict(n=n, alfa=alfa, gruppo=[nomi[i] for i in g],
                              etichette=[etichetta.get(nomi[i], nomi[i]) for i in g],
                              obiettivo=float(F[j]), auc=media, auc_sd=sd))

        # intervallo di alfa intorno al riferimento con lo stesso gruppo del riferimento
        rif = scelti[RIFERIMENTO]
        i0 = ALFE.index(RIFERIMENTO)
        basso = alto = i0
        while basso > 0 and scelti[ALFE[basso - 1]] == rif:
            basso -= 1
        while alto < len(ALFE) - 1 and scelti[ALFE[alto + 1]] == rif:
            alto += 1
        prime = tuple(range(K))  # il LASSO consegna le variabili per peso decrescente
        tutte = auc(X, y, divisione)
        riepilogo[n] = dict(
            gruppo_riferimento=[nomi[i] for i in rif], auc_riferimento=auc_di(rif)[0],
            stesso_gruppo_da=ALFE[basso], stesso_gruppo_a=ALFE[alto],
            gruppi_diversi=len(set(scelti.values())),
            auc_prime_lasso=auc_di(prime)[0], auc_tutte_n=tutte[0],
            auc_minima=min(auc_di(g)[0] for g in scelti.values()),
            auc_massima=max(auc_di(g)[0] for g in scelti.values()))

        print(f"===== n = {n}: {len(gruppi)} gruppi di {K}", flush=True)
        precedente = None
        for r in [r for r in righe if r["n"] == n]:
            g = tuple(r["gruppo"])
            segno = "" if g != precedente else "  (uguale)"
            print(f"   alfa {r['alfa']:.2f}: AUC {r['auc']:.4f}  "
                  f"{'; '.join(r['etichette']) if g != precedente else ''}{segno}", flush=True)
            precedente = g
        s = riepilogo[n]
        print(f"   con alfa = 0,5: AUC {s['auc_riferimento']:.4f}, stesso gruppo per alfa da "
              f"{s['stesso_gruppo_da']:.2f} a {s['stesso_gruppo_a']:.2f}; {s['gruppi_diversi']} gruppi diversi "
              f"in tutto; prime 3 del LASSO {s['auc_prime_lasso']:.4f}, tutte le {n} {s['auc_tutte_n']:.4f}\n",
              flush=True)

    USCITA.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(righe).to_csv(USCITA / "risultati.csv", index=False)
    (USCITA / "riepilogo.json").write_text(json.dumps(dict(
        k=K, alfe=ALFE, riferimento=RIFERIMENTO, seme_parti=SEME_PARTI, istanze=str(ISTANZE.relative_to(RADICE)),
        controllo_energia=controllo, dimensioni=riepilogo, secondi=round(time.time() - t0, 1)),
        indent=2, ensure_ascii=False))
    ok = controllo <= TOLLERANZA
    print(f"controllo: energia del QUBO = -F su tutti i gruppi, scarto massimo {controllo:.1e}: "
          f"{'SI' if ok else 'NO'}")
    print(f"risultati in {USCITA.relative_to(RADICE)} ({time.time() - t0:.0f} s)")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
