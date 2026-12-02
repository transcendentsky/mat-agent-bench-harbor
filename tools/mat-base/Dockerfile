FROM docker.m.daocloud.io/library/python:3.12-slim-bookworm

ENV DEBIAN_FRONTEND=noninteractive
ENV PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
ENV PIP_TRUSTED_HOST=mirrors.aliyun.com

RUN sed -i 's|deb.debian.org|mirrors.aliyun.com|g' /etc/apt/sources.list.d/debian.sources 2>/dev/null || true
RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      bash ca-certificates curl git build-essential xz-utils tar \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/mat_agent_bench
COPY pyproject.toml README.md ./
COPY mat_bench ./mat_bench
RUN pip install --no-cache-dir -e ".[validators]"

WORKDIR /app
