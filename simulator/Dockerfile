# Self-hosted DR drill client simulator. Build from the repo root:
#   az acr build -r <acr> -t retail-sim:<tag> -f simulator/Dockerfile .
# The base image tag must match the Playwright version in requirements-dev.txt (1.58.x).
FROM mcr.microsoft.com/playwright/python:v1.58.0-noble
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
# The base image already ships playwright and browsers; install pinned only if the versions drift.
RUN pip install --index-url https://packagefeedproxy.microsoft.io/pypi/simple "playwright==1.58.0" \
    && pip check
COPY simulator ./simulator
RUN rm -rf simulator/runs simulator/.secrets
# /data = persistent run ledger (Azure Files); /secrets = read-only storage-state/users files.
ENV SIM_OUT=/data/runs
VOLUME ["/data"]
USER pwuser
CMD ["python", "-m", "simulator.container"]
