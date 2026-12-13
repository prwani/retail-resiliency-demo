FROM python:3.13-slim-trixie
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8080 RETAIL_ENV=azure RETAIL_SIMULATIONS=0
WORKDIR /app
# SQL Server's Entra/ODBC adapter requires the Microsoft driver, not unixODBC alone.
RUN apt-get update && apt-get upgrade -y && apt-get install -y --no-install-recommends curl ca-certificates unixodbc libgssapi-krb5-2 \
    && curl --fail --silent --show-error https://packages.microsoft.com/config/debian/13/packages-microsoft-prod.deb -o /tmp/ms.deb \
    && dpkg -i /tmp/ms.deb && rm /tmp/ms.deb \
    && apt-get update && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 \
    && apt-get purge -y --auto-remove curl \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home retail
COPY requirements.txt .
RUN pip install --no-cache-dir --index-url https://packagefeedproxy.microsoft.io/pypi/simple -r requirements.txt \
    && pip check \
    && python -m pip uninstall -y pip
COPY retail ./retail
COPY web ./web
RUN chmod -R a=rX /app/retail /app/web
USER 10001
EXPOSE 8080
CMD ["python", "-m", "retail.service", "web"]
