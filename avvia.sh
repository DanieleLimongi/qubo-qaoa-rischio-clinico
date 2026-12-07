#!/usr/bin/env bash
# Avvia i cinque servizi e il portale. I dataset si caricano dal portale, nel blocco Dati, e il servizio Dati li
# salva in data/dataset/ (Sezione 1 del README).
# Serve Docker con Compose; la prima volta costruisce le immagini, e ci vogliono alcuni minuti.
#     bash avvia.sh
set -euo pipefail
cd "$(dirname "$0")/servizi"
mkdir -p ../data/dataset        # la crea l'utente, non Docker: il servizio Dati deve poterci scrivere
docker compose up --build --detach

printf 'Attendo il portale'
for _ in $(seq 1 120); do
  if curl -fs -o /dev/null http://localhost:8501/; then
    echo
    echo "Pronto. Portale: http://localhost:8501  ·  per fermare tutto: bash ferma.sh"
    exit 0
  fi
  printf '.'
  sleep 2
done
echo
echo "Il portale non risponde ancora. Messaggi dei servizi: docker compose -f servizi/docker-compose.yml logs" >&2
exit 1
