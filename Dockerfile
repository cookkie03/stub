# syntax=docker/dockerfile:1.7
# Stub — one container: FastAPI + in-process scheduler + audio worker child (D019, D029).
# `docker compose up -d` builds everything, audio models included (downloaded once, then cached in a layer).

FROM node:22-alpine AS frontend
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY index.html vite.config.js ./
COPY public ./public
COPY src ./src
RUN npm run build

FROM python:3.12-slim AS app
ARG AUDIO=1
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 \
    CURATOR_DATA_DIR=/app/data CURATOR_STATIC_DIR=/app/static CURATOR_MODELS_DIR=/opt/models \
    HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TF_CPP_MIN_LOG_LEVEL=3 OMP_NUM_THREADS=2 MALLOC_ARENA_MAX=2 \
    NUMBA_CACHE_DIR=/tmp/numba XDG_CACHE_HOME=/tmp/cache
WORKDIR /app
RUN apt-get update \
 && if [ "$AUDIO" = "1" ]; then apt-get install -y --no-install-recommends ffmpeg curl; fi \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 10001 --create-home --shell /usr/sbin/nologin curator
COPY backend/requirements.txt backend/requirements-audio.txt ./
RUN pip install -r requirements.txt \
 && if [ "$AUDIO" = "1" ]; then pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements-audio.txt; fi
# laion-clap loads three tokenizers at import and the RoBERTa config: bake them in, the container runs offline.
# (RoBERTa weights are not needed: models.py builds the text branch from its config, the checkpoint fills it.)
RUN if [ "$AUDIO" = "1" ]; then HF_HUB_OFFLINE=0 TRANSFORMERS_OFFLINE=0 HF_HOME=/opt/hf python -c \
      "from transformers import BertTokenizer, RobertaTokenizer, BartTokenizer, RobertaConfig; \
BertTokenizer.from_pretrained('bert-base-uncased'); RobertaTokenizer.from_pretrained('roberta-base'); \
BartTokenizer.from_pretrained('facebook/bart-base'); RobertaConfig.from_pretrained('roberta-base')"; fi
ENV HF_HOME=/opt/hf
# Essentia EffNet + heads (23 MB) and CLAP slimmed to 764 MB (backend/scripts/fetch_models.sh).
COPY backend/scripts/fetch_models.sh backend/scripts/slim_clap.py /tmp/models-tools/
RUN if [ "$AUDIO" = "1" ]; then CURATOR_MODELS_DIR=/opt/models PYTHON=python sh /tmp/models-tools/fetch_models.sh; fi \
 && rm -rf /tmp/models-tools
COPY backend ./backend
COPY --from=frontend /web/dist ./static
RUN mkdir -p /app/data && chown curator:curator /app/data && chmod -R a+rX /opt/models /opt/hf 2>/dev/null; true
USER curator
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=10s --start-period=40s --retries=3 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/health', timeout=5).status == 200 else 1)"
CMD ["uvicorn", "backend.app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header", "--log-level", "warning"]
