"""Verifica del portale con i microservizi in esecuzione (in Docker o in locale), attraverso la sua interfaccia REST.

1. Stato: i quattro microservizi rispondono e il dataset di sviluppo c'e'.
2. Richieste sbagliate, fermate prima di chiamare i servizi: k non minore di n, n oltre i qubit del QAOA. Un
   problema senza taratura non e' un errore: il piano la segna da fare.
3. Taratura con 5 variabili: alfa, strati e peso sul modello completo come nella tesi. Poi un'esecuzione su un
   problema mai tarato (4 variabili, k = 2): il lavoro fa da solo la taratura, la registra ed esegue.
4. Esecuzioni singole con 5 variabili, senza errori e con gli errori della calibrazione: peso, A1, A2 e A3 come
   C1 e C2 della tesi; R1 dalla valutazione.
5. Campagna su K2 (10%, una permutazione) con gli errori della calibrazione: si ferma dopo il LASSO, il riferimento
   gia' registrato si salta, la permutazione riusa angoli e peso del riferimento e da' A3, V_var e V_qub della tesi.
6. Campagna su K3 con la CZ allo 0,3%: riusa angoli e peso della calibrazione e da' l'A3 della tesi.
7. Una campagna annullata all'autorizzazione non registra niente; un secondo lavoro in contemporanea e' rifiutato.
8. Con --dieci: taratura con 10 variabili e l'esecuzione con gli errori della calibrazione, come C2 della tesi.
Ogni esecuzione di questa verifica resta nel registro del portale: il portale va avviato con un registro separato
(REGISTRO_CARTELLA in docker-compose.yml, oppure REGISTRO e TARATURE), vuoto, cosi' che le tarature si rifacciano e
il registro della tesi resti com'e'. I valori attesi sono i risultati della regia (reports/esperimenti_tesi).

Dalla radice del progetto, con i servizi accesi:
    .venv/bin/python servizi/portale/verifica.py --url http://localhost:8501 \\
        --esperimenti reports/esperimenti_tesi [--dieci]
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ESITO = []


def controlla(nome: str, ok: bool, dettaglio: str = "") -> None:
    ESITO.append(ok)
    print(f"[{'ok' if ok else 'NO'}] {nome}" + (f": {dettaglio}" if dettaglio else ""), flush=True)


class Portale:
    def __init__(self, url: str) -> None:
        self.url = url

    def chiama(self, percorso: str, corpo: dict | None = None) -> tuple[int, dict]:
        dati = None if corpo is None else json.dumps(corpo).encode()
        req = urllib.request.Request(self.url + percorso, data=dati, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=600) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def lavoro(self, corpo: dict, autorizza: bool = True) -> dict:
        codice, j = self.chiama("/api/lavori", corpo)
        if codice != 200:
            raise SystemExit(f"lavoro rifiutato: {codice} {j}")
        while j["fase"] in ("lasso", "attesa", "esecuzione", "taratura"):
            if j["fase"] == "attesa":
                if not autorizza:
                    return j
                _, j = self.chiama(f"/api/lavori/{j['id']}/autorizza", {})
            time.sleep(2)
            _, j = self.chiama("/api/lavori/ultimo")
        return j


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--url", default="http://localhost:8501")
    ap.add_argument("--esperimenti", type=Path, default=Path("reports/esperimenti_tesi"),
                    help="cartella dei risultati della regia")
    ap.add_argument("--dieci", action="store_true", help="anche taratura ed esecuzione con 10 variabili")
    a = ap.parse_args()
    P, C, t0 = Portale(a.url), a.esperimenti, time.time()

    print("1. Stato", flush=True)
    _, s = P.chiama("/api/stato")
    d = s["descrizione"]
    controlla("i quattro microservizi rispondono", all(v == "attivo" for v in s["servizi"].values()),
              str(s["servizi"]))
    controlla("dataset di sviluppo e colonna dell'esito", "sviluppo" in s["dataset"] and bool(d.get("colonna_esito")))
    base = dict(dataset="sviluppo", colonna_esito=d["colonna_esito"], colonna_gruppo=d.get("colonna_gruppo"), k=3)

    print("\n2. Richieste sbagliate", flush=True)
    for nome, corpo, atteso in (("k non minore di n", base | dict(n=5, k=5), 422),
                                ("n oltre i qubit del QAOA", base | dict(n=s["n_massimo"] + 1), 422)):
        codice, r = P.chiama("/api/piano", corpo)
        controlla(nome, codice == atteso, f"{codice} {r.get('detail', '')}")
    codice, r = P.chiama("/api/piano", base | dict(n=7))
    controlla("problema senza taratura: il piano la segna da fare", codice == 200 and r["tarature_da_fare"] == [7],
              f"{codice}, da tarare {r.get('tarature_da_fare')}")

    print("\n3. Taratura con 5 variabili", flush=True)
    j = P.lavoro(base | dict(tipo="taratura", n=5))
    t = j["taratura"] or {}
    st = next(x for x in json.loads((C / "strati_n5.json").read_text()) if x.get("scelto"))
    controlla("alfa, strati e peso come nella tesi", j["fase"] == "finito" and t.get("alfa") == 0.35
              and t.get("strati") == st["p"] and abs(t.get("peso_modello_completo", 0) - st["lam"]) < 1e-12,
              f"alfa {t.get('alfa')}, p {t.get('strati')}, peso {t.get('peso_modello_completo')} "
              f"(tesi 0,35, {st['p']}, {st['lam']:.5f}); {j['secondi']} s; {j.get('errore') or ''}")

    nuovo = base | dict(n=4, k=2)
    _, r = P.chiama("/api/piano", nuovo)
    if r["tarature_da_fare"]:
        j = P.lavoro(nuovo)
        _, s2 = P.chiama("/api/stato")
        t = next((x for x in reversed(s2["tarature"]) if x["problema"]["n"] == 4 and x["problema"]["k"] == 2), None)
        e = j["ultima"] or {}
        c = e.get("configurazione", {})
        controlla("taratura automatica alla prima esecuzione", j["fase"] == "finito" and t is not None
                  and c.get("alfa") == t["alfa"] and c.get("strati") == t["strati"],
                  f"alfa {c.get('alfa')}, p {c.get('strati')}, A3 {100 * e['qaoa']['A3']:.1f}%, {j['secondi']} s"
                  if e else str(j.get("errore")))
    else:
        print("   (4 variabili e k = 2 gia' tarati: la taratura automatica non si riprova)", flush=True)

    print("\n4. Esecuzioni singole con 5 variabili", flush=True)
    c1 = json.loads((C / "c1_n5.json").read_text())["c1"]
    righe = json.loads((C / "errori_n5.json").read_text())
    for nome, errori, atteso in (("C1, senza errori", "nessuno", c1), ("C2, calibrazione", "calibrazione", righe[0])):
        j = P.lavoro(base | dict(n=5, errori=errori))
        e = j["ultima"]
        ok = (j["fase"] == "finito" and abs(e["qaoa"]["peso"] - atteso["lam"]) < 1e-12
              and abs(e["qaoa"]["A1"] - atteso["A1"]) < 1e-9 and e["qaoa"]["A3"] == atteso["A3"])
        controlla(f"{nome} come nella tesi", ok,
                  f"peso {e['qaoa']['peso']:.5f}, A1 {e['qaoa']['A1']:.4f}, A3 {100 * e['qaoa']['A3']:.2f}% "
                  f"(tesi {100 * atteso['A3']:.2f}%), R1 {e['valutazione']['restituiti']['R1']:.4f}, "
                  f"{j['secondi']} s")

    print("\n5. Campagna su K2 con la calibrazione", flush=True)
    corpo = base | dict(tipo="campagna", n=5, errori="calibrazione", regolatore="K2", valori=[10], repliche=1)
    _, piano = P.chiama("/api/piano", corpo)
    controlla("piano: riferimento gia' registrato e una permutazione",
              len(piano["piano"]) == 2 and piano["gia_registrate"] == 1, f"{len(piano['piano'])} configurazioni, "
              f"{piano['gia_registrate']} gia' registrate")
    codice, j = P.chiama("/api/lavori", corpo)
    while j["fase"] == "lasso":
        time.sleep(1)
        _, j = P.chiama("/api/lavori/ultimo")
    controlla("la campagna aspetta l'autorizzazione dopo il LASSO", j["fase"] == "attesa")
    codice, _ = P.chiama("/api/lavori", base | dict(n=5))
    controlla("un secondo lavoro in contemporanea e' rifiutato", codice == 409, str(codice))
    _, j = P.chiama(f"/api/lavori/{j['id']}/autorizza", {})
    while j["fase"] in ("attesa", "esecuzione"):
        time.sleep(2)
        _, j = P.chiama("/api/lavori/ultimo")
    perm = j["ultima"]
    atteso = next(x for x in righe if x["permutazione"] == "10% rep.0")
    rif = j["fatte"][0]
    ok = (j["fase"] == "finito" and j["saltate"] == 1 and perm["riferimento"] == rif["id"]
          and perm["qaoa"]["peso_dato"] and perm["qaoa"]["A3"] == atteso["A3"]
          and abs(perm["V"]["V_var"] - atteso["V_var"]) < 1e-9 and abs(perm["V"]["V_qub"] - atteso["V_qub"]) < 1e-9)
    controlla("permutazione 10% n. 1 come C3 della tesi", ok,
              f"A3 {100 * perm['qaoa']['A3']:.2f}% (tesi {100 * atteso['A3']:.2f}%), V_var {perm['V']['V_var']:.4f} "
              f"(tesi {atteso['V_var']:.4f}), V_qub {perm['V']['V_qub']:.4f} (tesi {atteso['V_qub']:.4f}); "
              f"riferimento {perm['riferimento']}")

    print("\n6. Campagna su K3 con la CZ allo 0,3%", flush=True)
    j = P.lavoro(base | dict(tipo="campagna", n=5, regolatore="K3", valori=["cz-0.3"]))
    e = j["ultima"]
    atteso = next(x for x in json.loads((C / "c4_n5_cz3.json").read_text()) if x["permutazione"] == "C2")
    controlla("intensita' 0,3% come C4 della tesi", j["fase"] == "finito" and j["saltate"] == 2
              and e["qaoa"]["peso_dato"] and e["qaoa"]["A3"] == atteso["A3"]
              and abs(e["qaoa"]["A1"] - atteso["A1"]) < 1e-9,
              f"A3 {100 * e['qaoa']['A3']:.2f}% (tesi {100 * atteso['A3']:.2f}%), A1 {e['qaoa']['A1']:.4f}, "
              f"CZ {100 * e['qaoa']['errori']['cz']:.2f}%, {j['saltate']} configurazioni saltate")

    print("\n7. Campagna annullata", flush=True)
    _, prima = P.chiama("/api/registro")
    j = P.lavoro(base | dict(tipo="campagna", n=5, errori="calibrazione", regolatore="K2", valori=[100],
                             repliche=1), autorizza=False)
    _, j = P.chiama(f"/api/lavori/{j['id']}/annulla", {})
    _, dopo = P.chiama("/api/registro")
    controlla("annullata all'autorizzazione, niente di nuovo nel registro",
              j["fase"] == "annullato" and len(dopo) == len(prima), f"{len(prima)} -> {len(dopo)} esecuzioni")

    if a.dieci:
        print("\n8. Con 10 variabili", flush=True)
        j = P.lavoro(base | dict(tipo="taratura", n=10))
        t = j["taratura"] or {}
        st = next(x for x in json.loads((C / "strati_n10.json").read_text()) if x.get("scelto"))
        controlla("taratura come nella tesi", j["fase"] == "finito" and t.get("alfa") == 0.425
                  and t.get("strati") == st["p"] and abs(t.get("peso_modello_completo", 0) - st["lam"]) < 1e-12,
                  f"alfa {t.get('alfa')}, p {t.get('strati')}, peso {t.get('peso_modello_completo')} (tesi 0,425, "
                  f"{st['p']}, {st['lam']:.5f}); {j['secondi']} s")
        j = P.lavoro(base | dict(n=10, errori="calibrazione"))
        e = j["ultima"]
        atteso = json.loads((C / "errori_n10.json").read_text())[0]
        controlla("C2 con 10 variabili come nella tesi", j["fase"] == "finito" and e["qaoa"]["A3"] == atteso["A3"]
                  and abs(e["qaoa"]["peso"] - atteso["lam"]) < 1e-12,
                  f"peso {e['qaoa']['peso']:.5f}, A3 {100 * e['qaoa']['A3']:.2f}% (tesi {100 * atteso['A3']:.2f}%), "
                  f"R1 {e['valutazione']['restituiti']['R1']:.4f}, {j['secondi']} s")

    print(f"\n{sum(ESITO)}/{len(ESITO)} controlli superati in {time.time() - t0:.0f} s")
    sys.exit(0 if all(ESITO) else 1)


if __name__ == "__main__":
    main()
