"""Verifica del microservizio 4 (valutazione) sui conti a mano e sui risultati della tesi.

Gira con l'ambiente del progetto, dalla radice del progetto:
    .venv/bin/python servizi/valutazione/verifica.py [--url http://localhost:8004]

 1. parti: nessun paziente in due parti, proporzione di eventi conservata,
    stesso seme stesse parti
 2. conti a mano su dati sintetici: AUC, tabella dei gruppi, prime k del LASSO,
    confronto dell'ottimo con le prime k, percentile, gruppi estratti quando sono troppi
 3. configurazione di riferimento n = 10, k = 3 sull'insieme di sviluppo: gli
    stessi numeri dei risultati della tesi (reports/esperimenti_tesi: AUC delle
    10 variabili, di tutte le colonne, delle prime 3 del LASSO, dell'ottimo e
    dei 120 gruppi)
 4. test finale su dati sintetici: le metriche coincidono con quelle calcolate a mano
 5. con --url: il servizio in Docker da' gli stessi numeri e rifiuta le
    richieste sbagliate, sul dataset preparato caricato nel servizio Dati con il
    nome indicato da --dataset (predefinito mimic)
La verifica non chiama mai /test: la valutazione sul test della tesi e' stata
fatta una volta sola e non si ripete.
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
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (average_precision_score, f1_score, precision_score, recall_score,
                             roc_auc_score)

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI))
sys.path.insert(0, str(QUI.parent / "lasso"))

from selezione import seleziona  # noqa: E402
from valuta import (CAMPIONE, Riferimenti, auc, gruppi_da_valutare, parti, test_finale,  # noqa: E402
                    valuta)

DATI = QUI.parents[1] / "data/processed/preparato"
ESPERIMENTI = QUI.parents[1] / "reports/esperimenti_tesi"   # risultati della tesi
SEME = 2026


def tesi() -> tuple[dict, list[str]]:
    """I numeri della tesi con n = 10, k = 3 sull'insieme di sviluppo e l'ottimo S*, dai risultati della regia."""
    v = json.loads((ESPERIMENTI / "riferimenti_n10.json").read_text())["valuta"]
    attesi = dict(auc_n=v["lasso"]["auc_n"]["media"], auc_tutte=v["lasso"]["auc_tutte"]["media"],
                  auc_prime=v["qubo"]["auc_prime_lasso"]["media"], auc_ottimo=v["qubo"]["auc_ottimo"]["media"],
                  minimo=v["sottoinsiemi"]["minimo"], mediana=v["sottoinsiemi"]["mediana"],
                  massimo=v["sottoinsiemi"]["massimo"])
    return attesi, json.loads((ESPERIMENTI / "istanze_n10.json").read_text())["ottimo"]


def controlla(condizione: bool, messaggio: str) -> None:
    if not condizione:
        raise SystemExit(f"\nERRORE: {messaggio}")


def chiama(url: str, percorso: str, corpo: dict) -> tuple[int, dict]:
    richiesta = urllib.request.Request(f"{url}{percorso}", data=json.dumps(corpo).encode(),
                                       headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(richiesta, timeout=3600) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def le_parti(d: pd.DataFrame, esito: str, gruppo: str) -> list:
    print("1. parti per paziente")
    y = d[esito].to_numpy().astype(int)
    g = d[gruppo].to_numpy()
    p = parti(y, g, SEME)
    controlla(len(p) == 5, "le parti non sono cinque")
    pazienti = [set(g[te]) for _, te in p]
    for i in range(5):
        for j in range(i + 1, 5):
            controlla(not pazienti[i] & pazienti[j], f"parti {i} e {j} hanno pazienti in comune")
    quote = [y[te].mean() for _, te in p]
    controlla(max(abs(q - y.mean()) for q in quote) < 0.01, f"proporzione di eventi non conservata: {quote}")
    controlla(all(np.array_equal(a[1], b[1]) for a, b in zip(p, parti(y, g, SEME))), "stesso seme, parti diverse")
    print(f"   5 parti, nessun paziente in comune, eventi {', '.join(f'{100 * q:.1f}%' for q in quote)} "
          f"(in tutto {100 * y.mean():.1f}%)")
    return p


def a_mano() -> None:
    print("2. conti a mano su dati sintetici")
    rng = np.random.default_rng(0)
    X = rng.normal(size=(2000, 4))
    y = (X @ np.array([1.5, 1.0, 0.2, 0.0]) + rng.normal(size=2000) > 0).astype(int)
    p = parti(y, None, 1)
    attese = []
    for tr, te in p:
        m = LogisticRegression(max_iter=3000).fit(X[tr][:, [0, 2]], y[tr])
        attese.append(roc_auc_score(y[te], m.predict_proba(X[te][:, [0, 2]])[:, 1]))
    controlla(abs(auc(X[:, [0, 2]], y, p)[0] - np.mean(attese)) < 1e-12, "AUC diversa dal calcolo a mano")
    nomi = ["a", "b", "c", "d"]
    # l'ordine del LASSO e' volutamente diverso da quello per rilevanza
    rif = Riferimenti(X[:, [2, 0, 3, 1]], y, p, ["c", "a", "d", "b"], 2, 1)
    controlla(len(rif.tabella) == 6, "i gruppi di 2 fra 4 sono 6")
    controlla(rif.prime_lasso == ["c", "a"], f"prime del LASSO: {rif.prime_lasso}")
    valori = sorted(v[0] for v in rif.tabella.values())
    migliore = max(rif.tabella, key=lambda g: rif.tabella[g][0])
    controlla(rif.percentile(rif.tabella[migliore][0]) == 5 / 6, "il migliore deve battere gli altri 5")
    controlla(rif.percentile(valori[0]) == 0, "il peggiore non batte nessuno")
    controlla(sorted(migliore) == ["a", "b"], f"il gruppo migliore dovrebbe essere a, b: {sorted(migliore)}")
    e = valuta(rif, (0.9, 0.0), ["a", "b"], ["a", "c"], ["a", "b"])
    a_ac = rif.tabella[frozenset(["a", "c"])][0]
    controlla(abs(e["selezione"]["da_ottimo"] - (a_ac - rif.tabella[frozenset(["a", "b"])][0])) < 1e-12,
              "differenza dall'ottimo")
    controlla(e["preferito"]["percentile"] == 5 / 6 and abs(e["lasso"]["perdita"] - (0.9 - rif.auc_n[0])) < 1e-12,
              "preferito o perdita sbagliati")
    controlla(abs(e["qubo"]["da_prime_lasso"] - (rif.tabella[frozenset(["a", "b"])][0]
                                                 - rif.tabella[frozenset(["c", "a"])][0])) < 1e-12,
              "differenza dalle prime del LASSO")
    e = valuta(rif, (0.9, 0.0), ["a", "b"], None, None, [(["a", "b"], 3), (["a", "c"], 1)])
    r1 = (3 * rif.tabella[frozenset(["a", "b"])][0] + rif.tabella[frozenset(["a", "c"])][0]) / 4
    controlla(abs(e["restituiti"]["R1"] - r1) < 1e-12 and e["restituiti"]["ripetizioni"] == 4,
              "R1 diverso dalla media pesata a mano")
    print(f"   AUC come a mano; 6 gruppi; prime del LASSO {rif.prime_lasso}; percentili 0 e 5/6; "
          f"R1 = media pesata delle AUC restituite")
    tutti, estratti = gruppi_da_valutare(12, 6, 1), gruppi_da_valutare(14, 7, 1)
    controlla(len(tutti) == 924 and len(estratti) == CAMPIONE == len(set(estratti)), "gruppi da valutare")
    print(f"   C(12,6) = 924 gruppi valutati tutti; C(14,7) = 3.432: {CAMPIONE} estratti, tutti diversi")


def riferimento(d: pd.DataFrame, esito: str, gruppo: str, p: list, attesi: dict,
                ottimo: list[str]) -> tuple[list[str], dict]:
    print("3. riferimento n = 10, k = 3 contro i risultati della tesi (sviluppo)")
    t0 = time.time()
    candidate = [c for c in d.columns if c not in (esito, gruppo)]
    X = np.ascontiguousarray(d[candidate].to_numpy(dtype=float))
    y = d[esito].to_numpy().astype(int)
    variabili = [candidate[j] for j in seleziona(X, y, 10)["indici"]]
    rif = Riferimenti(X[:, [candidate.index(v) for v in variabili]], y, p, variabili, 3, SEME)
    tutte = auc(X, y, p)
    e = valuta(rif, tutte, ottimo, None, None)
    ottenuti = dict(auc_n=e["lasso"]["auc_n"]["media"], auc_tutte=e["lasso"]["auc_tutte"]["media"],
                    auc_prime=e["qubo"]["auc_prime_lasso"]["media"], auc_ottimo=e["qubo"]["auc_ottimo"]["media"],
                    minimo=e["sottoinsiemi"]["minimo"],
                    mediana=e["sottoinsiemi"]["mediana"], massimo=e["sottoinsiemi"]["massimo"])
    for nome, atteso in attesi.items():
        controlla(abs(ottenuti[nome] - atteso) < 1e-9, f"{nome}: {ottenuti[nome]} invece di {atteso}")
    controlla(e["sottoinsiemi"]["possibili"] == e["sottoinsiemi"]["valutati"] == 120, "120 gruppi da valutare")
    print(f"   AUC: 10 variabili {ottenuti['auc_n']:.4f}, tutte {ottenuti['auc_tutte']:.4f}, "
          f"prime 3 del LASSO {ottenuti['auc_prime']:.4f}, ottimo {ottenuti['auc_ottimo']:.4f} "
          f"(+{e['qubo']['da_prime_lasso']:.4f} sulle prime 3): come nella tesi, "
          f"{time.time() - t0:.0f} s")
    return variabili, dict(ottimo=ottimo, valutazione=e, attesi=attesi)


def test_sintetico() -> None:
    print("4. test finale su dati sintetici")
    rng = np.random.default_rng(3)
    X = rng.normal(size=(3000, 3))
    y = (X[:, 0] - X[:, 1] + rng.normal(size=3000) > 0.3).astype(int)
    r = test_finale(X[:2000], y[:2000], X[2000:], y[2000:])
    p = LogisticRegression(max_iter=3000).fit(X[:2000], y[:2000]).predict_proba(X[2000:])[:, 1]
    v = (p >= 0.5).astype(int)
    attese = dict(auc=roc_auc_score(y[2000:], p), pr_auc=average_precision_score(y[2000:], p),
                  precisione=precision_score(y[2000:], v), richiamo=recall_score(y[2000:], v), f1=f1_score(y[2000:], v))
    for nome, atteso in attese.items():
        controlla(abs(r[nome] - atteso) < 1e-12, f"{nome}: {r[nome]} invece di {atteso}")
    print("   " + ", ".join(f"{k} {v:.4f}" for k, v in r.items()) + ": come a mano")


def servizio(url: str, dataset: str, esito: str, variabili: list[str], diretto: dict) -> None:
    print(f"5. servizio in {url}, dataset {dataset}")
    ottimo = diretto["ottimo"]
    scelta = variabili[:3]
    corpo = dict(dataset=dataset, colonna_esito=esito, colonna_gruppo="subject_id", variabili=variabili,
                 k=3, ottimo=ottimo, selezione=scelta, preferito=ottimo)
    t0 = time.time()
    codice, r = chiama(url, "/valuta", corpo)
    controlla(codice == 200, f"risposta {codice}: {r}")
    atteso = diretto["valutazione"]
    for blocco, voce in [("lasso", "auc_n"), ("lasso", "auc_tutte"), ("qubo", "auc_ottimo")]:
        controlla(abs(r[blocco][voce]["media"] - atteso[blocco][voce]["media"]) < 1e-9, f"{blocco}.{voce} diverso")
    controlla(abs(r["selezione"]["auc"]["media"] - diretto["attesi"]["auc_prime"]) < 1e-9,
              "AUC della selezione diversa")
    controlla(abs(r["preferito"]["auc"]["media"] - atteso["qubo"]["auc_ottimo"]["media"]) < 1e-9,
              "AUC del preferito diversa")
    controlla(abs(r["qubo"]["da_prime_lasso"] - atteso["qubo"]["da_prime_lasso"]) < 1e-9, "Q1 diverso")
    print(f"   prima richiesta {time.time() - t0:.0f} s: stessi numeri del calcolo diretto")
    t0 = time.time()
    codice, r2 = chiama(url, "/valuta", corpo | dict(selezione=None))
    controlla(codice == 200 and r2["riusato"] and r2["selezione"] is None, "seconda richiesta non riusata")
    print(f"   seconda richiesta, stesse variabili: riusata, {time.time() - t0:.2f} s; senza selezione: nessun R1")
    sbagliate = [
        ("dataset inesistente", "/valuta", corpo | dict(dataset="nessuno"), 404),
        ("impronta diversa da quella del dataset", "/valuta", corpo | dict(impronta="0" * 64), 409),
        ("variabile sconosciuta", "/valuta", corpo | dict(variabili=variabili[:9] + ["nessuna"]), 422),
        ("k = n", "/valuta", corpo | dict(k=10), 422),
        ("selezione di 2 variabili", "/valuta", corpo | dict(selezione=scelta[:2]), 422),
        ("selezione fuori dal LASSO", "/valuta", corpo | dict(selezione=scelta[:2] + ["subject_id"]), 422),
        ("doppioni", "/valuta", corpo | dict(variabili=variabili[:9] + variabili[:1]), 422),
    ]
    for nome, percorso, c, atteso_codice in sbagliate:
        codice, _ = chiama(url, percorso, c)
        controlla(codice == atteso_codice, f"{nome}: risposta {codice} invece di {atteso_codice}")
    print(f"   {len(sbagliate)} richieste sbagliate rifiutate (404, 409 o 422)")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", help="indirizzo del servizio da provare, per esempio http://localhost:8004")
    ap.add_argument("--dataset", default="mimic", help="nome del dataset preparato nel servizio Dati")
    args = ap.parse_args()
    descrizione = json.loads((DATI / "descrizione.json").read_text())
    esito = descrizione["colonna_esito"]
    d = pd.read_parquet(DATI / "sviluppo.parquet")
    p = le_parti(d, esito, descrizione["colonna_gruppo"])
    a_mano()
    attesi, ottimo = tesi()
    variabili, diretto = riferimento(d, esito, descrizione["colonna_gruppo"], p, attesi, ottimo)
    test_sintetico()
    if args.url:
        servizio(args.url.rstrip("/"), args.dataset, esito, variabili, diretto)
    print("\nesito: tutto corretto")


if __name__ == "__main__":
    main()
