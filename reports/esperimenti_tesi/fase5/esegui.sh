#!/bin/bash
# Fase 5, i quattro controlli pesanti (solo sviluppo, il test non si legge):
#   1. CV annidata (punti 05 e 12, con alfa = 0,4), da sola perche' e' la piu' pesante in memoria;
#   2. LASSO con i valori limitati (08, 12), calibrazione sullo sviluppo (07), candidati e misure (13, 21), insieme.
# Ogni script scrive il suo .txt (e .json) in questa cartella; qui solo l'avanzamento.
#     bash reports/esperimenti_tesi/fase5/esegui.sh
cd "$(dirname "$0")/../../.." || exit 1
F=reports/esperimenti_tesi/fase5
P=".venv/bin/python -u"
ora() { date +%H:%M; }
inizio=$(date +%s)

echo "[$(ora)] 1/2 CV annidata (05, 12, alfa 0,4): circa 17 minuti"
t=$(date +%s)
$P $F/cv_annidata.py > $F/cv_annidata.log 2>&1 || { echo "[$(ora)] CV annidata NON riuscita (log $F/cv_annidata.log)"; exit 1; }
echo "[$(ora)] CV annidata fatta in $(( ($(date +%s) - t) / 60 )) min"

echo "[$(ora)] 2/2 LASSO con i valori limitati, calibrazione, candidati e misure, insieme: circa 7 minuti"
t=$(date +%s)
$P $F/lasso_winsor.py > $F/lasso_winsor.log 2>&1 & a=$!
$P $F/calibrazione_sviluppo.py > $F/calibrazione_sviluppo.log 2>&1 & b=$!
FILI=16 $P $F/candidati_misure.py > $F/candidati_misure.log 2>&1 & c=$!
errori=0
for x in "$a:lasso_winsor" "$b:calibrazione_sviluppo" "$c:candidati_misure"; do
  if wait "${x%%:*}"; then echo "[$(ora)] ${x#*:} fatta"; else echo "[$(ora)] ${x#*:} NON riuscita (log $F/${x#*:}.log)"; errori=1; fi
done
echo "[$(ora)] fase 5 finita in $(( ($(date +%s) - inizio) / 60 )) min$([ $errori = 1 ] && echo ', CON ERRORI')"
exit $errori
