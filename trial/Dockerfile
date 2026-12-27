# Throwaway: does the PDF worker's protection work on a free Render service? Never merged.
# Build from the repository root: docker build -f trial/Dockerfile .
FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
WORKDIR /app
COPY api/pyproject.toml api/uv.lock ./
COPY api/src ./src
RUN uv sync --locked --no-editable && useradd --uid 10001 --no-create-home app
COPY trial/server.py api/tests/parsers/test_isolation.py api/tests/fixtures/synth/zomato_unicode_names.pdf /trial/
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /trial
USER 10001
CMD ["python", "server.py"]
