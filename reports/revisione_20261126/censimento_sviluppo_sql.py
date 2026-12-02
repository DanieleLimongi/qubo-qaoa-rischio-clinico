"""Punto 02, controllo piu' pulito (26/11/2026): scrive sql/48c_censimento_sviluppo_storetime.sql.

La query generata contiene l'elenco degli stay_id di sviluppo, cioe' identificativi di MIMIC-IV: si lancia nel
proprio progetto BigQuery e non va condivisa ne' pubblicata (per questo non e' nel pacchetto, 02/12/2026).

E' il censimento di sql/47_censimento_storetime.sql (stesse CTE co ed ev, copiate dal file) letto sulle sole 59.417
permanenze di sviluppo di data/processed/split_v4.csv, elencate nella query: nessun conteggio dell'intera coorte.
Uscita della query: solo conteggi per codice (nessuna riga di paziente). La regola 2 si decide poi in locale con
reports/revisione_20261126/censimento_sviluppo.py.
    .venv/bin/python reports/revisione_20261126/censimento_sviluppo_sql.py
"""
from pathlib import Path

import pandas as pd

R = Path(__file__).resolve().parents[2]
split = pd.read_csv(R / "data/processed/split_v4.csv")
dev = sorted(split.loc[split.set == "sviluppo", "stay_id"].astype(int))
assert len(dev) == 59417 and len(set(dev)) == len(dev), len(dev)

s47 = (R / "sql/47_censimento_storetime.sql").read_text()
inizio, fine = s47.index("WITH co AS ("), s47.index("per_codice AS (")
cte = s47[inizio:fine]
vecchio = "    AND los >= 1\n),"
assert cte.count(vecchio) == 1
da = "  FROM `physionet-data.mimiciv_3_1_icu.icustays`\n"
assert cte.count(da) == 1
cte = cte.replace(da, "  FROM `physionet-data.mimiciv_3_1_icu.icustays` JOIN sviluppo USING (stay_id)\n")
cte = cte.replace("WITH co AS (", "co AS (", 1)

righe = [",".join(str(s) for s in dev[i:i + 100]) for i in range(0, len(dev), 100)]
elenco = ",\n".join(righe)

sql = f"""-- Punto 02, controllo piu' pulito (26/11/2026): censimento dei codici con storetime sul SOLO SVILUPPO.
-- Stesse definizioni di sql/47_censimento_storetime.sql (CTE co ed ev copiate dal file): un valore conta se e'
-- misurato nella finestra [ingresso, ingresso + 24 h) e registrato entro l'ora 24 (storetime); "numerico" = valuenum
-- (chartevents, labevents), value (outputevents), amount (inputevents), sempre (procedureevents).
-- Differenza: la coorte e' ristretta alle {len(dev)} permanenze di sviluppo di data/processed/split_v4.csv, elencate
-- qui sotto come costante e unite a icustays con un join; il test e le permanenze escluse non entrano in nessun conteggio.
-- Generato da reports/revisione_20261126/censimento_sviluppo_sql.py.
-- Uscita: SOLO CONTEGGI, nessuna riga di paziente (circa 3.600 righe):
--   tabella = 'coorte'   n_charttime = numero di permanenze lette (deve essere {len(dev)})
--   tabella = <tabella>  un codice: permanenze di sviluppo con almeno una riga (n_*) e con un valore numerico (num_*)
-- Scaricare in CSV (file locale) e salvare come Download/censimento_sviluppo_storetime.csv.
WITH sviluppo AS (
  SELECT stay_id FROM UNNEST([
{elenco}
  ]) AS stay_id
),
{cte}-- una riga per (codice, permanenza): stessi conteggi di COUNT(DISTINCT) della 47, con un solo raggruppamento grande
presenze AS (
  SELECT tabella, itemid, stay_id,
         LOGICAL_OR(num) AS con_num,
         LOGICAL_OR(in_tempo) AS con_tempo,
         LOGICAL_OR(num AND in_tempo) AS con_num_tempo
  FROM ev
  GROUP BY tabella, itemid, stay_id
),
per_codice AS (
  SELECT tabella, itemid,
         COUNT(*) AS n_charttime,
         COUNTIF(con_num) AS num_charttime,
         COUNTIF(con_tempo) AS n_storetime,
         COUNTIF(con_num_tempo) AS num_storetime
  FROM presenze
  GROUP BY tabella, itemid
)
SELECT 'coorte' AS tabella, CAST(NULL AS INT64) AS itemid,
       COUNT(*) AS n_charttime, CAST(NULL AS INT64) AS num_charttime,
       CAST(NULL AS INT64) AS n_storetime, CAST(NULL AS INT64) AS num_storetime
FROM co
UNION ALL
SELECT * FROM per_codice
ORDER BY tabella, itemid;
"""
uscita = R / "sql/48c_censimento_sviluppo_storetime.sql"
uscita.write_text(sql)
print(f"scritto {uscita.relative_to(R)}: {len(sql) / 1024:.0f} KB, {len(dev)} permanenze di sviluppo")
