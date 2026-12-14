FROM node:24-bookworm-slim AS frontend
WORKDIR /build
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.13-slim-bookworm
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PDV_DB=/data/pdv.sqlite3 PDV_WEB=/app/web
RUN useradd --uid 16001 --create-home pdv && install -d -m 0700 -o pdv -g pdv /data
WORKDIR /app
COPY backend/requirements.txt /app/requirements.txt
RUN python -m pip install --no-cache-dir -r /app/requirements.txt
COPY backend/pdv /app/pdv
COPY --from=frontend /build/dist /app/web
USER pdv
EXPOSE 8000
CMD ["sh","-c","exec python -m uvicorn pdv.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1 --no-proxy-headers"]
