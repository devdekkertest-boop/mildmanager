# Imagem do MildManager
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dependências primeiro (melhor cache de build)
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Código do projeto
COPY . .

# Usuário sem privilégios
RUN useradd --create-home --uid 10001 mildmanager \
    && mkdir -p /app/data/transcripts /app/logs \
    && chown -R mildmanager:mildmanager /app
USER mildmanager

# Volumes: banco SQLite e logs sobrevivem a recriações do contêiner
VOLUME ["/app/data", "/app/logs"]

CMD ["python", "-u", "bot.py"]
