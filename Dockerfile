FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Optional: real BGE embeddings (large download). Build with --build-arg WITH_BGE=1
ARG WITH_BGE=0
RUN if [ "$WITH_BGE" = "1" ]; then pip install --no-cache-dir sentence-transformers; fi

COPY app ./app
COPY ui ./ui
COPY eval ./eval
COPY tests ./tests
COPY samples ./samples

EXPOSE 8000 8501
CMD ["uvicorn", "app.api:app", "--host", "0.0.0.0", "--port", "8000"]
