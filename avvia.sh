#!/usr/bin/env bash
# Avvia i quattro servizi e il portale. Il dataset si legge da data/processed/preparato/ (sviluppo.parquet,
# test.parquet e descrizione.json: Sezione 3 del README); senza dataset il portale si apre e segnala i file mancanti.
# Serve Docker con Compose; la prima volta costruisce le immagini, e ci vogliono alcuni minuti.
#     bash avvia.sh
set -euo pipefail
cd "$(dirname "$0")/servizi"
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
