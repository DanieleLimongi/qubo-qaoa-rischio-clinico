#!/usr/bin/env bash
# Ferma i servizi e il portale avviati da avvia_esempio.sh (o da docker compose in servizi/).
#     bash ferma.sh
set -euo pipefail
cd "$(dirname "$0")/servizi"
docker compose down
