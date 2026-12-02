#!/usr/bin/env bash
# Esperimenti della tesi per una dimensione, in due tempi. Dalla radice del progetto:
#   bash reports/esperimenti_tesi/regia.sh 5            primo tempo: i numeri dell'abstract
#   bash reports/esperimenti_tesi/regia.sh 5 amplia     secondo tempo: controlli di alfa, C3 e C4
#   bash reports/esperimenti_tesi/regia.sh 5 abstract strati   riparte dalla fase indicata (le precedenti sono fatte)
# (oppure 10, 12). Primo tempo: LASSO, alfa, S*, risolutori classici, angoli, strati e peso, C1, C2, AUC, riferimenti.
# Secondo tempo (dopo il primo): controlli di alfa, C3 (permutazioni), C4 (intensita'), AUC e riassunto aggiornati,
# poi le esecuzioni nel registro del portale (data/esecuzioni_storetime).
# Ogni minuto, nelle fasi lunghe, stampa a che punto e' e quanto manca (stima). Si ferma al primo errore.
# Log in reports/esperimenti_tesi/log/n<n>/, tempi e memoria in log/n<n>/costi.tsv, numeri in riassunto_n<n>.txt.
# Parallelismo: a 5 qubit fino a 9 processi (quanti ne sta nella memoria libera), a 10 e 12 un processo con tutti i
# fili. Il 25/11 9 processi insieme a 5 qubit con poca memoria libera hanno fatto cadere tutto: da qui il tetto.
set -u
n=${1:?indicare n: 5, 10 o 12}
tempo=${2:-abstract}
da=${3:-}
cd "$(dirname "$0")/../.."
P=".venv/bin/python -u reports/esperimenti_tesi/regia.py --n $n"
Q=reports/esperimenti_tesi
L=$Q/log/n$n
mkdir -p "$L"

# stime in secondi di ogni fase (misure del 25/11 su questo calcolatore: a 12 qubit una simulazione con gli errori
# dura ~16 s con 16 fili e ~80 s con uno solo; 4 simulazioni insieme sono piu' lente che una dopo l'altra)
# Parallelismo: a 5 qubit piu' processi (una simulazione cosi' piccola non usa piu' fili); a 10 e 12 un solo
# processo che usa tutti i fili, una simulazione dopo l'altra.
declare -A S
case $n in
  5)  S=([lasso]=90 [alfa]=60 [istanze]=15 [classico]=5 [angoli]=30 [strati]=120 [strati_unisci]=5 [c1]=10 [c2]=30
         [c2_unisci]=10 [auc]=60 [riferimenti]=60 [riassunto]=5 [registro]=5
         [alfa_controlli]=120 [c3]=30 [errori_unisci]=5 [c4_controllo]=10 [c4]=20)
      PARTI=9; PARTI_C2=10; PARTI_C4=5 ;;
  10) S=([lasso]=90 [alfa]=90 [istanze]=20 [classico]=5 [angoli]=60 [strati]=300 [strati_unisci]=5 [c1]=15 [c2]=30
         [c2_unisci]=10 [auc]=60 [riferimenti]=60 [riassunto]=5 [registro]=5
         [alfa_controlli]=240 [c3]=30 [errori_unisci]=5 [c4_controllo]=10 [c4]=20)
      PARTI=1; PARTI_C2=1; PARTI_C4=1 ;;
  12) S=([lasso]=90 [alfa]=120 [istanze]=20 [classico]=5 [angoli]=180 [strati]=3000 [strati_unisci]=5 [c1]=30 [c2]=300
         [c2_unisci]=10 [auc]=60 [riferimenti]=60 [riassunto]=5 [registro]=5
         [alfa_controlli]=360 [c3]=270 [errori_unisci]=5 [c4_controllo]=40 [c4]=200)
      PARTI=1; PARTI_C2=1; PARTI_C4=1 ;;
  *)  echo "n deve essere 5, 10 o 12"; exit 1 ;;
esac
# tetto di sicurezza: memoria libera meno 1,5 GB di margine, diviso la memoria di un processo (0,94 GB misurati a 5)
case $n in 5) PER_MB=1100 ;; 10) PER_MB=1500 ;; 12) PER_MB=2300 ;; esac
LIBERA_MB=$(awk '/MemAvailable/ {print int($2 / 1024)}' /proc/meminfo)
PROC=$(( (LIBERA_MB - 1500) / PER_MB ))
[ $PROC -lt 1 ] && { echo "memoria libera $LIBERA_MB MB: troppo poca anche per un processo; chiudere altri programmi"; exit 1; }
# peso totale delle coppie per l'avanzamento degli strati (una coppia con p strati vale 1 + p, 9 pesi per p)
PESO_STRATI=$(( 9 * (2 + 3 + 4 + 5 + 6 + 7) ))   # 1-6 strati a ogni dimensione (STRATI_PROVATI in regia.py)
VECCHIE=$PARTI                                   # a 5 qubit le stime erano fatte con 9 processi
[ $PARTI -gt $PROC ] && PARTI=$PROC
[ $PARTI_C2 -gt $PROC ] && PARTI_C2=$PROC
[ $PARTI_C4 -gt $PROC ] && PARTI_C4=$PROC
FILI_P=$(( $(nproc) / PARTI )); [ $FILI_P -lt 1 ] && FILI_P=1
for f in strati c2 c3 c4; do S[$f]=$(( ${S[$f]} * VECCHIE / PARTI )); done   # meno processi, fasi piu' lunghe

case $tempo in
  abstract) FASI=(lasso alfa istanze classico angoli strati strati_unisci c1 c2 c2_unisci auc riferimenti riassunto)
            nome="primo tempo (numeri dell'abstract)" ;;
  amplia)   FASI=(alfa_controlli c3 errori_unisci c4_controllo c4 auc riassunto registro)
            nome="secondo tempo (controlli di alfa, C3, C4)"
            for f in strati_n$n.json errori_n${n}_c2.json riferimenti_n$n.json; do
              [ -f "$Q/$f" ] || { echo "manca $Q/$f: prima il primo tempo (bash $0 $n)"; exit 1; }
            done ;;
  *)        echo "secondo argomento: niente (primo tempo) oppure amplia"; exit 1 ;;
esac

# un nuovo primo tempo rende vecchi i risultati del secondo tempo della stessa dimensione: si tolgono
if [ "$tempo" = abstract ] && [ -z "$da" ]; then
  vecchi=$(ls $Q/errori_n$n.json $Q/errori_n${n}_parte*.json $Q/c4_n${n}_cz*.json $Q/alfa_controlli_n$n.json \
             $Q/alfa_n${n}_seme*.json 2>/dev/null)
  if [ -n "$vecchi" ]; then
    echo "tolti i risultati del secondo tempo di una catena precedente (vanno rifatti dopo questo primo tempo):"
    echo "$vecchi" | sed 's/^/  /'
    rm -f $vecchi
  fi
fi

SIM=" angoli strati c2 c3 c4 c4_controllo "     # fasi di simulazione: la loro stima si corregge col tempo vero
FATTORE=100                                      # tempo vero / stima, in percento
inizio=$(date +%s)

minuti() { if [ "$1" -lt 60 ]; then echo "meno di 1 min"; else echo "$(( ($1 + 30) / 60 )) min"; fi; }
ora() { date +%H:%M; }
stima() { local f=$1 s=${S[$1]}; [[ $SIM == *" $f "* ]] && s=$(( s * FATTORE / 100 )); echo "$s"; }
resto_dopo() {   # stima delle fasi dopo la posizione $1
  local i tot=0
  for (( i = $1 + 1; i < ${#FASI[@]}; i++ )); do tot=$(( tot + $(stima "${FASI[$i]}") )); done
  echo "$tot"
}

if [ -n "$da" ]; then                            # ripartenza: si tengono solo le fasi da $da in poi
  for i in "${!FASI[@]}"; do [ "${FASI[$i]}" = "$da" ] && break; done
  [ "${FASI[$i]}" = "$da" ] || { echo "fase $da non e' nel $nome: ${FASI[*]}"; exit 1; }
  FASI=("${FASI[@]:$i}")
fi
totale=0
for f in "${FASI[@]}"; do totale=$(( totale + ${S[$f]} )); done
echo "[$(ora)] n = $n, $nome: ${FASI[*]}"
echo "[$(ora)] memoria libera $LIBERA_MB MB: fino a $PARTI processi insieme, $FILI_P fili ciascuno"
echo "[$(ora)] stima: circa $(minuti $totale) (si aggiorna strada facendo)"

fatta() {   # $1 posizione, $2 fase, $3 secondi
  local i=$1 f=$2 dt=$3
  if [ "$f" = strati ] || [ "$f" = c3 ]; then   # la prima fase lunga di simulazione corregge le stime delle altre
    FATTORE=$(( dt * 100 / ${S[$f]} ))
    [ $FATTORE -lt 30 ] && FATTORE=30
    [ $FATTORE -gt 400 ] && FATTORE=400
  fi
  local resto; resto=$(resto_dopo "$i")
  echo "[$(ora)] n = $n: $f fatta in $(minuti $dt) · trascorsi $(minuti $(( $(date +%s) - inizio ))) · mancano circa $(minuti $resto)"
}

avanzamento() {   # $1 fase: "fatto totale" dai log delle parti (per gli strati pesato: una coppia con p strati vale 1+p)
  case $1 in
    strati) cat "$L"/strati_parte*.log 2>/dev/null |
              awk -v tot="$PESO_STRATI" '/^p [0-9]+ d [0-9]+:/ {s += 1 + $2} END {print s + 0, tot}' ;;
    c2)     echo "$(cat "$L"/c2_parte*.log 2>/dev/null | grep -cE '^(controllo:|d [0-9]+:)') 10" ;;
    c3)     echo "$(cat "$L"/c3_parte*.log 2>/dev/null | grep -c ': A1 ') 9" ;;
    c4)     echo "$(cat "$L"/c4_parte*.log 2>/dev/null | grep -c 'finita in') 5" ;;
  esac
}
unita() { case $1 in strati) echo "coppie (pesate per strati)";; c2) echo "pesi e controllo";; c3) echo "permutazioni";; c4) echo "intensita'";; esac; }

passo() {   # $1 posizione, $2 fase, poi gli argomenti: una fase da sola
  local i=$1 f=$2; shift 2
  local t=$(date +%s)
  $P --fase "$f" "$@" > "$L/$f.log" 2>&1 || { echo "[$(ora)] n = $n: fase $f NON riuscita (log $L/$f.log)"; exit 1; }
  fatta "$i" "$f" $(( $(date +%s) - t ))
}

parti() {   # $1 posizione, $2 fase, $3 numero di parti: in parallelo, con un aggiornamento al minuto
  local i=$1 f=$2 k=$3 pids=() j vivi errori=0 giri=0
  local t=$(date +%s)
  rm -f "$L/${f}_parte"*.log
  for j in $(seq 0 $(( k - 1 ))); do
    FILI=$FILI_P $P --fase "$f" --parte "$j" --parti "$k" > "$L/${f}_parte$j.log" 2>&1 &
    pids+=($!)
  done
  while :; do
    vivi=0
    for j in "${pids[@]}"; do kill -0 "$j" 2>/dev/null && vivi=1; done
    [ $vivi = 0 ] && break
    sleep 5
    giri=$(( giri + 1 ))
    if [ $(( giri % 12 )) = 0 ]; then
      read -r fatto tot <<< "$(avanzamento "$f")"
      local passati=$(( $(date +%s) - t )) qui
      if [ "$fatto" -gt 0 ]; then qui=$(( passati * (tot - fatto) / fatto )); else qui=$(( $(stima "$f") - passati )); fi
      [ "$qui" -lt 0 ] && qui=0
      echo "[$(ora)]   $f: $fatto/$tot $(unita "$f") · mancano circa $(minuti $qui) per questa fase, $(minuti $(( qui + $(resto_dopo "$i") ))) in tutto"
    fi
  done
  for j in "${pids[@]}"; do wait "$j" || errori=1; done
  [ $errori = 0 ] || { echo "[$(ora)] n = $n: fase $f NON riuscita (log $L/${f}_parte*.log)"; exit 1; }
  fatta "$i" "$f" $(( $(date +%s) - t ))
}

for i in "${!FASI[@]}"; do
  f=${FASI[$i]}
  case $f in
    strati)        parti "$i" strati $PARTI ;;
    strati_unisci) passo "$i" strati_unisci --parti $PARTI ;;
    c2)            parti "$i" c2 $PARTI_C2 ;;
    c2_unisci)     passo "$i" c2_unisci --parti $PARTI_C2 ;;
    c3)            parti "$i" c3 $PARTI ;;
    errori_unisci) passo "$i" errori_unisci --parti $PARTI ;;
    c4)            parti "$i" c4 $PARTI_C4 ;;
    *)             passo "$i" "$f" ;;
  esac
done
echo "[$(ora)] n = $n: $nome finito in $(minuti $(( $(date +%s) - inizio ))); i numeri sono in $Q/riassunto_n$n.txt"
