# Build with: az acr build -r <acr> -t wms:<tag> vm-workloads/apps/wms
# --build-arg PIP_INDEX_URL is not needed: the approved PyPI proxy is the default below.
FROM python:3.12-slim
ENV PIP_INDEX_URL=https://packagefeedproxy.microsoft.io/pypi/simple PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app.py .
RUN useradd -r -u 10001 wms
USER 10001
EXPOSE 8080
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8080"]
