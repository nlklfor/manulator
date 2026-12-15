FROM python:3.12-slim


COPY --from=ghcr.io/astral-sh/uv:latest /uv /bin/uv


# Packages go outside /app, so the code shared by docker compose does not hide them
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
ENV PATH="/opt/venv/bin:$PATH"


WORKDIR /app


# Things the slim image does not include: libgomp (for torchaudio), git, and a C compiler
# (gcc, libc6-dev), which Triton needs to build the GPU code of the local language model
# (e.g. Qwen3.5) the first time it runs on the GPU
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 git gcc libc6-dev \
    && rm -rf /var/lib/apt/lists/*

# ML service and Kraken (Python 3.12)
# The cache mount keeps downloaded packages between builds, so changing a dependency
# does not download torch again
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    UV_LINK_MODE=copy uv sync --locked --no-dev

COPY . .

EXPOSE 8001

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8001", "--reload"]
