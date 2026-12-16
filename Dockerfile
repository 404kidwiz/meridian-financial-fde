FROM node:22-bookworm-slim@sha256:bb1bfa8eeb0ecbb463fc52f1b689d147b73f53cc57ab6cf0d22eb27504e27070 AS ui
WORKDIR /workspace/frontend
RUN npm install -g pnpm@10.32.1
COPY frontend/package.json frontend/pnpm-lock.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm build

FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
WORKDIR /workspace/backend
COPY backend/app/voice/read_model.py app/voice/read_model.py
RUN python -m app.voice.read_model
RUN pip install --no-cache-dir uv==0.12.18 && useradd --system --create-home meridian && mkdir /data && chown meridian /data
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY workflows/ /workspace/workflows/
COPY backend/app/ ./app/
COPY --from=ui /workspace/frontend/dist/ /workspace/frontend/dist/
# Keep packaged code root-owned and readable when built from a private checkout.
RUN chmod -R a+rX,go-w /workspace/backend/app /workspace/backend/.voice-model /workspace/workflows /workspace/frontend/dist
ENV PATH="/workspace/backend/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 DB_PATH=/data/meridian.sqlite PORT=8080
USER meridian
EXPOSE 8080
CMD ["sh","-c","export INTERNAL_BASE_URL=http://127.0.0.1:$PORT; exec uvicorn app.main:app --host 0.0.0.0 --port $PORT --workers 1 --proxy-headers --forwarded-allow-ips='*' --no-access-log"]
