"""Orchestrazione della pipeline: il portale chiama i microservizi in ordine.

Il portale non calcola nulla. Imposta i regolatori, chiama il LASSO, passa i nomi delle variabili al QUBO, la
matrice al QAOA, riporta i qubit ai nomi delle variabili, passa le variabili e i sottoinsiemi restituiti alla
valutazione e registra ogni esecuzione con la configurazione che l'ha prodotta (capitolo 5).

Dataset. Un dataset si indica con il nome e con l'impronta del contenuto, scritta dal servizio Dati: l'impronta va
ai servizi con ogni richiesta, e un servizio rifiuta di lavorare se i dati non sono piu' quelli. Tarature,
esecuzioni registrate e LASSO si riusano solo con lo stesso nome e la stessa impronta: un dataset nuovo, o
ricaricato con altri dati sotto lo stesso nome, si tara da capo. Le righe scritte prima del servizio Dati non hanno
l'impronta e non si riusano.

Taratura. Per ogni problema, cioe' dataset, esito, gruppi, n e k, alfa si sceglie con il QUBO (/tara) e il numero di
strati con il QAOA sul modello completo di ibm_fez (/strati, una chiamata per profondita'). Si fa in automatico la
prima volta che il problema si esegue; i valori si registrano e restano fissi in tutte le esecuzioni di quel problema.

Riferimenti. Le permutazioni (K2) e le intensita' degli errori (K3) riusano gli angoli e il peso del vincolo
della configurazione senza permutazione con gli errori della calibrazione (o senza errori, se la permutazione e'
senza errori), eseguita prima: cambia soltanto la posizione delle variabili o l'intensita'. Per le
permutazioni si calcola anche V, la distanza fra le distribuzioni dei sottoinsiemi validi, per nomi e per qubit.

Il risultato del LASSO dipende solo da dataset (con la sua impronta), esito, gruppi e n, e si riusa.
"""

from __future__ import annotations

import copy
import json
import time
import urllib.error
import urllib.request
import uuid
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from pathlib import Path
from typing import Callable
from zoneinfo import ZoneInfo

TEMPO_MASSIMO = 3 * 3600  # secondi: tempo massimo di una chiamata
ROMA = ZoneInfo("Europe/Rome")
MISURE = 100_000          # misure di un'esecuzione del QAOA (il servizio usa lo stesso valore)

# K3: lo schema predefinito dei qubit con gli errori di ibm_fez si ripete fino a coprire tutti i qubit (capitolo 4);
# un'esecuzione puo' indicarne un altro, un valore per qubit.
SCHEMA = (0, 0, 1, 1, 0)
INTENSITA = (0.1, 0.2, 0.3, 0.4, 0.5)       # errore della CZ delle campagne, in percentuale
ERRORI = ("nessuno", "calibrazione") + tuple(f"cz-{v}" for v in INTENSITA)
CZ_MASSIMO = 1.0                            # percentuale: il massimo che accetta il servizio QAOA
STRATI_MASSIMI, DIMEZZAMENTI = 6, 8


def schema_predefinito(n: int) -> str:
    """Lo schema della tesi, 0 0 1 1 0 ripetuto, come stringa di 0 e 1 lunga n."""
    return "".join(str(SCHEMA[q % len(SCHEMA)]) for q in range(n))


def nome_errori(nome: str) -> str:
    """K3 nella forma che si registra: nessuno, calibrazione o cz-<percentuale> scritta senza zeri inutili, cosi'
    che la stessa intensita' abbia sempre lo stesso nome. ValueError se il nome non e' valido."""
    if nome in ("nessuno", "calibrazione"):
        return nome
    try:
        v = float(nome.removeprefix("cz-")) if nome.startswith("cz-") else None
    except ValueError:
        v = None
    if v is None or not 0 < v <= CZ_MASSIMO:
        raise ValueError(f"configurazione degli errori sconosciuta: {nome} (nessuno, calibrazione o cz-x con x fra "
                         f"0 e {CZ_MASSIMO:g}, in percentuale)")
    return f"cz-{round(v, 2):g}"


class ErroreServizio(Exception):
    """Un microservizio ha rifiutato la richiesta o non risponde."""


@dataclass(frozen=True)
class Configurazione:
    dataset: str
    impronta: str | None     # del contenuto del dataset, dal servizio Dati
    colonna_esito: str
    colonna_gruppo: str | None
    n: int                   # K1: variabili consegnate dal LASSO
    k: int                   # variabili che la selezione finale deve contenere
    alfa: float | None       # dalla taratura del problema; None finche' la taratura non e' fatta
    strati: int | None       # dalla taratura del problema
    ampiezza: int = 0        # K2: percentuale di variabili che cambiano posizione
    replica: int = 0         # K2: quale permutazione di quell'ampiezza
    errori: str = "nessuno"  # K3: nessuno, calibrazione o cz-<percentuale>
    schema: str | None = None  # K3: qubit con gli errori, per esempio "0011000110"; None = schema predefinito

    def __post_init__(self) -> None:
        # senza errori lo schema non conta, e lo schema predefinito si scrive None: cosi' le configurazioni uguali
        # restano uguali anche nel registro
        if self.schema is not None and (self.errori == "nessuno" or self.schema == schema_predefinito(self.n)):
            object.__setattr__(self, "schema", None)


@dataclass(frozen=True)
class Problema:
    """Cio' che una taratura fissa: dataset con la sua impronta, esito, gruppi, n e k."""
    dataset: str
    impronta: str | None
    colonna_esito: str
    colonna_gruppo: str | None
    n: int
    k: int


# ------------------------------------------------------------------ chiamate

def chiama(url: str, percorso: str, corpo: dict | None = None, attesa: float = TEMPO_MASSIMO) -> dict:
    """Richiesta a un microservizio: POST con il corpo in JSON, GET senza corpo."""
    dati = None if corpo is None else json.dumps(corpo).encode()
    req = urllib.request.Request(f"{url}{percorso}", data=dati, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=attesa) as risposta:
            return json.loads(risposta.read())
    except urllib.error.HTTPError as errore:
        try:
            dettaglio = json.loads(errore.read()).get("detail")
        except ValueError:
            dettaglio = errore.reason
        if isinstance(dettaglio, list):  # errori di validazione dei campi
            dettaglio = "; ".join(f"{'.'.join(map(str, e.get('loc', [])[1:]))}: {e.get('msg')}" for e in dettaglio)
        raise ErroreServizio(f"{url}{percorso} ha risposto {errore.code}: {dettaglio}") from errore
    except (urllib.error.URLError, TimeoutError) as errore:
        raise ErroreServizio(f"{url}{percorso} non risponde: {errore}") from errore


def attivo(url: str) -> bool:
    try:
        return chiama(url, "/salute", attesa=3).get("stato") == "attivo"
    except ErroreServizio:
        return False


def spostate(n: int, ampiezza: int) -> int:
    """Quante variabili sposta K2, come le conta il QUBO (servizi/qubo/matrice.py)."""
    if ampiezza == 0:
        return 0
    return min(n, max(2, (2 * ampiezza * n + 100) // 200))


def errori_qaoa(nome: str, n: int, schema: str | None = None) -> dict | None:
    """K3 nella forma del servizio QAOA: lo schema dei qubit e l'errore della CZ (nessuno = calibrazione)."""
    if nome == "nessuno":
        return None
    return dict(schema=[int(x) for x in schema or schema_predefinito(n)],
                cz=None if nome == "calibrazione" else float(nome[3:]) / 100)


def controlla(c: Configurazione) -> None:
    """Controlli prima di chiamare i servizi, per non scoprire l'errore solo al QUBO o al QAOA."""
    if not 2 <= c.k < c.n:
        raise ValueError(f"k = {c.k} deve essere almeno 2 e minore di n = {c.n}: alla fine si scelgono k "
                         "variabili fra le n del LASSO")
    if c.ampiezza == 0 and c.replica != 0:
        raise ValueError("senza permutazione esiste una sola disposizione, la replica 0")
    if nome_errori(c.errori) != c.errori:
        raise ValueError(f"l'errore della CZ si scrive {nome_errori(c.errori)}, non {c.errori}")
    if c.schema is not None and (len(c.schema) != c.n or set(c.schema) - {"0", "1"}):
        raise ValueError(f"lo schema degli errori ha un valore, 0 o 1, per ognuno dei {c.n} qubit")
    if c.strati is not None and c.strati not in range(1, STRATI_MASSIMI + 1):
        raise ValueError(f"il QAOA ha da uno a {STRATI_MASSIMI} strati")
    if c.alfa is not None and not 0 <= c.alfa <= 1:
        raise ValueError("alfa va da 0 a 1")


# ---------------------------------------------------------------- i servizi

_LASSO: dict[tuple, dict] = {}


def _chiave(url: str, c) -> tuple:
    return (url, c.dataset, c.impronta, c.colonna_esito, c.colonna_gruppo, c.n)


def lasso_pronto(url: str, c) -> bool:
    return _chiave(url, c) in _LASSO


def lasso(url: str, c) -> tuple[dict, bool]:
    """Risposta del microservizio 1 e se e' stata riusata da una richiesta uguale."""
    chiave = _chiave(url, c)
    riusata = chiave in _LASSO
    if not riusata:
        _LASSO[chiave] = chiama(url, "/seleziona", dict(
            dataset=c.dataset, impronta=c.impronta, colonna_esito=c.colonna_esito, colonna_gruppo=c.colonna_gruppo,
            n=c.n))
    return copy.deepcopy(_LASSO[chiave]), riusata


def qubo(url: str, c: Configurazione, variabili: list[str]) -> dict:
    """Risposta del microservizio 2 per le variabili scelte dal LASSO."""
    return chiama(url, "/costruisci", dict(dataset=c.dataset, impronta=c.impronta, colonna_esito=c.colonna_esito,
                                           variabili=variabili, k=c.k, alfa=c.alfa, ampiezza=c.ampiezza,
                                           replica=c.replica))


def qaoa(url: str, c: Configurazione, q: dict, riuso: dict | None = None) -> dict:
    """Risposta del microservizio 3 sulla matrice del QUBO, con i qubit riportati ai nomi delle variabili.
    Con `riuso` (peso e angoli di un'esecuzione di riferimento) il servizio non sceglie e non cerca."""
    corpo = dict(matrice=q["matrice"], costante=q["costante"], k=c.k, peso_vincolo=q["peso_vincolo"],
                 limite=c.alfa, strati=c.strati, errori=errori_qaoa(c.errori, q["n"], c.schema))
    if riuso:
        corpo |= dict(peso=riuso["peso"], angoli=riuso["angoli"])
    r = chiama(url, "/esegui", corpo)
    nomi = q["variabili_per_qubit"]
    a_nomi = lambda qubit: [nomi[i] for i in qubit]  # noqa: E731
    r["variabili_ottimo"], r["variabili_preferite"] = a_nomi(r["ottimo"]), a_nomi(r["preferito"])
    for s in r["selezioni"]:
        s["variabili"] = a_nomi(s["qubit"])
    for s in r["distribuzione"]:
        s["variabili"] = a_nomi(s["qubit"])
    return r


def valutazione(url: str, c: Configurazione, l: dict, a: dict) -> dict:
    """Risposta del microservizio 4: L1, L2, Q1 e R1 sulle variabili del LASSO e sui sottoinsiemi restituiti."""
    return chiama(url, "/valuta", dict(
        dataset=c.dataset, impronta=c.impronta, colonna_esito=c.colonna_esito, colonna_gruppo=c.colonna_gruppo,
        variabili=l["variabili"], k=c.k, ottimo=a["variabili_ottimo"], preferito=a["variabili_preferite"],
        selezioni=[dict(variabili=s["variabili"], volte=s["volte"]) for s in a["selezioni"]]))


# ------------------------------------------------------------- riferimenti

def riferimento_di(c: Configurazione) -> Configurazione | None:
    """La configurazione di cui c riusa angoli e peso: senza permutazione e con gli errori della calibrazione
    (o senza errori). None se c e' essa stessa un riferimento."""
    errori = "calibrazione" if c.errori.startswith("cz-") else c.errori
    rif = replace(c, ampiezza=0, replica=0, errori=errori)
    return None if rif == c else rif


def distanza(p: dict, q: dict) -> float:
    """Distanza di variazione totale fra due distribuzioni sui sottoinsiemi validi."""
    return 0.5 * sum(abs(p.get(s, 0.0) - q.get(s, 0.0)) for s in set(p) | set(q))


def indicatore_v(a: dict, rif: dict) -> dict:
    """V fra un'esecuzione permutata e il suo riferimento, con i sottoinsiemi per nomi e per qubit."""
    per = lambda e, campo: {frozenset(s[campo]): s["probabilita"] for s in e["distribuzione"]}  # noqa: E731
    return dict(V_var=distanza(per(a, "variabili"), per(rif, "variabili")),
                V_qub=distanza(per(a, "qubit"), per(rif, "qubit")))


def esegui(c: Configurazione, url_lasso: str, url_qubo: str, url_qaoa: str, url_valutazione: str,
           campagna: str | None = None, passo: Callable[[str], None] | None = None,
           riferimento: dict | None = None) -> dict:
    """Un'esecuzione della pipeline: LASSO, QUBO, QAOA, valutazione. `riferimento` e' l'esecuzione registrata di
    cui riusare angoli e peso; passo, se c'e', riceve il nome del servizio che sta per lavorare."""
    controlla(c)
    if c.alfa is None or c.strati is None:
        raise ValueError("manca la taratura del problema")
    t0 = time.time()
    passo and passo("lasso")
    l, riusato = lasso(url_lasso, c)
    passo and passo("qubo")
    q = qubo(url_qubo, c, l["variabili"])
    passo and passo("qaoa")
    riuso = None
    if riferimento is not None:
        ra = riferimento["qaoa"]
        riuso = dict(peso=ra["peso"], angoli=ra["angoli_gamma"] + ra["angoli_beta"])
    a = qaoa(url_qaoa, c, q, riuso)
    passo and passo("valutazione")
    v = valutazione(url_valutazione, c, l, a)
    e = dict(id=uuid.uuid4().hex[:8], campagna=campagna, quando=datetime.now(ROMA).isoformat(timespec="seconds"),
             configurazione=asdict(c), lasso=l, lasso_riusato=riusato, qubo=q, qaoa=a, valutazione=v,
             riferimento=None if riferimento is None else riferimento["id"], V=None,
             secondi=round(time.time() - t0, 2))
    if riferimento is not None and c.ampiezza:
        e["V"] = indicatore_v(a, riferimento["qaoa"])
    return e


# ---------------------------------------------------------------- registro

def registra(riga: dict, registro: Path) -> None:
    """Aggiunge una riga JSON al registro; le righe gia' scritte non si toccano."""
    registro.parent.mkdir(parents=True, exist_ok=True)
    with registro.open("a", encoding="utf-8") as f:
        f.write(json.dumps(riga, ensure_ascii=False) + "\n")


def leggi_registro(registro: Path) -> list[dict]:
    if not registro.exists():
        return []
    return [json.loads(r) for r in registro.read_text(encoding="utf-8").splitlines() if r.strip()]


def registrata(c: Configurazione, registro: Path) -> dict | None:
    """L'ultima esecuzione registrata con questa configurazione, impronta del dataset compresa, se c'e'. Le righe
    scritte prima che si potesse scegliere lo schema non hanno il campo: per loro vale lo schema predefinito. Quelle
    scritte prima del servizio Dati non hanno l'impronta e non corrispondono a nessuna configurazione."""
    cerca = asdict(c)
    for e in reversed(leggi_registro(registro)):
        if e.get("qaoa") and {"schema": None} | (e.get("configurazione") or {}) == cerca:
            return e
    return None


def sintesi(e: dict) -> dict:
    """Le voci di un'esecuzione che servono alla tabella del registro, senza matrice e misure. Le esecuzioni con
    un'origine (la regia degli esperimenti della tesi) hanno i risultati gia' riassunti, senza le risposte dei servizi."""
    if e.get("origine"):
        r = e["risultati"]
        return dict(id=e["id"], quando=e["quando"], campagna=e["campagna"], configurazione=e["configurazione"],
                    peso=r["peso"], A1=r["A1"], A2=r["A2"], A3=r["A3"], R1=r.get("R1"), Q1=r.get("Q1"), V=e.get("V"),
                    riferimento=e.get("riferimento"), secondi=e.get("secondi"), origine=e["origine"])
    a, v = e["qaoa"], e["valutazione"]
    r = v.get("restituiti") or {}
    return dict(id=e["id"], quando=e["quando"], campagna=e["campagna"], configurazione=e["configurazione"],
                peso=a["peso"], A1=a["A1"], A2=a["A2"], A3=a["A3"], R1=r.get("R1"), Q1=v["qubo"]["auc_ottimo"]["media"],
                V=e.get("V"), riferimento=e.get("riferimento"), secondi=e["secondi"])


# ---------------------------------------------------------------- tarature

def taratura_di(tarature: Path, p: Problema) -> dict | None:
    """L'ultima taratura registrata per il problema, impronta del dataset compresa, se c'e'. Le tarature scritte
    prima del servizio Dati non hanno l'impronta e non si riusano."""
    cerca = asdict(p)
    for t in reversed(leggi_registro(tarature)):
        if t.get("problema") == cerca:
            return t
    return None


def tara(p: Problema, url_lasso: str, url_qubo: str, url_qaoa: str, passo: Callable[[str], None] | None = None) -> dict:
    """alfa con il QUBO, poi gli strati con il QAOA sul modello completo di ibm_fez, una profondita' alla volta;
    vince la coppia (strati, peso) con il criterio piu' basso, a parita' meno strati e poi il peso maggiore."""
    t0 = time.time()
    passo and passo("lasso")
    l, _ = lasso(url_lasso, p)
    passo and passo("alfa")
    ta = chiama(url_qubo, "/tara", dict(dataset=p.dataset, impronta=p.impronta, colonna_esito=p.colonna_esito,
                                        colonna_gruppo=p.colonna_gruppo, variabili=l["variabili"], k=p.k))
    if ta["alfa"] is None:
        raise ValueError("la regola di alfa non indica un valore: i punteggi a pari merito non formano un tratto "
                         f"continuo ({ta['alfa_a_pari_merito']})")
    q = chiama(url_qubo, "/costruisci", dict(dataset=p.dataset, impronta=p.impronta, colonna_esito=p.colonna_esito,
                                             variabili=l["variabili"], k=p.k, alfa=ta["alfa"]))
    coppie, disposizione = [], None
    for s in range(1, STRATI_MASSIMI + 1):
        passo and passo(f"strati-{s}")
        r = chiama(url_qaoa, "/strati", dict(matrice=q["matrice"], costante=q["costante"], k=p.k,
                                             peso_vincolo=q["peso_vincolo"], limite=ta["alfa"],
                                             coppie=[(s, d) for d in range(DIMEZZAMENTI + 1)]))
        coppie += r["coppie"]
        disposizione = r["disposizione"]
    scelta = min(coppie, key=lambda x: x["criterio"])     # in ordine di strati e poi di peso decrescente
    return dict(id=uuid.uuid4().hex[:8], quando=datetime.now(ROMA).isoformat(timespec="seconds"),
                problema=asdict(p), variabili=l["variabili"], alfa=ta["alfa"], strati=scelta["strati"],
                peso_modello_completo=scelta["peso"], criterio=scelta["criterio"],
                taratura_alfa={x: ta[x] for x in ("alfa_a_pari_merito", "tratto_contiguo", "centro_come_estremi",
                                                   "massimo", "curva", "secondi")},
                coppie=coppie, disposizione=disposizione, secondi=round(time.time() - t0, 1))


# ------------------------------------------------------------------ campagne

def piano_campagna(rif: Configurazione, regolatore: str, valori: list, repliche: int = 3,
                   tarate: Callable[[int], tuple[float, int]] | None = None) -> list[Configurazione]:
    """Le configurazioni di una campagna. Cambia un solo regolatore e gli altri restano quelli dei nodi. K2 e K3
    comprendono il loro riferimento, che viene per primo; con K1 ogni n usa la propria taratura (`tarate`) e lo
    schema predefinito, perche' uno schema scelto a mano vale per un solo numero di qubit."""
    if regolatore == "K1":
        base = []
        for v in valori:
            alfa, strati = tarate(v)
            base.append(replace(rif, n=v, alfa=alfa, strati=strati, schema=None))
    elif regolatore == "K2":
        zero = replace(rif, ampiezza=0, replica=0)
        # ampiezze che spostano lo stesso numero di variabili condividono nel QUBO la stessa sequenza di
        # permutazioni: le loro repliche si numerano di seguito, cosi' nessuna disposizione si ripete
        base, usate = [zero], {}
        for v in valori:
            if v > 0:
                d = spostate(rif.n, v)
                primo = usate.get(d, 0)
                base += [replace(zero, ampiezza=v, replica=primo + r) for r in range(repliche)]
                usate[d] = primo + repliche
    elif regolatore == "K3":
        zero = replace(rif, ampiezza=0, replica=0)
        nomi = {nome_errori(v) for v in valori} - {"nessuno"}
        scelti = sorted(nomi, key=lambda v: -1.0 if v == "calibrazione" else float(v[3:]))
        if any(v.startswith("cz-") for v in scelti) and "calibrazione" not in scelti:
            scelti = ["calibrazione"] + scelti   # le intensita' riusano angoli e peso della calibrazione
        base = [replace(zero, errori="nessuno")] + [replace(zero, errori=v) for v in scelti]
    else:
        raise ValueError(f"regolatore {regolatore} non disponibile")
    if not base:
        raise ValueError("scegliere almeno un valore")
    for c in base:
        controlla(c)
    return base
