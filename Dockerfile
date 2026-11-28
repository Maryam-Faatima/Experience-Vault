FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=7860 HF_HOME=/home/user/.cache/huggingface
# Hugging Face Spaces runs the container as user 1000 on port 7860; docker-compose sets PORT=8000.
RUN useradd -m -u 1000 user
WORKDIR /home/user/app

COPY --chown=user requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Real BGE embeddings (CPU-only torch keeps the image smaller). Build with --build-arg WITH_BGE=0 to skip.
ARG WITH_BGE=1
RUN if [ "$WITH_BGE" = "1" ]; then \
      pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu && \
      pip install --no-cache-dir sentence-transformers; \
    fi
USER user
RUN if [ "$WITH_BGE" = "1" ]; then \
      python -c "from sentence_transformers import SentenceTransformer; SentenceTransformer('BAAI/bge-small-en-v1.5')"; \
    fi

COPY --chown=user app ./app
COPY --chown=user eval ./eval
COPY --chown=user tests ./tests
COPY --chown=user samples ./samples

EXPOSE 7860
CMD ["sh", "-c", "uvicorn app.api:app --host 0.0.0.0 --port ${PORT}"]
