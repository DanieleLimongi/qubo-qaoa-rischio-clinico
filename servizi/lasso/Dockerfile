# Microservizio 1: selezione LASSO. Le versioni delle librerie sono quelle
# dell'ambiente del progetto, cosi' il LASSO da' gli stessi risultati.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY selezione.py app.py ./

# I dati non stanno nell'immagine: arrivano da una cartella montata in /dati.
ENV CARTELLA_DATI=/dati N_MASSIMO=40
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
