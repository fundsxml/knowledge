# Read-only FundsXML knowledge MCP server over Streamable HTTP (http://<host>:8000/mcp).
#
#   docker build -t fundsxml-mcp .                                   # packs of the latest release
#   docker build -t fundsxml-mcp --build-arg KNOWLEDGE_RELEASE=v0.2.0 .
#   docker run --rm -p 8000:8000 fundsxml-mcp
#   docker run --rm -p 8000:8000 fundsxml-mcp --allowed-host mcp.example.org --trust-proxy   # behind a proxy
#   docker run --rm -p 8000:8000 -v "$PWD/dist:/packs:ro" fundsxml-mcp                        # own packs

FROM python:3.12-slim AS packs
ARG KNOWLEDGE_RELEASE=latest
COPY scripts/fetch_packs.py /fetch_packs.py
RUN python /fetch_packs.py --release "$KNOWLEDGE_RELEASE" --out /packs

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --system --uid 10001 --home-dir /app app
WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY fundsxml_knowledge ./fundsxml_knowledge
RUN pip install --no-cache-dir '.[server]' && rm -rf /root/.cache
COPY --from=packs /packs /packs
USER app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=3)"
ENTRYPOINT ["fundsxml-mcp", "--http", "--host", "0.0.0.0", "--port", "8000", "--pack", "/packs"]
