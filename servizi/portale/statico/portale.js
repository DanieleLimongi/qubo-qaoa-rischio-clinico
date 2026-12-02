"use strict";
/* Portale di controllo: la pipeline disegnata come editor a nodi. Ogni nodo si
   apre in una finestra con il suo regolatore. Le campagne si impostano da un
   solo punto, il pulsante Campagna. La pagina parla solo con l'interfaccia del
   portale (/api), che chiama i microservizi e registra le esecuzioni. */

const $ = (selettore, dentro = document) => dentro.querySelector(selettore);
const pausa = ms => new Promise(fatto => setTimeout(fatto, ms));
const ATTIVE = ["lasso", "attesa", "esecuzione"];
const AMPIEZZE = [0, 10, 30, 100];   // valori di K2, in percentuale
// K3: rumore sintetico con la calibrazione di ibm_fez sui qubit 1 dello schema. Lo schema predefinito, quello
// della tesi, si ripete fino a coprire tutti i qubit (capitolo 4); nel nodo QAOA si puo' accendere o spegnere ogni
// qubit. Con un errore della CZ diverso tutti gli errori scalano dello stesso fattore; a 0,39% e' la calibrazione.
const SCHEMA = [0, 0, 1, 1, 0];
const CZ_FEZ = 0.39, CZ_MASSIMO = 1;   // percentuali: calibrazione di ibm_fez e massimo del servizio QAOA
const ERRORI = [
  {id: "nessuno", breve: "0", nome: "senza errori"},
  {id: "calibrazione", breve: "ibm_fez", nome: "ibm_fez, CZ 0,39%"},
  ...[0.1, 0.2, 0.3, 0.4, 0.5].map(v => ({id: `cz-${v}`, breve: `CZ ${String(v).replace(".", ",")}%`,
                                          nome: `CZ ${String(v).replace(".", ",")}%`})),
];
const LARGO = 224, ALTO = 44;        // misure di un nodo sulla tela

const NODI = [
  {id: "dati", nome: "Dati", y: 0},
  {id: "lasso", nome: "LASSO", k: "K1", servizio: "lasso", numero: 1, porta: 8001, y: 150},
  {id: "qubo", nome: "QUBO", k: "K2", servizio: "qubo", numero: 2, porta: 8002, y: 300},
  {id: "qaoa", nome: "QAOA", k: "K3", servizio: "qaoa", numero: 3, porta: 8003, y: 450},
  {id: "valutazione", nome: "Valutazione", servizio: "valutazione", numero: 4, porta: 8004, y: 600},
];
const ARCHI = [["dati", "lasso"], ["lasso", "qubo"], ["qubo", "qaoa"], ["qaoa", "valutazione"]];

const ICONE = {
  dati: '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.66 3.58 3 8 3s8-1.34 8-3V5"/><path d="M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3"/>',
  lasso: '<path d="M22 3H2l8 9.46V19l4 2v-8.54L22 3z"/>',
  qubo: '<rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18M3 15h18M9 3v18M15 3v18"/>',
  qaoa: '<circle cx="12" cy="12" r="1.2"/><path d="M20.2 20.2c2.04-2.03.02-7.36-4.5-11.9-4.54-4.52-9.87-6.54-11.9-4.5-2.04 2.03-.02 7.36 4.5 11.9 4.54 4.52 9.87 6.54 11.9 4.5Z"/><path d="M15.7 15.7c4.52-4.54 6.54-9.87 4.5-11.9-2.03-2.04-7.36-.02-11.9 4.5-4.52 4.54-6.54 9.87-4.5 11.9 2.03 2.04 7.36.02 11.9-4.5Z"/>',
  valutazione: '<path d="M3 3v16a2 2 0 0 0 2 2h16"/><path d="M18 17V9M13 17V5M8 17v-3"/>',
  campagna: '<path d="m12 3 9 5-9 5-9-5 9-5z"/><path d="m3 13 9 5 9-5"/>',
  play: '<path d="M7 4l13 8-13 8V4z"/>',
  impostazioni: '<path d="M21 4h-7M10 4H3M21 12h-9M8 12H3M21 20h-5M12 20H3M14 2v4M8 10v4M16 18v4"/>',
  chiudi: '<path d="M18 6 6 18M6 6l12 12"/>',
};
const icona = (nome, classe = "ic") =>
  `<svg class="${classe}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" ` +
  `stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${ICONE[nome]}</svg>`;

const S = {
  servizi: {}, descrizione: {}, etichette: {}, dataset: [], letto: false, nMassimo: null, tarature: [],
  // i dati non si scelgono a mano: sempre la tabella di sviluppo, con le colonne indicate da descrizione.json
  dati: {dataset: "", esito: "", gruppo: ""},
  // configurazione di riferimento, impostata nei nodi
  // alfa e strati non si scelgono: vengono dalla taratura del problema (dataset, n, k)
  // schema: null = quello della tesi, altrimenti un 0 o un 1 per qubit
  n: 10, valoriN: [5, 10, 12], k: 3, ampiezza: 0, replica: 0, k3: "nessuno", schema: null,
  // campagna: un solo regolatore varia, gli altri restano quelli dei nodi
  campagna: {k: "K2", nScelti: new Set([5, 10, 12]), ampiezze: new Set([10, 30, 100]), repliche: 3,
             errori: new Set(["calibrazione"])},
  piano: null, pianoErrore: null, pianoCampagna: null, erroreCampagna: null,
  lavoro: null, seguo: null, esecuzione: null, autorizzaVisto: null, vistoAttivo: null,
  registro: [], filtro: "", dettaglio: null,
  aperto: null,
};
const V = {x: 0, y: 0, z: 1};       // spostamento e ingrandimento della tela
const MAPPE = new Map();            // matrici disegnate nel registro, per i suggerimenti
const posizioni = {};               // nodi spostati a mano in questa visita

/* ---------- formati ---------- */

const meno = s => s.replace(/^-/, "−");
const num = (x, cifre = 3) =>
  meno(x.toLocaleString("it-IT", {minimumFractionDigits: cifre, maximumFractionDigits: cifre}));
const intero = x => x.toLocaleString("it-IT");
function sci(x) {
  if (!x) return "0";
  const e = Math.floor(Math.log10(Math.abs(x)));
  return `${num(x / 10 ** e, 2)}·10<sup>${meno(String(e))}</sup>`;
}
function durata(s) {
  if (s < 1) return `${num(s, 2)} s`;
  if (s < 10) return `${num(s, 1)} s`;
  s = Math.round(s);
  if (s < 60) return `${s} s`;
  return `${Math.floor(s / 60)} min${s % 60 ? ` ${s % 60} s` : ""}`;
}
function orologio(s) {
  s = Math.max(0, Math.round(s));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
const quando = iso => new Date(iso).toLocaleString("it-IT",
  {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"});
const esc = s => String(s).replace(/[&<>"']/g,
  c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const nome = colonna => S.etichette[colonna] || colonna;
const ordina = insieme => [...insieme].sort((a, b) => a - b);
const elenco = v => v.length < 2 ? v.join("") : `${v.slice(0, -1).join(", ")} e ${v[v.length - 1]}`;
const lavoroAttivo = () => !!(S.lavoro && ATTIVE.includes(S.lavoro.fase));
function erroreDi(id) {
  const e = ERRORI.find(e => e.id === id);
  if (e) return e;
  if (typeof id === "string" && id.startsWith("cz-")) {
    const t = `CZ ${id.slice(3).replace(".", ",")}%`;
    return {id, breve: t, nome: t};
  }
  return ERRORI[0];
}
const schemaQubit = n => Array.from({length: n}, (_, q) => SCHEMA[q % SCHEMA.length]);
const schemaAttuale = () => S.schema ? [...S.schema] : schemaQubit(S.n);
// il cursore della CZ: 0 = senza errori, 0,39 = calibrazione di ibm_fez, il resto = cz-<percentuale>
const czDi = id => id === "nessuno" ? 0 : id === "calibrazione" ? CZ_FEZ : Number(id.slice(3));
const idDaCz = v => v <= 0 ? "nessuno" : Math.abs(v - CZ_FEZ) < 1e-9 ? "calibrazione" : `cz-${Number(v.toFixed(2))}`;
const testoCz = v => v <= 0 ? "senza errori" : `CZ ${num(v, 2)}%${Math.abs(v - CZ_FEZ) < 1e-9 ? " · ibm_fez" : ""}`;
const testoSchema = s => s ? ` · qubit ${s}` : "";
/* L'ultima taratura registrata per il problema dei nodi, o per un altro n. */
function taratura(n = S.n, k = S.k) {
  const t = S.tarature.filter(t => t.problema.dataset === S.dati.dataset && t.problema.colonna_esito === S.dati.esito
    && (t.problema.colonna_gruppo || "") === S.dati.gruppo && t.problema.n === n && t.problema.k === k);
  return t.length ? t[t.length - 1] : null;
}
// il massimo di n: i qubit che il QAOA sa simulare, detto dal servizio
const nMassimo = () => S.nMassimo || 12;
const pct = x => `${num(100 * x, 1)}%`;
const lassoMostrato = () => (S.esecuzione && S.esecuzione.lasso) || (S.lavoro && S.lavoro.lasso) || null;

/* Cosa manca nella cartella dei dati perché la pipeline possa partire. */
function problemaDati() {
  if (!S.dataset.includes("sviluppo")) return "Manca sviluppo.parquet nella cartella dei dati.";
  if (!S.descrizione.colonna_esito) return "descrizione.json manca o non indica la colonna dell'esito (colonna_esito).";
  return "";
}
const datiPronti = () => S.letto && !problemaDati();

/* ---------- richieste al portale ---------- */

async function api(percorso, corpo) {
  const opzioni = corpo === undefined ? {} : {
    method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(corpo)};
  const risposta = await fetch(percorso, opzioni);
  const testo = await risposta.text();
  let dati = null;
  try { dati = testo ? JSON.parse(testo) : null; } catch { dati = null; }
  if (!risposta.ok) throw new Error(spiegaErrore(dati) || `il portale ha risposto ${risposta.status}`);
  return dati;
}

function spiegaErrore(dati) {
  const d = dati && dati.detail;
  if (Array.isArray(d)) return d.map(e => `${(e.loc || []).slice(1).join(".")}: ${e.msg}`).join("; ");
  return d || "";
}

/* La richiesta per un'esecuzione con la configurazione dei nodi, per la campagna impostata o per la taratura. */
function richiesta(tipo = "esecuzione") {
  const r = {
    tipo, dataset: S.dati.dataset, colonna_esito: S.dati.esito.trim(), colonna_gruppo: S.dati.gruppo.trim() || null,
    n: S.n, k: S.k, ampiezza: S.ampiezza, replica: S.ampiezza ? S.replica : 0, errori: S.k3,
    schema: S.k3 !== "nessuno" && S.schema ? S.schema.join("") : null,
    regolatore: null, valori: [], repliche: S.campagna.repliche,
  };
  // in una campagna varia un solo regolatore; gli altri restano quelli dei nodi
  const c = S.campagna;
  if (tipo === "campagna") Object.assign(r, {
    regolatore: c.k,
    valori: c.k === "K1" ? ordina(c.nScelti) : c.k === "K2" ? ordina(c.ampiezze)
      : ERRORI.map(e => e.id).filter(id => c.errori.has(id)),
  });
  return r;
}

async function caricaStato() {
  try {
    const s = await api("/api/stato");
    Object.assign(S, {servizi: s.servizi, nMassimo: s.n_massimo, descrizione: s.descrizione,
                      etichette: s.etichette, dataset: s.dataset, tarature: s.tarature || [], letto: true});
    const dati = {dataset: s.dataset.includes("sviluppo") ? "sviluppo" : "",
                  esito: s.descrizione.colonna_esito || "", gruppo: s.descrizione.colonna_gruppo || ""};
    if (JSON.stringify(dati) !== JSON.stringify(S.dati)) {
      S.dati = dati;
      aggiornaPiano();
    }
  } catch {
    S.servizi = {lasso: "spento", qubo: "spento", qaoa: "spento", valutazione: "spento"};
  }
  aggiornaNodi();
  disegnaComando();
  if (S.aperto === "dati") disegnaFinestra();
}

/* ---------- la tela ---------- */

const pos = id => posizioni[id] || {x: 0, y: NODI.find(n => n.id === id).y};

/* La linea di caricamento: due metà che partono dal centro del lato sinistro,
   una lungo il bordo in alto e una in basso, e si chiudono al centro del lato destro. */
function lineaCarica() {
  const m = 0.75, r = 8.25, W = LARGO, H = ALTO, c = H / 2;
  const alto = `M ${m} ${c} V ${m + r} A ${r} ${r} 0 0 1 ${m + r} ${m} H ${W - m - r} A ${r} ${r} 0 0 1 ${W - m} ${m + r} V ${c}`;
  const basso = `M ${m} ${c} V ${H - m - r} A ${r} ${r} 0 0 0 ${m + r} ${H - m} H ${W - m - r} A ${r} ${r} 0 0 0 ${W - m} ${H - m - r} V ${c}`;
  return `<svg class="carica" viewBox="0 0 ${W} ${H}" aria-hidden="true">` +
    `<path d="${alto}" pathLength="100"/><path d="${basso}" pathLength="100"/></svg>`;
}

/* I servizi non dicono a che punto sono: la linea avanza col tempo rispetto alla durata attesa
   (quella misurata l'ultima volta per lo stesso nodo, fase e n; la prima volta un valore di base),
   arriva al 90% alla durata attesa e poi rallenta senza superare il 98%. Si chiude quando il
   servizio ha davvero finito. */
const CARICA = {};
const DURATE_BASE = {dati: 2, lasso: 60, qubo: 5, qaoa: 30, valutazione: 10};
const progresso = (t, T) => t < T ? 0.9 * t / T : 0.9 + 0.08 * (1 - Math.exp(-(t - T) / T));
const lineaDi = id => $(`#nodo-${id} .carica`);
const disegnaLinea = (id, p) => lineaDi(id).querySelectorAll("path").forEach(x => { x.style.strokeDashoffset = 100 - 100 * p; });

function chiaveDurata(id, j) {
  const c = j.tarando || (j.piano && j.piano[j.corrente || 0]) || {};
  return `durata:${id}:${j.fase === "taratura" ? "taratura" : "esecuzione"}:${c.n ?? S.n}`;
}

function animaLinee() {
  const ora = performance.now();
  let attive = false;
  for (const [id, c] of Object.entries(CARICA)) {
    if (c.chiude) continue;
    disegnaLinea(id, progresso((ora - c.inizio) / 1000, c.T));
    attive = true;
  }
  if (attive) requestAnimationFrame(animaLinee);
}

function aggiornaLinea(id, al, j) {
  const c = CARICA[id], svg = lineaDi(id);
  if (al && (!c || c.chiude)) {
    const chiave = chiaveDurata(id, j);
    CARICA[id] = {inizio: performance.now() - (j.secondi_passo || 0) * 1000,
                  T: Number(localStorage.getItem(chiave)) || DURATE_BASE[id] || 20, chiave};
    svg.classList.remove("chiude");
    disegnaLinea(id, 0);
    svg.classList.add("vista");
    if (!Object.values(CARICA).some(x => x !== CARICA[id] && !x.chiude)) requestAnimationFrame(animaLinee);
  } else if (!al && c && !c.chiude) {
    c.chiude = true;
    const fase = S.lavoro ? S.lavoro.fase : "errore", durata = (performance.now() - c.inizio) / 1000;
    if (fase !== "errore" && durata > 3) localStorage.setItem(c.chiave, durata.toFixed(1));
    if (fase === "errore" || fase === "annullato") svg.classList.remove("vista");
    else {
      svg.classList.add("chiude");
      disegnaLinea(id, 1);                                   // si chiude fino in fondo
      setTimeout(() => { if (CARICA[id] === c) svg.classList.remove("vista"); }, 900);
    }
    setTimeout(() => { if (CARICA[id] === c) delete CARICA[id]; }, 1300);
  }
}

function costruisciTela() {
  $("#nodi").innerHTML = NODI.map(n =>
    `<div class="nodo" id="nodo-${n.id}" data-nodo="${n.id}">` + lineaCarica() +
    (n.k ? `<button type="button" class="k-pillola" data-apri="${n.id}" title="Regolatore ${n.k}"><b>${n.k}</b><span id="pillola-${n.id}"></span></button>` : "") +
    (n.id !== "dati" ? `<span class="maniglia alto"></span>` : "") +
    (n.id !== "valutazione" ? `<span class="maniglia basso"></span>` : "") +
    `<span class="spia" id="spia-${n.id}"></span>${icona(n.id)}<span class="nodo-nome">${n.nome}</span>` +
    `<span class="nodo-stato" id="stato-${n.id}"></span>` +
    `<button type="button" class="nodo-bottone gioca" data-avvia="${n.id}" title="Avvia la pipeline">${icona("play")}<span class="rotella"></span></button>` +
    `<button type="button" class="nodo-bottone" data-apri="${n.id}" title="Impostazioni">${icona("impostazioni")}</button></div>`
  ).join("");
  $("#archi").innerHTML = ARCHI.map((_, i) => `<path class="arco" id="arco-${i}"/>`).join("");
  $("#etichette-archi").innerHTML = ARCHI.map((_, i) => `<span class="etichetta-arco" id="etarco-${i}"></span>`).join("");
}

function posiziona() {
  for (const n of NODI) {
    const p = pos(n.id), el = $(`#nodo-${n.id}`);
    el.style.left = `${p.x}px`;
    el.style.top = `${p.y}px`;
  }
  ARCHI.forEach(([a, b], i) => {
    const pa = pos(a), pb = pos(b);
    const sx = pa.x + LARGO / 2, sy = pa.y + ALTO, tx = pb.x + LARGO / 2, ty = pb.y;
    const d = Math.max(36, Math.abs(ty - sy) * 0.5);
    $(`#arco-${i}`).setAttribute("d", `M ${sx} ${sy} C ${sx} ${sy + d}, ${tx} ${ty - d}, ${tx} ${ty}`);
    const et = $(`#etarco-${i}`);
    et.style.left = `${(sx + tx) / 2}px`;   // il punto medio della curva
    et.style.top = `${(sy + ty) / 2}px`;
  });
}

function applicaVista() {
  $("#mondo").style.transform = `translate(${V.x}px, ${V.y}px) scale(${V.z})`;
  const tela = $("#tela"), passo = 18 * V.z;
  tela.style.backgroundSize = `${passo}px ${passo}px`;
  tela.style.backgroundPosition = `${V.x}px ${V.y}px`;
  $("#zoom-cursore").value = Math.round(V.z * 100);
  $("#zoom-valore").textContent = `${Math.round(V.z * 100)}%`;
}

function zoomA(z, cx, cy) {
  const r = $("#tela").getBoundingClientRect();
  cx = cx ?? r.width / 2;
  cy = cy ?? r.height / 2;
  z = Math.max(0.4, Math.min(1.6, z));
  const wx = (cx - V.x) / V.z, wy = (cy - V.y) / V.z;
  Object.assign(V, {z, x: cx - wx * z, y: cy - wy * z});
  applicaVista();
}

function adatta() {
  const r = $("#tela").getBoundingClientRect();
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const n of NODI) {
    const p = pos(n.id);
    x0 = Math.min(x0, p.x - (n.k ? 150 : 0));
    y0 = Math.min(y0, p.y);
    x1 = Math.max(x1, p.x + LARGO);
    y1 = Math.max(y1, p.y + ALTO);
  }
  const z = Math.max(0.4, Math.min(1.15, (r.width - 160) / (x1 - x0), (r.height - 170) / (y1 - y0)));
  Object.assign(V, {z, x: (r.width - (x1 - x0) * z) / 2 - x0 * z, y: (r.height - (y1 - y0) * z) / 2 - y0 * z + 6});
  applicaVista();
}

function collegaTela() {
  const tela = $("#tela");
  let presa = null;
  tela.addEventListener("pointerdown", ev => {
    if (ev.button !== 0 || ev.target.closest("button, input, select, .zoom, .avvisi, .avanzamento, .in-alto-destra")) return;
    const nodo = ev.target.closest(".nodo");
    presa = nodo
      ? {nodo: nodo.dataset.nodo, x0: ev.clientX, y0: ev.clientY, p: {...pos(nodo.dataset.nodo)}, mosso: false}
      : {x0: ev.clientX, y0: ev.clientY, vx: V.x, vy: V.y, mosso: false};
    tela.setPointerCapture(ev.pointerId);
  });
  tela.addEventListener("pointermove", ev => {
    if (!presa) return;
    const dx = ev.clientX - presa.x0, dy = ev.clientY - presa.y0;
    if (!presa.mosso && Math.hypot(dx, dy) < 4) return;
    presa.mosso = true;
    if (presa.nodo) {
      $(`#nodo-${presa.nodo}`).classList.add("preso");
      posizioni[presa.nodo] = {x: presa.p.x + dx / V.z, y: presa.p.y + dy / V.z};
      posiziona();
    } else {
      tela.classList.add("sposta");
      V.x = presa.vx + dx;
      V.y = presa.vy + dy;
      applicaVista();
    }
  });
  const lascia = () => {
    if (!presa) return;
    if (presa.nodo) {
      $(`#nodo-${presa.nodo}`).classList.remove("preso");
      if (!presa.mosso) apriNodo(presa.nodo);
    }
    tela.classList.remove("sposta");
    presa = null;
  };
  tela.addEventListener("pointerup", lascia);
  tela.addEventListener("pointercancel", lascia);
  tela.addEventListener("wheel", ev => {
    ev.preventDefault();
    const r = tela.getBoundingClientRect();
    zoomA(V.z * Math.exp(-ev.deltaY * 0.0015), ev.clientX - r.left, ev.clientY - r.top);
  }, {passive: false});
}

/* ---------- stato dei nodi e degli archi ---------- */

function lavora(id) {
  const j = lavoroAttivo() ? S.lavoro : null;
  if (!j) return false;
  if (j.fase === "taratura") return (id === "lasso" && j.servizio === "lasso") || (id === "qubo" && j.servizio === "alfa")
    || (id === "qaoa" && String(j.servizio).startsWith("strati"));
  if (id === "lasso") return j.fase === "lasso" || (j.fase === "esecuzione" && j.servizio === "lasso");
  if (id === "qubo") return j.fase === "esecuzione" && j.servizio === "qubo";
  if (id === "qaoa") return j.fase === "esecuzione" && j.servizio === "qaoa";
  if (id === "valutazione") return j.fase === "esecuzione" && j.servizio === "valutazione";
  return false;
}

function statoNodo(n) {
  if (lavora(n.id)) return {classe: "lavora", testo: "al lavoro"};
  if (n.servizio) {
    const s = S.servizi[n.servizio];
    return s === "spento" ? {classe: "spento", testo: "non risponde"} : {classe: s ? "attivo" : "", testo: s ? "attivo" : "…"};
  }
  if (!S.letto) return {classe: "", testo: "…"};
  return problemaDati() ? {classe: "spento", testo: "incompleti"} : {classe: "attivo", testo: "pronti"};
}

/* Il valore mostrato accanto al nodo: quello del nodo, o i valori della campagna in corso. */
function testoPillola(n) {
  const j = lavoroAttivo() ? S.lavoro : null;
  if (j && j.regolatore === n.k) {
    const valori = [...new Set(j.piano.map(c => n.k === "K1" ? c.n : n.k === "K2" ? c.ampiezza : c.errori))];
    if (n.k === "K1") return valori.join(" · ");
    return n.k === "K2" ? `${valori.join(" · ")}%` : valori.map(v => erroreDi(v).breve).join(" · ");
  }
  if (n.k === "K1") return `n = ${S.n}`;
  if (n.k === "K2") return `${S.ampiezza}%${S.ampiezza ? ` n.${S.replica + 1}` : ""}`;
  return `${erroreDi(S.k3).breve}${S.k3 !== "nessuno" && S.schema ? " · schema scelto" : ""}`;
}

function aggiornaNodi() {
  const j = lavoroAttivo() ? S.lavoro : null;
  for (const n of NODI) {
    const el = $(`#nodo-${n.id}`), al = lavora(n.id);
    const fatto = !al && ((n.id === "lasso" && lassoMostrato()) || (n.id === "qubo" && S.esecuzione)
      || (n.id === "qaoa" && S.esecuzione && S.esecuzione.qaoa)
      || (n.id === "valutazione" && S.esecuzione && S.esecuzione.valutazione));
    el.classList.toggle("lavora", al);
    aggiornaLinea(n.id, al, j);
    el.classList.toggle("fatto", !!fatto);
    el.classList.toggle("errore", !!(S.lavoro && S.lavoro.fase === "errore" && S.lavoro.servizio === n.servizio));
    $(`#spia-${n.id}`).className = `spia ${statoNodo(n).classe}`;
    $(`#stato-${n.id}`).textContent = al ? (n.id === "qubo" ? "…" : orologio(j.secondi_passo))
      : fatto ? "✓" : n.id === "dati" ? S.dati.dataset : "";
    if (n.k) {
      $(`#pillola-${n.id}`).textContent = testoPillola(n);
      $(`#pillola-${n.id}`).parentElement.classList.toggle("varia", !!(j && j.regolatore === n.k));
    }
  }
  const l = lassoMostrato(), e = S.esecuzione;
  const scelte = e && e.qaoa && e.qaoa.selezioni.length ? e.qaoa.selezioni[0].variabili : null;
  const archi = [
    {attivo: lavora("lasso"), pieno: !!l, testo: "dataset"},
    {attivo: lavora("qubo"), pieno: !!l, testo: l ? `${l.variabili.length} nomi` : "nomi"},
    {attivo: lavora("qaoa"), pieno: !!e, testo: e ? `matrice ${e.qubo.n}×${e.qubo.n}` : "matrice"},
    {attivo: lavora("valutazione"), pieno: !!scelte, testo: scelte ? `${scelte.length} variabili` : "k variabili"},
  ];
  archi.forEach((a, i) => {
    $(`#arco-${i}`).setAttribute("class",
      `arco${a.attivo ? " attivo" : a.pieno ? " pieno" : ""}`);
    const et = $(`#etarco-${i}`);
    et.textContent = a.testo;
    et.className = `etichetta-arco${a.attivo ? " attiva" : a.pieno ? " piena" : ""}`;
  });
}

/* ---------- finestre: un nodo o la campagna ---------- */

const chip = (azione, v, testo, accesa, fissa, spenta) =>
  `<button type="button" class="chip${accesa ? " accesa" : ""}${fissa ? " fissa" : ""}" data-azione="${azione}" data-v="${v}"${spenta ? " disabled" : ""}>${testo}</button>`;
const contratto = (riceve, restituisce) =>
  `<div class="contratto"><div><span class="io">in</span>${riceve}</div><div><span class="io out">out</span>${restituisce}</div></div>`;
function selettore(id, da, a, valore, spento) {
  let h = `<select id="${id}"${spento ? " disabled" : ""}>`;
  for (let v = da; v <= a; v++) h += `<option value="${v}"${v === valore ? " selected" : ""}>${v}</option>`;
  return h + "</select>";
}

function apriNodo(id) {
  S.aperto = id;
  disegnaFinestra();
  $("#finestra-nodo").hidden = false;
  if (id === "campagna") aggiornaPianoCampagna();
}

function chiudiNodo() {
  S.aperto = null;
  $("#finestra-nodo").hidden = true;
}

function disegnaFinestra() {
  if (!S.aperto) return;
  if (S.aperto === "campagna") { disegnaCampagna(); return; }
  const n = NODI.find(x => x.id === S.aperto), stato = statoNodo(n);
  const sotto = n.numero ? `microservizio ${n.numero} · porta ${n.porta}` : "il dataset preparato";
  $("#finestra").innerHTML =
    `<div class="finestra-testa"><span class="finestra-icona">${icona(n.id)}</span><div><h2>${n.nome}</h2><small>${sotto}</small></div>` +
    `<span class="stato-finestra"><span class="punto ${stato.classe}"></span>${stato.testo}</span>` +
    `<button type="button" class="icona-bottone piccolo" data-chiudi title="Chiudi">${icona("chiudi")}</button></div>` +
    `<div class="finestra-corpo">${impostazioni(n)}</div>` +
    `<div class="finestra-piede"><button type="button" class="primario" data-chiudi>Fatto</button></div>`;
}

function impostazioni(n) {
  const fermi = lavoroAttivo();
  const blocco = fermi ? `<p class="nota" style="margin:0 0 14px">Un lavoro è in corso: le impostazioni restano bloccate fino alla fine.</p>` : "";
  if (n.id === "dati") {
    // si mostra soltanto: i dati si preparano fuori dalla pipeline e qui non si cambiano
    if (!S.letto) return `<p class="nota" style="margin:0">Leggo la cartella dei dati…</p>`;
    const d = S.descrizione, etichette = Object.keys(S.etichette).length;
    const sviluppo = S.dataset.includes("sviluppo"), test = S.dataset.includes("test");
    const json = Object.keys(d).length > 0 || etichette > 0;
    const righe = r => r ? `${intero(r)} righe · ` : "";
    const file = (nomeFile, stato, testo) =>
      `<li class="${stato}"><span class="segno">${{ok: "✓", manca: "✕", incompleto: "!"}[stato]}</span>` +
      `<code>${nomeFile}</code><span>${testo}</span></li>`;
    return `<div class="blocco"><div class="blocco-titolo">File nella cartella dei dati</div><ul class="file-dati">` +
      file("sviluppo.parquet", sviluppo ? "ok" : "manca",
        sviluppo ? `${righe(d.righe_sviluppo)}lo leggono LASSO, QUBO e valutazione` : "manca: senza questo la pipeline non parte") +
      file("test.parquet", test ? "ok" : "manca",
        test ? `${righe(d.righe_test)}resta chiuso fino alla valutazione finale` : "manca: servirà alla valutazione finale") +
      file("descrizione.json", !json ? "manca" : d.colonna_esito ? "ok" : "incompleto",
        !json ? "manca: dice qual è la colonna dell'esito" : d.colonna_esito ? "indica l'esito e i gruppi" : "non indica la colonna dell'esito") +
      `</ul></div>` +
      `<div class="blocco"><div class="blocco-titolo">Dalla descrizione</div><dl class="voci">` +
      `<dt>Esito</dt><dd>${d.colonna_esito ? esc(d.colonna_esito) : "—"}</dd>` +
      `<dt>Gruppi</dt><dd>${d.colonna_gruppo ? esc(d.colonna_gruppo) : "nessuna colonna"}</dd>` +
      (d.colonne_candidate ? `<dt>Colonne candidate</dt><dd>${intero(d.colonne_candidate)}</dd>` : "") +
      `</dl><p class="nota">Si leggono da descrizione.json e da qui non si cambiano: per cambiarli si rifà la preparazione dei dati.</p></div>` +
      `<div class="blocco">${contratto("tre file preparati fuori dalla pipeline", "sviluppo, con esito e gruppi, ai servizi in sola lettura")}</div>`;
  }
  if (n.id === "lasso") {
    return blocco + `<div class="blocco"><div class="blocco-titolo"><span class="sigla">K1</span>variabili da consegnare</div>` +
      `<div class="scelte">${S.valoriN.map(v => chip("n", v, v, S.n === v, false, fermi)).join("")}` +
      `<input class="campo-altro" type="number" id="f-altro" min="3" max="${nMassimo()}" placeholder="altro"${fermi ? " disabled" : ""}></div>` +
      `<p class="nota">Il LASSO cerca da solo la penalità che lascia esattamente questo numero di variabili. ` +
      `Al massimo ${nMassimo()}: ogni variabile diventa un qubit, e sono i qubit che il QAOA sa simulare.</p></div>` +
      `<div class="blocco">${contratto("dataset, esito, gruppi, numero di variabili", "i nomi delle variabili scelte, con i pesi")}</div>`;
  }
  if (n.id === "qubo") {
    return blocco + `<div class="blocco"><div class="blocco-titolo"><span class="sigla">K2</span>variabili permutate sui qubit</div>` +
      `<div class="scelte">${AMPIEZZE.map(a => chip("ampiezza", a, `${a}%`, S.ampiezza === a, false, fermi)).join("")}</div>` +
      (S.ampiezza ? `<div class="riga-campi"><label>permutazione n. ${selettore("f-replica", 1, 10, S.replica + 1, fermi)}</label></div>` : "") +
      `<p class="nota">${S.ampiezza ? "Le permutazioni sono fisse: la stessa ampiezza e lo stesso numero danno sempre la stessa disposizione."
        : "0%: le variabili vanno sui qubit nell'ordine del LASSO."}</p></div>` +
      `<div class="blocco"><div class="blocco-titolo">Selezione finale</div><div class="riga-campi">` +
      `<label><span class="simbolo">k</span><input type="number" id="f-k" min="2" max="${nMassimo() - 1}" value="${S.k}"${fermi ? " disabled" : ""}>` +
      ` variabili che il QAOA dovrà scegliere fra quelle del LASSO</label></div></div>` +
      `<div class="blocco">${contratto("dataset, esito, i nomi, k, α, K2", "la matrice, λ₀ e l'ordine delle variabili sui qubit")}</div>`;
  }
  if (n.id === "qaoa") {
    const rumore = S.k3 !== "nessuno", cz = czDi(S.k3), spento = fermi ? " disabled" : "";
    return blocco + `<div class="blocco"><div class="blocco-titolo"><span class="sigla">K3</span>errori dei qubit</div>` +
      `<div class="cursore-cz"><input type="range" id="f-cz" min="0" max="${CZ_MASSIMO}" step="0.01" value="${cz}"` +
      ` aria-label="errore della porta CZ, in percentuale"${spento}><output id="f-cz-valore">${testoCz(cz)}</output></div>` +
      `<div class="tacche-cz"><span>0</span><button type="button" class="tacca${S.k3 === "calibrazione" ? " accesa" : ""}" ` +
      `data-azione="k3" data-v="calibrazione" style="left:${100 * CZ_FEZ / CZ_MASSIMO}%"${spento}>ibm_fez</button>` +
      `<span>${num(CZ_MASSIMO, 0)}%</span></div>` +
      `<div class="errori-qubit">${schemaAttuale().map((v, q) => `<button type="button" class="${rumore && v ? "e2" : ""}" ` +
        `aria-pressed="${!!(rumore && v)}" data-azione="qubit" data-v="${q}"${fermi || !rumore ? " disabled" : ""}>q${q + 1}</button>`).join("")}` +
      `${rumore && S.schema ? chip("schema-tesi", 0, "schema della tesi", false, false, fermi) : ""}</div>` +
      `<p class="nota">${rumore
        ? "Rumore sintetico con i valori della calibrazione di ibm_fez sui qubit segnati: un clic su un qubit lo accende o lo spegne " +
          "(predefinito lo schema della tesi, 0 0 1 1 0 ripetuto). Il cursore fissa l'errore della CZ e tutti gli errori " +
          "scalano dello stesso fattore. Permutazioni e intensità riusano angoli e peso del riferimento con la calibrazione e lo stesso schema."
        : "Senza errori il circuito è ideale e la posizione sui qubit non conta. Sposta il cursore per aggiungere il rumore e scegliere i qubit colpiti."}</p></div>` +
      `<div class="blocco">${contratto("la matrice, k, λ₀, α, gli strati e K3", "il peso scelto, 2.000 ripetizioni da 100.000 misure, A1–A3")}</div>`;
  }
  // valutazione: i risultati dell'ultima esecuzione; prima della prima esecuzione, che cosa misura
  const io = `<div class="blocco">${contratto("le variabili del LASSO, l'ottimo e i sottoinsiemi restituiti", "L1, L2, Q1 e R1")}</div>`;
  const e = S.esecuzione;
  if (!e || !e.qaoa || !e.valutazione) {
    return `<p class="nota" style="margin:0 0 14px">${lavoroAttivo() ? "Esecuzione in corso: i risultati compaiono qui alla fine."
        : "Ancora nessuna esecuzione: i risultati compaiono qui alla fine della prima."}</p>` +
      `<div class="blocco"><div class="blocco-titolo">Cosa misura</div>` +
      `<ul class="kpi"><li><b>A1, A2, A3</b> · misure valide, ottimo fra le valide, ottimo restituito dalla pipeline</li>` +
      `<li><b>L1, L2</b> · AUC delle ${S.n} variabili del LASSO e perdita rispetto a tutte le colonne</li>` +
      `<li><b>Q1</b> · AUC dell'ottimo del QUBO, confrontata con le prime ${S.k} del LASSO</li>` +
      `<li><b>R1</b> · AUC media dei sottoinsiemi restituiti nelle 2.000 ripetizioni</li></ul></div>` + io;
  }
  const c = e.configurazione;
  return `<div class="blocco"><div class="blocco-titolo">Ultima esecuzione</div><p class="nota" style="margin:0">` +
      `${esc(e.id)} · ${quando(e.quando)} · ${esc(c.dataset)} · n = ${c.n} · k = ${c.k} · K2 ${c.ampiezza}%` +
      `${c.ampiezza ? ` n. ${c.replica + 1}` : ""} · K3 ${erroreDi(c.errori).breve}${testoSchema(c.schema)}` +
      ` · α = ${num(c.alfa, 3)} · p = ${c.strati}</p></div>` +
    `<div class="blocco"><div class="blocco-titolo">Variabili scelte dal QAOA</div>${htmlQaoa(e.qaoa, c, e)}</div>` +
    `<div class="blocco"><div class="blocco-titolo">AUC della regressione logistica, per paziente sullo sviluppo</div>` +
      `${htmlValutazione(e.valutazione)}</div>` + io;
}

function disegnaCampagna() {
  const c = S.campagna, fermi = lavoroAttivo();
  let valori;
  if (c.k === "K1") {
    valori = `<div class="scelte">${S.valoriN.map(v => chip("c-n", v, v, c.nScelti.has(v), false, fermi)).join("")}` +
      `<input class="campo-altro" type="number" id="f-c-altro" min="3" max="${nMassimo()}" placeholder="altro"${fermi ? " disabled" : ""}></div>` +
      `<p class="nota">Una configurazione per ogni numero di variabili acceso.</p>`;
  } else if (c.k === "K2") {
    valori = `<div class="scelte">${AMPIEZZE.map(a => chip("c-ampiezza", a, `${a}%`, a === 0 || c.ampiezze.has(a), a === 0, fermi || a === 0)).join("")}</div>` +
      `<div class="riga-campi"><label>permutazioni per ampiezza ${selettore("f-repliche", 1, 9, c.repliche, fermi)}</label></div>` +
      `<p class="nota">Il riferimento a 0% è sempre compreso. Il LASSO si esegue una volta sola.</p>`;
  } else {
    valori = `<div class="scelte">${ERRORI.map(e => chip("c-errore", e.id, e.nome, e.id === "nessuno" || c.errori.has(e.id),
      e.id === "nessuno", fermi || e.id === "nessuno")).join("")}</div>` +
      `<p class="nota">Il riferimento senza errori è sempre compreso; con le intensità anche quello con la calibrazione, ` +
      `di cui riusano angoli e peso.</p>`;
  }
  const p = S.pianoCampagna, quante = p ? p.esecuzioni : 0;
  const voci = p ? p.piano.map(v => `<span class="voce-piano${v.rif ? " rif" : ""}">${v.testo}</span>`).join("") : "";
  $("#finestra").innerHTML =
    `<div class="finestra-testa"><span class="finestra-icona">${icona("campagna")}</span><div><h2>Campagna</h2>` +
    `<small>Fa variare un solo regolatore. Gli altri restano quelli impostati nei nodi.</small></div>` +
    `<button type="button" class="icona-bottone piccolo" data-chiudi title="Chiudi">${icona("chiudi")}</button></div>` +
    `<div class="finestra-corpo"><div class="blocco"><div class="blocco-titolo">Regolatore che varia</div>` +
    `<div class="segmenti">${[["K1", "LASSO"], ["K2", "QUBO"], ["K3", "QAOA"]].map(([k, s]) =>
      `<button type="button" data-azione="c-regolatore" data-v="${k}" class="${c.k === k ? "accesa" : ""}"${fermi ? " disabled" : ""}><b>${k}</b>${s}` +
      `</button>`).join("")}</div></div>` +
    `<div class="blocco"><div class="blocco-titolo">Valori di ${c.k}</div>${valori}</div>` +
    `<div class="blocco"><div class="blocco-titolo">Piano<small>${p ? `${quante} configurazioni` : ""}</small></div>` +
    `<div class="piano">${voci}</div><p class="nota${S.erroreCampagna ? " errore" : ""}">${S.erroreCampagna ? esc(S.erroreCampagna) : notaCampagna()}</p></div></div>` +
    `<div class="finestra-piede"><button type="button" class="secondario" data-chiudi>Chiudi</button>` +
    `<button type="button" class="primario" id="avvia-campagna"${fermi || !quante || S.erroreCampagna ? " disabled" : ""}>` +
    `Avvia campagna · ${quante} esecuzioni</button></div>`;
}

function notaCampagna() {
  const p = S.pianoCampagna;
  if (!p) return "";
  const nuovi = p.lasso_nuovi;
  return (nuovi.length ? `${nuovi.length === 1 ? "Serve un LASSO nuovo" : `Servono ${nuovi.length} LASSO nuovi`} (n = ${elenco(nuovi)}).`
    : "Il LASSO è già calcolato.") +
    (p.tarare.length ? ` Prima si tarano α e strati per n = ${elenco(p.tarare)}: alcuni minuti per ciascuno.` : "") +
    (p.gia ? ` ${p.gia === 1 ? "Una configurazione è già nel registro e si salta" : `${p.gia} configurazioni sono già nel registro e si saltano`}.` : "") +
    " Dopo il primo LASSO ti chiedo l'autorizzazione.";
}

/* modifiche dalle finestre */

function cambia(azione, grezzo) {
  if (lavoroAttivo()) return;
  const c = S.campagna, v = Number(grezzo);
  if (azione === "n") { S.n = v; S.schema = null; }
  if (azione === "ampiezza") { S.ampiezza = v; if (!v) S.replica = 0; }
  if (azione === "k3") S.k3 = grezzo;
  if (azione === "qubit") {
    const s = schemaAttuale();
    s[v] = 1 - s[v];
    S.schema = s.join("") === schemaQubit(S.n).join("") ? null : s;
  }
  if (azione === "schema-tesi") S.schema = null;
  if (azione === "c-regolatore") c.k = grezzo;
  if (azione === "c-n") c.nScelti.has(v) ? c.nScelti.delete(v) : c.nScelti.add(v);
  if (azione === "c-ampiezza" && v) c.ampiezze.has(v) ? c.ampiezze.delete(v) : c.ampiezze.add(v);
  if (azione === "c-errore" && grezzo !== "nessuno") c.errori.has(grezzo) ? c.errori.delete(grezzo) : c.errori.add(grezzo);
  cambiato();
}

function cambiato() {
  aggiornaNodi();
  disegnaFinestra();
  aggiornaPiano();
  if (S.aperto === "campagna") aggiornaPianoCampagna();
}

/* ---------- piani e avvio ---------- */

let attesaPiano, attesaCampagna;
function aggiornaPiano() {
  clearTimeout(attesaPiano);
  attesaPiano = setTimeout(async () => {
    if (lavoroAttivo()) return;
    if (!datiPronti()) {
      S.piano = null;
      S.pianoErrore = S.letto ? problemaDati() : null;
      disegnaComando();
      return;
    }
    try {
      S.piano = await api("/api/piano", richiesta());
      S.pianoErrore = null;
    } catch (e) {
      S.piano = null;
      S.pianoErrore = e.message;
    }
    disegnaComando();
  }, 150);
}

function aggiornaPianoCampagna() {
  clearTimeout(attesaCampagna);
  attesaCampagna = setTimeout(async () => {
    const c = S.campagna;
    if (!datiPronti()) {
      S.pianoCampagna = null;
      S.erroreCampagna = problemaDati() || "Leggo la cartella dei dati…";
    } else {
      try {
        const p = await api("/api/piano", richiesta("campagna"));
        S.pianoCampagna = {lasso_nuovi: p.lasso_nuovi, esecuzioni: p.piano.length, gia: p.gia_registrate,
          tarare: p.tarature_da_fare || [],
          piano: p.piano.map(x => ({testo: vocePiano(x, c.k),
            rif: (c.k === "K2" && !x.ampiezza) || (c.k === "K3" && ["nessuno", "calibrazione"].includes(x.errori))}))};
        S.erroreCampagna = null;
      } catch (e) {
        S.pianoCampagna = null;
        S.erroreCampagna = e.message;
      }
    }
    if (S.aperto === "campagna") disegnaCampagna();
  }, 120);
}

function vocePiano(c, regolatore) {
  if (regolatore === "K1") return `n = ${c.n}${c.strati ? ` · p = ${c.strati}` : " · da tarare"}`;
  if (regolatore === "K2") return c.ampiezza ? `${c.ampiezza}% n. ${c.replica + 1}` : "riferimento 0%";
  if (regolatore === "K3") return c.errori === "nessuno" ? "riferimento senza errori" : erroreDi(c.errori).nome + testoSchema(c.schema);
  return `n = ${c.n} · K2 ${c.ampiezza}%${c.ampiezza ? ` n. ${c.replica + 1}` : ""} · K3 ${erroreDi(c.errori).breve}${testoSchema(c.schema)}`;
}

function disegnaComando() {
  const bottone = $("#avvia"), testo = $("#avvia-testo"), nota = $("#nota-avvio");
  const j = lavoroAttivo() ? S.lavoro : null;
  const spenti = ["lasso", "qubo", "qaoa", "valutazione"].filter(s => S.servizi[s] === "spento");
  bottone.classList.toggle("in-corso", !!j);
  $("#apri-campagna").disabled = !!j;
  nota.className = "nota-avvio";
  if (j) {
    testo.textContent = j.fase === "taratura" ? "Taratura in corso…" : j.fase === "lasso" ? "LASSO al lavoro…"
      : j.fase === "attesa" ? "Aspetto l'autorizzazione" : "In corso…";
    nota.textContent = "";
  } else {
    testo.textContent = "Avvia pipeline";
    if (spenti.length) {
      nota.className = "nota-avvio errore";
      nota.textContent = `Non risponde: ${spenti.map(s => s.toUpperCase()).join(" e ")}. I servizi si avviano con docker compose up.`;
    } else if (S.pianoErrore) {
      nota.className = "nota-avvio errore";
      nota.textContent = S.pianoErrore;
    } else if (S.piano) {
      const t = taratura();
      nota.textContent = (t ? `α = ${num(t.alfa, 3)} e p = ${t.strati} dalla taratura.`
        : "Prima esecuzione con questi n e k: prima si tarano α e strati, alcuni minuti.") +
        (S.piano.piano.length > 1 ? " Prima il riferimento con gli errori della calibrazione, di cui si riusano angoli e peso." : "");
    }
  }
  bottone.disabled = !!j || !S.piano || spenti.length > 0;
}

async function avvia(tipo = "esecuzione") {
  if (lavoroAttivo()) return;
  if (!datiPronti()) {
    avviso("errore", esc(problemaDati() || "Leggo ancora la cartella dei dati."), true);
    return;
  }
  try {
    const j = await api("/api/lavori", richiesta(tipo));
    if (tipo !== "esecuzione") chiudiNodo();
    segui(j);
  } catch (e) {
    avviso("errore", esc(e.message), true);
    disegnaComando();
  }
}

async function comando(azione) {
  if (!S.lavoro) return;
  try {
    mostraLavoro(await api(`/api/lavori/${S.lavoro.id}/${azione}`, {}));
  } catch (e) {
    avviso("errore", esc(e.message), true);
  }
}

async function segui(j) {
  const mio = {};
  S.seguo = mio;
  mostraLavoro(j);
  while (S.seguo === mio && ATTIVE.includes(j.fase)) {
    await pausa(j.fase === "attesa" ? 1500 : 1000);
    try { j = await api("/api/lavori/ultimo"); } catch { continue; }
    if (S.seguo !== mio || !j) return;
    mostraLavoro(j);
  }
  if (S.seguo === mio) {
    await caricaStato();
    caricaRegistro();
    aggiornaPiano();
  }
}

/* ---------- lo stato di un lavoro ---------- */

function mostraLavoro(j) {
  const nuovo = !S.lavoro || S.lavoro.id !== j.id;
  const eraAttivo = lavoroAttivo();
  S.lavoro = j;
  if (nuovo && ATTIVE.includes(j.fase)) S.esecuzione = null;
  if (j.ultima) S.esecuzione = j.ultima;
  if (ATTIVE.includes(j.fase)) S.vistoAttivo = j.id;

  aggiornaNodi();
  if (S.aperto && eraAttivo !== lavoroAttivo()) disegnaFinestra();   // sblocca o blocca le impostazioni

  // autorizzazione
  if (j.fase === "attesa") {
    if (S.autorizzaVisto !== j.id) {
      S.autorizzaVisto = j.id;
      if (S.aperto) chiudiNodo();
      apriAutorizzazione(j);
    }
  } else {
    $("#autorizza").hidden = true;
  }

  // avanzamento
  const avanza = j.fase === "lasso" || j.fase === "esecuzione" || j.fase === "taratura";
  $("#avanzamento").hidden = !avanza;
  if (avanza) {
    const c = j.piano[Math.min(j.corrente, j.piano.length - 1)];
    let testo, quota = j.piano.length ? j.fatte.length / j.piano.length : 0;
    if (j.fase === "taratura") {
      const s = j.servizio || "", p = s.startsWith("strati-") ? Number(s.slice(7)) : 0;
      const tp = j.tarando || c;
      testo = `<b>Taratura</b> per n = ${tp.n} e k = ${tp.k} · ` + (s === "lasso" ? "LASSO" : s === "alfa" ? "α con il QUBO"
        : `strati con il QAOA, p = ${p} di ${j.strati_massimi}`) + ` · ${orologio(j.secondi_passo)}`;
      quota = s === "lasso" ? 0 : s === "alfa" ? 0.05 : 0.1 + 0.9 * (p - 1) / j.strati_massimi;
    } else if (j.fase === "lasso") {
      testo = `<b>LASSO</b> per n = ${j.piano[0].n} · ${orologio(j.secondi_passo)}`;
    } else {
      const che = j.fermato ? "si ferma dopo questa esecuzione"
        : j.servizio === "lasso" ? `LASSO per n = ${c.n} · ${orologio(j.secondi_passo)}`
        : j.servizio === "qaoa" ? `QAOA · ${orologio(j.secondi_passo)}`
        : j.servizio === "valutazione" ? `valutazione · ${orologio(j.secondi_passo)}` : "QUBO";
      testo = `<b>Esecuzione ${Math.min(j.corrente + 1, j.piano.length)} di ${j.piano.length}</b> · ` +
        `${vocePiano(c, j.regolatore)} · ${che}`;
    }
    $("#avanzamento-testo").innerHTML = testo;
    $("#avanzamento-barra").style.width = `${(100 * quota).toFixed(1)}%`;
    $("#interrompi").hidden = !!j.fermato;
  }

  // esito, una volta sola per lavoro
  if (!ATTIVE.includes(j.fase) && S.vistoAttivo === j.id) {
    S.vistoAttivo = null;
    if (j.fase === "finito" && j.tipo === "taratura") {
      const t = j.taratura;
      avviso("ok", `Taratura registrata in ${durata(j.secondi)}: α = ${num(t.alfa, 3)}, p = ${t.strati}.`, true);
    } else if (j.fase === "finito") {
      avviso("ok", j.campagna
        ? `Campagna <span class="nome-campagna">${esc(j.campagna)}</span> completata: ${j.fatte.length} esecuzioni registrate. ` +
          `<button type="button" class="collegamento" data-apri-registro="${esc(j.campagna)}">Apri il registro</button>`
        : `Esecuzione registrata in ${durata(j.secondi)}${j.fatte.length
            ? ` · A3 ${pct(j.fatte[j.fatte.length - 1].A3)} · R1 ${num(j.fatte[j.fatte.length - 1].R1, 3)}` : ""}. ` +
          `<button type="button" class="collegamento" data-apri-registro="">Apri il registro</button>`);
    } else if (j.fase === "annullato") {
      avviso("neutro", `Lavoro annullato. ${j.fatte.length ? `Restano registrate le ${j.fatte.length} esecuzioni già finite.` : "Nessuna esecuzione registrata."}`);
    } else if (j.fase === "errore") {
      avviso("errore", `<b>Errore${j.servizio ? ` nel ${j.servizio.toUpperCase()}` : ""}.</b> ${esc(j.errore || "")}`, true);
    }
  }
  disegnaComando();
}

function testoCampagna(j) {
  const base = j.piano;
  let t;
  if (j.regolatore === "K2") {
    const ampiezze = [...new Set(base.filter(c => c.ampiezza).map(c => c.ampiezza))];
    const perAmpiezza = base.filter(c => c.ampiezza === ampiezze[0]).length;
    t = `La campagna su K2 prova <b>${base.length} configurazioni</b>: il riferimento senza permutazione e ` +
      `${perAmpiezza} ${perAmpiezza === 1 ? "permutazione" : "permutazioni"} per il ${elenco(ampiezze.map(a => a + "%"))}`;
  } else if (j.regolatore === "K3") {
    const altre = base.map(c => c.errori).filter(e => e !== "nessuno");
    t = `La campagna su K3 prova <b>${base.length} configurazioni</b>: senza errori e con ${elenco(altre.map(e => erroreDi(e).nome))}`;
    if (altre.some(e => e.startsWith("cz-"))) t += "; le intensità riusano angoli e peso della calibrazione";
  } else {
    t = `La campagna su K1 esegue la pipeline per <b>n = ${elenco(base.map(c => c.n))}</b>`;
  }
  const resto = j.lasso_da_fare;
  t += ` (${j.piano.length} esecuzioni)` +
    (resto.length === 1 ? ": serve un altro LASSO." : resto.length ? `: servono altri ${resto.length} LASSO.` : ".");
  return `${t} Ogni esecuzione viene registrata.`;
}

function apriAutorizzazione(j) {
  const l = j.lasso;
  $("#autorizza-sotto").innerHTML = `Ha consegnato ${l.variabili.length} variabili ` +
    `${j.lasso_riusato ? "(risultato già calcolato)" : `in ${durata(l.secondi)}`}, con C = ${sci(l.penalita_C)}. Controllale prima di proseguire.`;
  $("#autorizza-corpo").innerHTML = htmlLasso(l, j.lasso_riusato, false) + `<p class="piano-campagna">${testoCampagna(j)}</p>`;
  $("#autorizza").hidden = false;
  $("#autorizza-via").focus();
}

/* ---------- avvisi ---------- */

function avviso(tipo, html, fisso = false) {
  const el = document.createElement("div");
  el.className = `avviso ${tipo}`;
  el.innerHTML = `<span class="testo-avviso">${html}</span><button type="button" class="chiudi-avviso" aria-label="Chiudi">×</button>`;
  el.querySelector(".chiudi-avviso").addEventListener("click", () => el.remove());
  $("#avvisi").append(el);
  while ($("#avvisi").children.length > 3) $("#avvisi").firstElementChild.remove();
  if (!fisso) setTimeout(() => el.remove(), 8000);
}

/* ---------- risultati, mostrati nel registro ---------- */

function htmlLasso(l, riusato, conSintesi) {
  const massimo = Math.max(...l.pesi.map(Math.abs)) || 1;
  const righe = l.variabili.map((v, i) => {
    const w = l.pesi[i];
    return `<li><span class="pos">${i + 1}</span><span class="var" title="${esc(v)}">${esc(nome(v))}</span>` +
      `<span class="barra-peso"><i class="${w > 0 ? "su" : "giu"}" style="width:${(100 * Math.abs(w) / massimo).toFixed(1)}%"></i></span>` +
      `<span class="val">${num(w, 3)}</span></li>`;
  }).join("");
  const sintesi = !conSintesi ? "" :
    `<div class="sintesi"><span><b>${l.variabili.length}</b> su ${intero(l.colonne_candidate)}</span>` +
    `<span>C = ${sci(l.penalita_C)}</span><span>${l.passi_bisezione} passi di bisezione</span>` +
    `<span>${riusato ? `riusato · ${durata(l.secondi)}` : durata(l.secondi)}</span>` +
    (l.esatto ? "" : `<span class="attenzione">non esatto: tenute quelle con peso maggiore</span>`) + `</div>`;
  return sintesi + `<ol class="pesi">${righe}</ol>` +
    `<p class="legenda"><span><i class="su"></i>peso positivo: aumenta la probabilità dell'esito</span>` +
    `<span><i class="giu"></i>negativo: la riduce</span></p>`;
}

function htmlQubo(q, c, id) {
  MAPPE.set(id, q);
  return `<div class="sintesi"><span>matrice <b>${q.n}×${q.n}</b></span><span>k = ${c.k}</span>` +
    `<span>α = ${num(q.alfa, 3)}</span><span>λ₀ = ${num(q.peso_vincolo, 4)}</span>` +
    `<span>K2 ${c.ampiezza}%${c.ampiezza ? ` · n. ${c.replica + 1} · ${q.variabili_spostate} spostate` : ""}</span>` +
    `</div>` + htmlMappa(q, id);
}

// Scale di colore: la diagonale dal blu notte al turchese, le coppie come la scala "plasma".
const RILEVANZA = [[0, [19, 41, 58]], [.6, [20, 184, 166]], [1, [153, 246, 228]]];
const SOMIGLIANZA = [[0, [33, 27, 74]], [.35, [126, 3, 168]], [.65, [204, 71, 120]], [.85, [248, 149, 64]], [1, [240, 249, 33]]];
function tinta(scala, t) {
  t = Math.max(0, Math.min(1, t));
  let k = 1;
  while (k < scala.length - 1 && scala[k][0] < t) k++;
  const [t0, a] = scala[k - 1], [t1, b] = scala[k], u = (t - t0) / (t1 - t0 || 1);
  return `rgb(${a.map((x, i) => Math.round(x + (b[i] - x) * u)).join(",")})`;
}

function htmlMappa(q, id) {
  const Q = q.matrice, n = Q.length;
  const diagonale = Q.map((riga, i) => riga[i]);
  const coppie = [];
  for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) coppie.push(Q[i][j]);
  const dBasso = Math.min(...diagonale), dAlto = Math.max(...diagonale);
  const cBasso = Math.min(...coppie), cAlto = Math.max(...coppie);
  const passo = n <= 16 ? 1 : 5;
  let h = `<div class="mappa" data-mappa="${id}" style="--n:${n}"><span></span>`;
  for (let j = 0; j < n; j++) h += `<span class="ind">${j % passo ? "" : j + 1}</span>`;
  for (let i = 0; i < n; i++) {
    h += `<span class="ind">${i % passo ? "" : i + 1}</span>`;
    for (let j = 0; j < n; j++) {
      if (j < i) { h += `<span class="c" style="visibility:hidden"></span>`; continue; }
      // sulla diagonale piu' negativo vuol dire piu' rilevante, fra le coppie piu' alto vuol dire piu' simili
      const t = i === j ? (dAlto > dBasso ? (dAlto - Q[i][i]) / (dAlto - dBasso) : .5)
                        : (cAlto > cBasso ? (Q[i][j] - cBasso) / (cAlto - cBasso) : .5);
      const colore = tinta(i === j ? RILEVANZA : SOMIGLIANZA, t);
      h += `<span class="c" data-i="${i}" data-j="${j}" style="background:${colore}${t > .8 ? `;box-shadow:0 0 10px ${colore}` : ""}"></span>`;
    }
  }
  return h + `</div><p class="legenda"><span><i style="background:${tinta(RILEVANZA, 1)}"></i>diagonale: rilevanza della variabile</span>` +
    `<span><i style="background:${tinta(SOMIGLIANZA, 1)}"></i>coppie: somiglianza fra due variabili</span></p>`;
}

function htmlQubit(q, a) {
  const primo = a && a.selezioni.length ? a.selezioni[0].qubit : [];
  const scelti = new Set(primo), ottimi = new Set((a && a.ottimo) || []);
  return `<ol class="qubit-righe">` + q.variabili_per_qubit.map((v, i) => {
    const da = q.permutazione[i], errore = a && a.errori ? a.errori.schema[i] : 0;
    return `<li><span class="pos">q${i + 1}</span><span class="var" title="${esc(v)}">${esc(nome(v))}</span>` +
      `<span class="etichette">${scelti.has(i) ? `<span class="scelta">restituita</span>` : ""}` +
      `${ottimi.has(i) ? `<span class="ottimo">ottimo</span>` : ""}` +
      `${errore ? `<span class="rumore">errori ibm_fez</span>` : ""}` +
      `${da !== i ? `<span class="spostata">dal posto ${da + 1}</span>` : ""}</span></li>`;
  }).join("") + `</ol>`;
}

function htmlQaoa(a, c, e) {
  const lista = v => `<ol class="scelte-qaoa">${v.map(x => `<li title="${esc(x)}">${esc(nome(x))}</li>`).join("")}</ol>`;
  const w = a.wilson_A3;
  const scelte = a.selezioni.slice(0, 5).map(s => `<li><span>${s.variabili.map(x => esc(nome(x))).join(" · ")}</span>` +
    `<b>${intero(s.volte)}</b></li>`).join("");
  return `<div class="sintesi"><span>p = ${a.strati}</span><span>K3 ${esc(erroreDi(c.errori).nome)}${testoSchema(c.schema)}</span>` +
    `<span>λ = ${num(a.peso, 5)}${a.peso_dato ? " (dal riferimento)" : ""}</span>` +
    `<span>${intero(a.ripetizioni)} ripetizioni da ${intero(a.misure)} misure · m = ${a.candidati}</span>` +
    (a.cz ? `<span>${intero(a.cz)} CZ</span>` : "") + `</div>` +
    `<div class="due-colonne"><div><h5>Restituito più spesso</h5>` +
    (a.selezioni.length ? lista(a.selezioni[0].variabili) : `<p class="nota">Nessuna ripetizione con misure valide.</p>`) +
    `</div><div><h5>Ottimo, provando tutte le combinazioni</h5>${lista(a.variabili_ottimo)}</div></div>` +
    `<ul class="kpi-qaoa">` +
    `<li><b>A1 · misure valide</b>${pct(a.A1)}<small>a caso ${pct(a.caso.A1)}</small></li>` +
    `<li><b>A2 · ottimo fra le valide</b>${pct(a.A2)}<small>a caso ${pct(a.caso.A2)} · P(S*) = ${num(100 * a.P_ottimo, 3)}%</small></li>` +
    `<li><b>A3 · restituisce l'ottimo</b>${pct(a.A3)}<small>${intero(a.successi)} su ${intero(a.ripetizioni)} · ` +
    `IC 95% ${num(100 * w[0], 1)}–${num(100 * w[1], 1)}% · a caso ${pct(a.caso.A3)}</small></li>` +
    `<li><b>Posto dell'ottimo</b>${a.posto_ottimo}º<small>fra i sottoinsiemi validi, per probabilità</small></li>` +
    (e && e.V ? `<li><b>V · rispetto al riferimento</b>${num(e.V.V_var, 3)}<small>per nomi; per qubit ${num(e.V.V_qub, 3)}</small></li>` : "") +
    `</ul>` +
    `<h5 class="sotto-titolo">Sottoinsiemi restituiti nelle ripetizioni</h5><ol class="restituiti">${scelte}</ol>`;
}

function htmlValutazione(v) {
  const a = x => x ? num(x.media, 3) : "—";
  const segno = x => x == null ? "—" : `${x > 0 ? "+" : ""}${num(x, 3)}`;
  const r = v.restituiti, g = v.sottoinsiemi, k = v.k;
  return `<ul class="kpi-qaoa">` +
    `<li><b>R1 · AUC dei restituiti</b>${r ? num(r.R1, 3) : "—"}<small>${r ? `media su ${intero(r.ripetizioni)} ripetizioni, ${r.sottoinsiemi} sottoinsiemi diversi` : "nessuna selezione"}</small></li>` +
    `<li><b>R1 rispetto all'ottimo</b>${r ? segno(r.da_ottimo) : "—"}<small>l'ottimo: ${a(v.qubo.auc_ottimo)}</small></li>` +
    `<li><b>R1 rispetto alle prime ${k} del LASSO</b>${r ? segno(r.da_prime_lasso) : "—"}<small>le prime ${k}: ${a(v.qubo.auc_prime_lasso)}</small></li>` +
    `</ul>` +
    `<p class="gruppi-k">AUC dei gruppi di ${k} variabili: da ${num(g.minimo, 3)} a ${num(g.massimo, 3)}, mediana ${num(g.mediana, 3)}</p>` +
    `<h5 class="sotto-titolo">Le fasi</h5><ul class="kpi-qaoa">` +
    `<li><b>L1 · AUC delle ${v.n} del LASSO</b>${a(v.lasso.auc_n)}<small>± ${num(v.lasso.auc_n.sd, 3)}</small></li>` +
    `<li><b>L2 · perdita rispetto a tutte le colonne</b>${num(v.lasso.perdita, 3)}<small>tutte le colonne: ${a(v.lasso.auc_tutte)}</small></li>` +
    `<li><b>Q1 · AUC dell'ottimo del QUBO</b>${a(v.qubo.auc_ottimo)}<small>${segno(v.qubo.auc_ottimo.media - v.qubo.auc_prime_lasso.media)} sulle prime ${k} del LASSO (${a(v.qubo.auc_prime_lasso)})</small></li>` +
    `</ul>`;
}

/* ---------- registro ---------- */

async function caricaRegistro() {
  try { S.registro = await api("/api/registro"); } catch { return; }
  if (!$("#cassetto").hidden) disegnaRegistro();
}

function apriRegistro(filtro) {
  if (filtro !== undefined) S.filtro = filtro;
  $("#cassetto").hidden = false;
  caricaRegistro().then(disegnaRegistro);
}

function disegnaRegistro() {
  const tutte = S.registro;
  const campagne = [...new Set(tutte.map(e => e.campagna).filter(Boolean))];
  const singole = tutte.filter(e => !e.campagna).length;
  const filtro = $("#filtro");
  filtro.innerHTML = `<option value="">tutte le esecuzioni (${tutte.length})</option>` +
    campagne.map(c => `<option value="${esc(c)}">${esc(c)} (${tutte.filter(e => e.campagna === c).length})</option>`).join("") +
    (singole ? `<option value="-">esecuzioni singole (${singole})</option>` : "");
  filtro.value = S.filtro;
  if (filtro.value !== S.filtro) { S.filtro = ""; filtro.value = ""; }
  const lista = tutte.filter(e => !S.filtro || (S.filtro === "-" ? !e.campagna : e.campagna === S.filtro));
  $("#tabella-registro").innerHTML =
    `<thead><tr><th>quando</th><th>campagna</th><th>n</th><th>k</th><th>K2</th><th>K3</th><th>p</th>` +
    `<th>A3</th><th>R1</th></tr></thead><tbody>` +
    (lista.length ? lista.map(e => {
      const c = e.configurazione;
      return `<tr data-id="${e.id}" class="${e.id === S.dettaglio ? "scelta" : ""}"><td>${quando(e.quando)}</td>` +
        `<td>${e.campagna ? `<span class="nome-campagna">${esc(e.campagna)}</span>` : `<span class="pillola">singola</span>`}</td>` +
        `<td>${c.n}</td><td>${c.k}</td><td>${c.ampiezza}%${c.ampiezza ? ` n.${c.replica + 1}` : ""}</td>` +
        `<td${c.schema ? ` title="qubit con gli errori: ${c.schema}"` : ""}>${erroreDi(c.errori).breve}${c.schema ? " ✱" : ""}</td>` +
        `<td>${c.strati}</td><td>${pct(e.A3)}</td>` +
        `<td>${e.R1 != null ? num(e.R1, 3) : "—"}</td></tr>`;
    }).join("") : `<tr class="riga-vuota"><td colspan="9">Nessuna esecuzione registrata. Compaiono qui appena finiscono.</td></tr>`) +
    "</tbody>";
}

async function apriDettaglio(id) {
  let e;
  try { e = await api(`/api/registro/${id}`); } catch { return; }
  S.dettaglio = id;
  disegnaRegistro();
  const c = e.configurazione, chiave = `r-${e.id}`;
  const testa =
    `<div class="dettaglio-testa"><h3>Esecuzione ${esc(e.id)}</h3>${quando(e.quando)}` +
    `${e.campagna ? ` · campagna <span class="nome-campagna">${esc(e.campagna)}</span>` : " · singola"}` +
    ` · ${esc(c.dataset)} · n = ${c.n} · k = ${c.k} · K2 ${c.ampiezza}%${c.ampiezza ? ` n. ${c.replica + 1}` : ""}` +
    ` · K3 ${erroreDi(c.errori).breve}${testoSchema(c.schema)} · α = ${num(c.alfa, 3)} · p = ${c.strati}` +
    `${e.riferimento ? ` · angoli e peso da ${esc(e.riferimento)}` : ""}</div>`;
  if (e.origine) {      // esecuzione della regia: configurazione, semi e risultati riassunti, senza matrice e misure
    $("#dettaglio").innerHTML = testa +
      `<section class="pannello"><h4>${icona("qaoa")}Risultati (${esc(e.origine)}, ${esc(e.file || "")})</h4>` +
      `<pre class="registro-json">${esc(JSON.stringify({risultati: e.risultati, V: e.V, semi: e.semi,
                                                         secondi: e.secondi}, null, 2))}</pre></section>`;
    return;
  }
  $("#dettaglio").innerHTML = testa +
    `<section class="pannello"><h4>${icona("qaoa")}QAOA</h4>${htmlQaoa(e.qaoa, c, e)}</section>` +
    `<section class="pannello"><h4>${icona("valutazione")}Valutazione</h4>${htmlValutazione(e.valutazione)}</section>` +
    `<section class="pannello"><h4>${icona("lasso")}LASSO</h4>${htmlLasso(e.lasso, e.lasso_riusato, true)}</section>` +
    `<section class="pannello"><h4>${icona("qubo")}QUBO</h4>${htmlQubo(e.qubo, c, chiave)}</section>` +
    `<section class="pannello"><h4>${icona("qaoa")}Variabili sui qubit</h4>${htmlQubit(e.qubo, e.qaoa)}</section>`;
}

/* ---------- eventi ---------- */

function collega() {
  document.addEventListener("click", ev => {
    const t = ev.target;
    const avviaNodo = t.closest("[data-avvia]");
    if (avviaNodo) {
      const n = NODI.find(x => x.id === avviaNodo.dataset.avvia);
      avvia();
      return;
    }
    const apri = t.closest("[data-apri]");
    if (apri) { apriNodo(apri.dataset.apri); return; }
    if (t.closest("[data-chiudi]")) { chiudiNodo(); return; }
    const azione = t.closest("[data-azione]");
    if (azione && !azione.disabled) { cambia(azione.dataset.azione, azione.dataset.v); return; }
    if (t.closest("#avvia-campagna")) { avvia("campagna"); return; }
    const registro = t.closest("[data-apri-registro]");
    if (registro) apriRegistro(registro.dataset.apriRegistro);
  });
  $("#finestra-nodo").addEventListener("click", ev => { if (ev.target.id === "finestra-nodo") chiudiNodo(); });
  // mentre la pallina scorre si aggiorna solo il valore; la scelta si registra quando si lascia il cursore
  $("#finestra").addEventListener("input", ev => {
    if (ev.target.id === "f-cz") $("#f-cz-valore").textContent = testoCz(Number(ev.target.value));
  });
  $("#finestra").addEventListener("change", ev => {
    const id = ev.target.id, v = ev.target.value;
    if (lavoroAttivo()) return;
    if (id === "f-altro" || id === "f-c-altro") {
      const n = Math.round(Number(v));
      if (n >= 3 && n <= nMassimo()) {
        if (!S.valoriN.includes(n)) S.valoriN = ordina(new Set([...S.valoriN, n]));
        if (id === "f-altro") { S.n = n; S.schema = null; } else S.campagna.nScelti.add(n);
      }
    }
    if (id === "f-cz") S.k3 = idDaCz(Number(v));
    if (id === "f-replica") S.replica = Number(v) - 1;
    if (id === "f-repliche") S.campagna.repliche = Number(v);
    if (id === "f-k") { const k = Math.round(Number(v)); if (k >= 2 && k < nMassimo()) S.k = k; }
    cambiato();
  });
  document.addEventListener("keydown", ev => {
    if (ev.key !== "Escape") return;
    if (!$("#finestra-nodo").hidden) chiudiNodo();
    else if (!$("#cassetto").hidden) $("#cassetto").hidden = true;
  });

  $("#avvia").addEventListener("click", () => avvia());
  $("#apri-campagna").addEventListener("click", () => apriNodo("campagna"));
  $("#autorizza-via").addEventListener("click", () => comando("autorizza"));
  $("#annulla").addEventListener("click", () => comando("annulla"));
  $("#interrompi").addEventListener("click", () => comando("annulla"));
  $("#zoom-meno").addEventListener("click", () => zoomA(V.z / 1.2));
  $("#zoom-piu").addEventListener("click", () => zoomA(V.z * 1.2));
  $("#zoom-cursore").addEventListener("input", ev => zoomA(Number(ev.target.value) / 100));
  $("#zoom-adatta").addEventListener("click", adatta);
  $("#apri-registro").addEventListener("click", () => apriRegistro());
  $("#chiudi-registro").addEventListener("click", () => { $("#cassetto").hidden = true; });
  $("#filtro").addEventListener("change", ev => { S.filtro = ev.target.value; disegnaRegistro(); });
  $("#tabella-registro").addEventListener("click", ev => {
    const riga = ev.target.closest("tr[data-id]");
    if (riga) apriDettaglio(riga.dataset.id);
  });

  const suggerimento = $("#suggerimento");
  document.addEventListener("mousemove", ev => {
    const cella = ev.target.closest && ev.target.closest(".mappa .c[data-i]");
    const q = cella && MAPPE.get(cella.parentElement.dataset.mappa);
    if (!q) { suggerimento.hidden = true; return; }
    const i = Number(cella.dataset.i), j = Number(cella.dataset.j);
    const vi = esc(nome(q.variabili_per_qubit[i])), vj = esc(nome(q.variabili_per_qubit[j]));
    suggerimento.innerHTML = i === j
      ? `q${i + 1} · ${vi}<br><small>diagonale, rilevanza · Q = ${num(q.matrice[i][i], 4)}</small>`
      : `q${i + 1} · ${vi}<br>q${j + 1} · ${vj}<br><small>coppia, somiglianza · Q = ${num(q.matrice[i][j], 4)}</small>`;
    suggerimento.hidden = false;
    suggerimento.style.left = `${Math.min(ev.clientX + 14, window.innerWidth - suggerimento.offsetWidth - 8)}px`;
    suggerimento.style.top = `${Math.min(ev.clientY + 14, window.innerHeight - suggerimento.offsetHeight - 8)}px`;
  });
}

/* ---------- avvio della pagina ---------- */

async function inizio() {
  costruisciTela();
  posiziona();
  collega();
  collegaTela();
  aggiornaNodi();
  adatta();
  await caricaStato();
  await caricaRegistro();
  let j = null;
  try { j = await api("/api/lavori/ultimo"); } catch { j = null; }
  if (j) {
    segui(j);
  } else {
    // l'ultima esecuzione del portale: quelle della regia non hanno matrice e misure da mostrare nei nodi
    const ultima = S.registro.find(e => !e.origine);
    if (ultima) try { S.esecuzione = await api(`/api/registro/${ultima.id}`); } catch { /* si parte vuoti */ }
  }
  aggiornaNodi();
  aggiornaPiano();
  setInterval(caricaStato, 20000);
}

inizio();
