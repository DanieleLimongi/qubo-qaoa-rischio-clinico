"""Verifica del microservizio 5 (dati) su dati sintetici generati qui e, se c'e', sul dataset della tesi.

Gira con l'ambiente del progetto, dalla radice del progetto:
    .venv/bin/python servizi/dati/verifica.py [--url http://localhost:8005]

 1. lettura: la stessa tabella in CSV, in CSV con punto e virgola e virgola decimale e in Parquet da' gli
    stessi dati e la stessa impronta
 2. divisione: il test e' circa un quinto, nessun gruppo in comune, la quota di esiti 1 e' conservata, stesso
    seme stessa divisione; l'impronta cambia con un valore diverso o con le righe in un altro ordine
 3. dati sbagliati rifiutati, ciascuno con il suo messaggio
 4. salvataggio: i tre file, riletti identici; un nome gia' usato e' rifiutato; la cancellazione
 5. dataset della tesi (data/processed/preparato), se c'e': passa i controlli e i valori non cambiano
 6. con --url: il servizio in Docker carica, elenca, descrive e cancella come il calcolo diretto, e rifiuta le
    richieste sbagliate; i dataset di prova vengono cancellati alla fine
I dati sintetici sono numeri casuali generati a ogni esecuzione: nel pacchetto non ci sono dati di esempio.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
from pathlib import Path

import numpy as np
import pandas as pd

QUI = Path(__file__).resolve().parent
sys.path.insert(0, str(QUI))
from carica import ErroreDati, GiaPresente, cancella, elenca, impronta, leggi_tabella, prepara, salva  # noqa: E402

TESI = QUI.parents[1] / "data/processed/preparato"


def controlla(condizione: bool, messaggio: str) -> None:
    if not condizione:
        raise SystemExit(f"\nERRORE: {messaggio}")


def sintetici(righe: int = 600, gruppi: int = 150, seme: int = 7) -> pd.DataFrame:
    """Sei misure casuali, un esito che dipende dalle prime tre, quattro righe per gruppo."""
    rng = np.random.default_rng(seme)
    x = rng.normal(size=(righe, 6)).round(4)
    logit = 1.2 * x[:, 0] - 0.8 * x[:, 1] + 0.5 * x[:, 2] - 0.8
    d = pd.DataFrame(x, columns=[f"misura_{i}" for i in range(1, 7)])
    d.insert(0, "id_riga", np.arange(righe) + 1000)
    d["paziente"] = np.repeat(np.arange(gruppi), righe // gruppi)
    d["esito"] = (rng.random(righe) < 1 / (1 + np.exp(-logit))).astype(int)
    return d


def in_byte(d: pd.DataFrame, formato: str) -> bytes:
    if formato == "parquet":
        b = io.BytesIO()
        d.to_parquet(b)
        return b.getvalue()
    if formato == "csv_it":
        return d.to_csv(index=False, sep=";", decimal=",").encode()
    return d.to_csv(index=False).encode()


def rifiutato(funzione, frammento: str) -> str:
    try:
        funzione()
    except ErroreDati as errore:
        controlla(frammento in str(errore), f"messaggio inatteso: {errore}")
        return str(errore)
    raise SystemExit(f"\nERRORE: accettato un dato sbagliato (atteso: {frammento})")


def multipart(campi: dict[str, str], file: dict[str, tuple[str, bytes]]) -> tuple[bytes, str]:
    confine = uuid.uuid4().hex
    parti = [f'--{confine}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in campi.items()]
    parti += [f'--{confine}\r\nContent-Disposition: form-data; name="{k}"; filename="{nome}"\r\n'
              f"Content-Type: application/octet-stream\r\n\r\n".encode() + contenuto + b"\r\n"
              for k, (nome, contenuto) in file.items()]
    return b"".join(parti) + f"--{confine}--\r\n".encode(), f"multipart/form-data; boundary={confine}"


def chiama(url: str, metodo: str, percorso: str, corpo: bytes | None = None, tipo: str | None = None) -> tuple[int, dict]:
    richiesta = urllib.request.Request(f"{url}{percorso}", data=corpo, method=metodo,
                                       headers={"Content-Type": tipo} if tipo else {})
    try:
        with urllib.request.urlopen(richiesta, timeout=600) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def verifica_lettura(d: pd.DataFrame) -> str:
    print("1. lettura: CSV, CSV con punto e virgola e virgola decimale, Parquet")
    impronte = set()
    for formato, nome in (("csv", "t.csv"), ("csv_it", "t.csv"), ("parquet", "t.parquet")):
        letta = leggi_tabella(in_byte(d, formato), nome)
        _, _, descr = prepara(tabella=letta, esito="esito", gruppo="paziente", indice="id_riga")
        impronte.add(descr["impronta"])
    controlla(len(impronte) == 1, "la stessa tabella in formati diversi da' impronte diverse")
    print(f"   stessa impronta nei tre formati: {next(iter(impronte))[:16]}...")
    return next(iter(impronte))


def verifica_divisione(d: pd.DataFrame) -> None:
    print("2. divisione in sviluppo e test")
    s, t, descr = prepara(tabella=d, esito="esito", gruppo="paziente", indice="id_riga")
    quota = len(t) / len(d)
    controlla(0.15 <= quota <= 0.25, f"il test e' il {100 * quota:.1f}% delle righe, atteso circa il 20%")
    controlla(not set(s.paziente) & set(t.paziente), "un paziente sta sia nello sviluppo sia nel test")
    controlla(abs(s.esito.mean() - t.esito.mean()) < 0.06, "la quota di esiti 1 non e' conservata")
    controlla(descr["divisione"].endswith("seme 2026"), "il seme predefinito non e' quello della tesi")
    stessa = prepara(tabella=d, esito="esito", gruppo="paziente", indice="id_riga")[2]["impronta"]
    altro = prepara(tabella=d, esito="esito", gruppo="paziente", indice="id_riga", seme=7)[2]["impronta"]
    controlla(stessa == descr["impronta"] and altro != stessa, "il seme non determina la divisione")
    cambiato = d.copy()
    cambiato.loc[3, "misura_2"] += 0.0001
    mescolato = d.sample(frac=1, random_state=1)
    for altra, cosa in ((cambiato, "un valore diverso"), (mescolato, "le righe in un altro ordine")):
        i = prepara(tabella=altra, esito="esito", gruppo="paziente", indice="id_riga")[2]["impronta"]
        controlla(i != stessa, f"l'impronta non cambia con {cosa}")
    senza = prepara(tabella=d.drop(columns="paziente"), esito="esito", indice="id_riga")[1]
    controlla(0.15 <= len(senza) / len(d) <= 0.25, "senza gruppi la divisione non e' di circa un quinto")
    print(f"   test {len(t)} righe su {len(d)} ({100 * quota:.1f}%), nessun paziente in comune, esiti 1 "
          f"{100 * s.esito.mean():.1f}% e {100 * t.esito.mean():.1f}%; stesso seme stessa divisione; "
          "l'impronta cambia con un valore o con l'ordine delle righe")


def verifica_errori(d: pd.DataFrame) -> None:
    print("3. dati sbagliati")
    s, t, _ = prepara(tabella=d, esito="esito", gruppo="paziente", indice="id_riga")
    tre = d.assign(esito=d.esito.where(d.index != 5, 2))
    mancante = d.assign(misura_3=d.misura_3.where(d.index != 8))
    testo = d.assign(colore=np.where(d.index % 2, "rosso", "blu"))
    pochi = d[(d.esito == 0) | (d.index.isin(d.index[d.esito == 1][:4]))]
    casi = [
        (lambda: prepara(tabella=tre, esito="esito", gruppo="paziente", indice="id_riga"), "deve valere 0 o 1"),
        (lambda: prepara(tabella=d.assign(esito=d.esito.where(d.index != 2)), esito="esito", gruppo="paziente",
                         indice="id_riga"), "deve valere 0 o 1"),
        (lambda: prepara(tabella=testo, esito="esito", gruppo="paziente", indice="id_riga"), "non numeriche: colore"),
        (lambda: prepara(tabella=mancante, esito="esito", gruppo="paziente", indice="id_riga"), "misura_3 (1)"),
        (lambda: prepara(tabella=d.assign(id_riga=d.id_riga // 2), esito="esito", gruppo="paziente",
                         indice="id_riga"), "un valore diverso in ogni riga"),
        (lambda: prepara(sviluppo=s, test=pd.concat([t, s.head(4)]), esito="esito", gruppo="paziente"),
         "compaiono sia nello sviluppo sia nel test"),
        (lambda: prepara(tabella=d[["id_riga", "misura_1", "misura_2", "paziente", "esito"]], esito="esito",
                         gruppo="paziente", indice="id_riga"), "almeno 3 colonne candidate"),
        (lambda: prepara(sviluppo=pochi.set_index("id_riga"), test=t, esito="esito", gruppo="paziente"),
         "almeno 5 per ciascuno"),
        (lambda: prepara(sviluppo=s, test=t.drop(columns="misura_6"), esito="esito", gruppo="paziente"),
         "mancano nel test: misura_6"),
        (lambda: prepara(sviluppo=s, test=t[t.esito == 1], esito="esito", gruppo="paziente"), "esito 0 e righe"),
        (lambda: prepara(tabella=d, esito="morte", gruppo="paziente", indice="id_riga"), "manca la colonna dell'esito"),
        (lambda: prepara(tabella=d, sviluppo=s, test=t, esito="esito"), "una tabella sola"),
        (lambda: leggi_tabella(b"x", "tabella.xlsx"), "formato non riconosciuto"),
        (lambda: salva(Path(tempfile.gettempdir()), "../fuori", s, t, {}), "nome non valido"),
    ]
    for funzione, frammento in casi:
        rifiutato(funzione, frammento)
    print(f"   {len(casi)} casi rifiutati con il loro messaggio (esito non 0/1 o mancante, testo, mancanti, indice "
          "ripetuto, gruppi in comune, troppe poche colonne o righe, colonne diverse, test con un solo esito, "
          "colonna inesistente, tabelle in piu', formato, nome)")


def verifica_salvataggio(d: pd.DataFrame) -> None:
    print("4. salvataggio, elenco e cancellazione")
    s, t, descr = prepara(tabella=d, esito="esito", gruppo="paziente", indice="id_riga",
                          etichette={"misura_1": "Misura uno", "nessuna": "colonna che non c'e'"}, nome="prova")
    with tempfile.TemporaryDirectory() as cartella:
        radice = Path(cartella)
        dove = salva(radice, "prova", s, t, descr)
        controlla(sorted(p.name for p in dove.iterdir()) == ["descrizione.json", "sviluppo.parquet", "test.parquet"],
                  "i file salvati non sono i tre attesi")
        s2, t2 = pd.read_parquet(dove / "sviluppo.parquet"), pd.read_parquet(dove / "test.parquet")
        pd.testing.assert_frame_equal(s, s2)
        pd.testing.assert_frame_equal(t, t2)
        controlla(impronta(s2, t2, "esito", "paziente") == descr["impronta"], "l'impronta dei file riletti cambia")
        salvata = json.loads((dove / "descrizione.json").read_text(encoding="utf-8"))
        controlla(salvata["etichette"] == {"misura_1": "Misura uno"}, "le etichette delle colonne assenti restano")
        controlla([x["nome"] for x in elenca(radice)] == ["prova"], "l'elenco non contiene il dataset salvato")
        try:
            salva(radice, "prova", s, t, descr)
            raise SystemExit("\nERRORE: un nome gia' usato e' stato accettato")
        except GiaPresente:
            pass
        controlla(not [p for p in radice.iterdir() if p.name.startswith(".")], "resta una cartella provvisoria")
        cancella(radice, "prova")
        controlla(elenca(radice) == [], "il dataset cancellato e' ancora nell'elenco")
    print("   tre file riletti identici, stessa impronta, etichette solo per le colonne presenti; nome gia' usato "
          "rifiutato; cancellato")


def verifica_tesi() -> None:
    print("5. dataset della tesi")
    if not all((TESI / f).is_file() for f in ("sviluppo.parquet", "test.parquet", "descrizione.json")):
        print(f"   {TESI.relative_to(QUI.parents[1])} non c'e': si salta (i dati di MIMIC-IV non sono nel pacchetto)")
        return
    originale = json.loads((TESI / "descrizione.json").read_text(encoding="utf-8"))
    s0, t0 = pd.read_parquet(TESI / "sviluppo.parquet"), pd.read_parquet(TESI / "test.parquet")
    s, t, descr = prepara(sviluppo=s0, test=t0, esito=originale["colonna_esito"],
                          gruppo=originale["colonna_gruppo"], etichette=originale.get("etichette"), nome="tesi")
    for prima, dopo in ((s0, s), (t0, t)):
        controlla(list(prima.columns) == list(dopo.columns) and prima.index.equals(dopo.index),
                  "colonne o righe cambiate")
        controlla(np.array_equal(prima.to_numpy(dtype=float), dopo.to_numpy(dtype=float)), "valori cambiati")
    print(f"   {descr['righe_sviluppo']} righe di sviluppo e {descr['righe_test']} di test, "
          f"{descr['colonne_candidate']} candidate, {len(descr['etichette'])} etichette: controlli superati, "
          f"stessi valori, stesso ordine; impronta {descr['impronta'][:16]}...")


def verifica_servizio(url: str, d: pd.DataFrame, impronta_locale: str) -> None:
    print(f"6. servizio in {url}")
    stato, salute = chiama(url, "GET", "/salute")
    controlla(stato == 200 and salute.get("stato") == "attivo", f"il servizio non risponde: {stato} {salute}")
    prova = f"verifica-{uuid.uuid4().hex[:8]}"
    nomi = [f"{prova}-una", f"{prova}-due"]
    try:
        corpo, tipo = multipart({"nome": nomi[0], "colonna_esito": "esito", "colonna_gruppo": "paziente",
                                 "indice": "id_riga"}, {"tabella": ("tabella.csv", in_byte(d, "csv"))})
        stato, r = chiama(url, "POST", "/dataset", corpo, tipo)
        controlla(stato == 201, f"caricamento di una tabella: {stato} {r}")
        controlla(r["impronta"] == impronta_locale, "il servizio da' un'impronta diversa dal calcolo diretto")
        stato, r = chiama(url, "POST", "/dataset", corpo, tipo)
        controlla(stato == 409, f"lo stesso nome due volte: atteso 409, avuto {stato}")

        s, t, _ = prepara(tabella=d, esito="esito", gruppo="paziente", indice="id_riga")
        descrizione = json.dumps({"colonna_esito": "esito", "colonna_gruppo": "paziente",
                                  "etichette": {"misura_1": "Misura uno"}}).encode()
        corpo, tipo = multipart({"nome": nomi[1]}, {"sviluppo": ("sviluppo.parquet", in_byte(s, "parquet")),
                                                    "test": ("test.parquet", in_byte(t, "parquet")),
                                                    "descrizione": ("descrizione.json", descrizione)})
        stato, r = chiama(url, "POST", "/dataset", corpo, tipo)
        controlla(stato == 201 and r["impronta"] == impronta_locale,
                  f"sviluppo e test gia' divisi: {stato}, impronta diversa da quella della tabella intera")
        stato, elenco = chiama(url, "GET", "/dataset")
        controlla(stato == 200 and set(nomi) <= {x["nome"] for x in elenco["dataset"]}, "l'elenco non li contiene")
        stato, r = chiama(url, "GET", f"/dataset/{nomi[1]}")
        controlla(stato == 200 and len(r["anteprima"]["data"]) == 5 and r["etichette"] == {"misura_1": "Misura uno"},
                  "la descrizione non ha l'anteprima o le etichette")

        sbagliate = [
            ({"nome": f"{prova}-x", "colonna_esito": "misura_1"}, {"tabella": ("t.csv", in_byte(d, "csv"))}, 422),
            ({"nome": "../fuori", "colonna_esito": "esito"}, {"tabella": ("t.csv", in_byte(d, "csv"))}, 422),
            ({"nome": f"{prova}-y", "colonna_esito": "esito"}, {}, 422),
        ]
        for campi, file, atteso in sbagliate:
            stato, r = chiama(url, "POST", "/dataset", *multipart(campi, file))
            controlla(stato == atteso, f"richiesta sbagliata: atteso {atteso}, avuto {stato} {r}")
        controlla(chiama(url, "GET", "/dataset/inesistente")[0] == 404, "un dataset inesistente non da' 404")
        print(f"   tabella intera e tabelle gia' divise: stessa impronta del calcolo diretto; elenco, anteprima ed "
              f"etichette; nome ripetuto 409; {len(sbagliate) + 1} richieste sbagliate rifiutate")
    finally:
        for nome in nomi:
            chiama(url, "DELETE", f"/dataset/{nome}")
    controlla(all(chiama(url, "GET", f"/dataset/{n}")[0] == 404 for n in nomi), "i dataset di prova non sono stati cancellati")
    print("   dataset di prova cancellati")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--url", help="indirizzo del servizio da provare, per esempio http://localhost:8005")
    url = ap.parse_args().url
    d = sintetici()
    impronta_locale = verifica_lettura(d)
    verifica_divisione(d)
    verifica_errori(d)
    verifica_salvataggio(d)
    verifica_tesi()
    if url:
        verifica_servizio(url.rstrip("/"), d, impronta_locale)
    print("\nesito: tutto corretto")


if __name__ == "__main__":
    main()
