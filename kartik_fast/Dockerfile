# Multi-stage build for smaller runtime image
FROM python:3.11-slim as builder

WORKDIR /app

# Install dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir --user -r requirements.txt

# Runtime stage
FROM python:3.11-slim

WORKDIR /app

# Copy installed packages from builder
COPY --from=builder /root/.local /root/.local

# Copy app code
COPY app/ app/

# Make sure scripts in .local are usable
ENV PATH=/root/.local/bin:$PATH

# Create data directory for SQLite database
RUN mkdir -p /data

# Run FastAPI
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
