# Portale di controllo: pagina web e interfaccia REST. Chiama i microservizi
# sulla rete di Docker, compreso il servizio Dati per i dataset, e scrive il
# registro delle esecuzioni nella cartella montata in /registro.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY pipeline.py lavoro.py app.py verifica.py ./
COPY statico ./statico

ENV REGISTRO=/registro/registro.jsonl TARATURE=/registro/tarature.jsonl
EXPOSE 8501
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8501"]
