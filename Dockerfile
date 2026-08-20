# ── Stage 1: Python + Node dependency installation ────────────────────────────
FROM python:3.11-slim AS builder

WORKDIR /app

# Install build tools + Node.js 20 (needed for ESLint JS analysis)
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc g++ curl gnupg ca-certificates && \
    curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*

# Install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# Install ESLint locally for JS analysis
COPY package.json package-lock.json* ./
RUN npm install --omit=dev 2>/dev/null || npm install eslint@8


# ── Stage 2: runtime image ────────────────────────────────────────────────────
FROM python:3.11-slim AS runtime

WORKDIR /app

# Install Node.js runtime (needed to run ESLint)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl gnupg ca-certificates && \
    curl -fsSL https://deb.nodesource.com/setup_20.x | bash - && \
    apt-get install -y --no-install-recommends nodejs && \
    rm -rf /var/lib/apt/lists/*

# Copy Python packages from builder
COPY --from=builder /root/.local /root/.local
ENV PATH=/root/.local/bin:$PATH

# Copy Node modules from builder (ESLint)
COPY --from=builder /app/node_modules ./node_modules

# Copy application source
COPY model/ model/
COPY models/ models/

# Non-root user
RUN useradd -m -u 1000 appuser && chown -R appuser:appuser /app
USER appuser

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/v1/health')"

# Single worker is deliberate: the response cache and the rate-limit table are
# process-local dicts. With 2 workers each holds independent state, so the
# advertised rate limit doubles and the cache hit rate halves. --proxy-headers
# lets uvicorn populate the forwarded client address for the limiter.
CMD ["python", "-m", "uvicorn", "model.service.main:app", \
     "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--proxy-headers"]
