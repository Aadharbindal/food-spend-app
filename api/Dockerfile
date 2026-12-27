# The hosted image: the API by default; `fsa-jobs-server`, which starts `fsa-jobs` and `fsa-backup`,
# is another command of it.
# Build: docker build -t spendish-api api        Check: bash scripts/check-image
# Dependabot updates the pinned digests; api/tests/repo/test_image.py pins the rest.

FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv

FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS build
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
WORKDIR /app
# The libraries first: this layer changes only with the lockfile.
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project
COPY src ./src
RUN uv sync --locked --no-dev --no-editable

FROM python:3.13-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
# pg_dump for `fsa-backup`: it must be at least the server's major version. Group 1000 may read the
# secret files that Render puts in /etc/secrets.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends postgresql-client-17 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 secrets \
    && useradd --uid 10001 --groups secrets --no-create-home --shell /usr/sbin/nologin app
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 DEPLOYMENT=hosted
WORKDIR /app
USER 10001
# The commit, given by the deploy. Last, so that it changes no other layer.
ARG RELEASE
ENV RELEASE=$RELEASE
# `exec`: the server replaces the shell, so it gets the stop signal and no other process holds the
# secrets. Render sets PORT.
CMD ["sh", "-c", "exec uvicorn app.api.app:create_app --factory --no-access-log --host 0.0.0.0 --port ${PORT:-8080}"]
