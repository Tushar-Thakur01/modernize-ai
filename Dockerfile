FROM node:22-bookworm-slim AS frontend-build
WORKDIR /app/frontend
ENV NEXT_TELEMETRY_DISABLED=1
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
COPY demo-video/project-demo.mp4 ./public/showcase.mp4
RUN npm run build

FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 NEXT_TELEMETRY_DISABLED=1 NODE_ENV=production
RUN apt-get update && apt-get install -y --no-install-recommends git libstdc++6 ca-certificates \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --create-home --uid 10001 showcase
COPY --from=frontend-build /usr/local/bin/node /usr/local/bin/node
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY --from=frontend-build --chown=showcase:showcase /app/frontend /app/frontend
COPY backend/ backend/
COPY demos/ demos/
COPY scripts/start_showcase.py scripts/start_showcase.py
USER showcase
EXPOSE 10000
CMD ["python", "scripts/start_showcase.py"]
