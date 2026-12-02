# Microservizio 2: matrice QUBO. Le versioni delle librerie sono quelle
# dell'ambiente del progetto, cosi' i calcoli danno gli stessi numeri.
FROM python:3.12-slim

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY matrice.py taratura.py app.py ./

# I dati non stanno nell'immagine: arrivano da una cartella montata in /dati.
ENV CARTELLA_DATI=/dati N_MASSIMO=40 SEME_PERMUTAZIONI=2026
EXPOSE 8000
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
