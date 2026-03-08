FROM python:3.11-slim

# System deps: libpq-dev for psycopg2, gcc for C extensions
RUN apt-get update \
    && apt-get install -y --no-install-recommends gcc libpq-dev \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first — layer cached unless requirements.txt changes
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

# Make entrypoint executable
RUN chmod +x /app/docker-entrypoint.sh

# Port for API mode (--api flag); not needed for interactive console mode
EXPOSE 8000

ENTRYPOINT ["/app/docker-entrypoint.sh"]
