# 多階段 build：先用 node 把前端打包，再放進 Python 映像檔，由 FastAPI 一起提供（只開一個 port）

FROM node:22-alpine AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY backend/app backend/app
COPY data/seed data/seed
COPY data/kb data/kb
COPY data/wealth data/wealth
COPY data/demo data/demo
COPY data/credit data/credit
COPY data/compliance data/compliance
COPY data/marketing data/marketing
COPY data/research data/research
COPY data/service_qa data/service_qa
COPY data/partner data/partner
COPY data/auth data/auth
# 帳號檔、帳號稽核、自動產生的 token 密鑰寫在 data/runtime/（不進 git；容器以 root 執行，可寫）
RUN mkdir -p data/runtime
COPY --from=frontend /build/dist frontend/dist
WORKDIR /srv/backend
EXPOSE 3300
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:3300/api/health', timeout=4)" || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "3300"]
