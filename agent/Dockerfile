FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1

RUN apt-get update && apt-get install -y --no-install-recommends \
    openssh-client ca-certificates \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -s /bin/bash agent
WORKDIR /app

COPY pyproject.toml /app/pyproject.toml
RUN pip install --no-cache-dir paramiko==3.4.0 pydantic==2.7.4

COPY agent /app/agent

RUN mkdir -p /var/log/agent /var/lib/agent /var/lib/agent-state \
    && chown -R agent:agent /var/log/agent /var/lib/agent /var/lib/agent-state

USER agent
CMD ["sleep", "infinity"]
