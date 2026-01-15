# WhatsApp FastAPI Service

A production-ready FastAPI service for ingesting and querying WhatsApp-like messages with HMAC signature verification, idempotency, and observability features.

## Features

- ✅ HMAC-SHA256 signature verification on raw request body
- ✅ RESTful API with pagination and filtering
- ✅ Statistics and aggregations
- ✅ Structured JSON logging
- ✅ Health checks (liveness and readiness)
- ✅ Docker containerization

## Quick Start

### Prerequisites

- Docker and Docker Compose
- Make (optional, for convenience commands)

### Running the Service

```bash
# Start the service
make up

# Or using docker-compose directly
docker-compose up --build -d

# Wait a few seconds for startup, then verify
curl http://localhost:8000/health/ready
```

The service will be available at:
- **API**: http://localhost:8000
- **Health checks**: http://localhost:8000/health/live, http://localhost:8000/health/ready
- **Metrics**: http://localhost:8000/metrics

### Stopping the Service

```bash
# Stop and remove containers, networks, and volumes
make down

# Or using docker-compose directly
docker-compose down -v
```

## API Endpoints

### 1. POST /webhook

Ingest inbound WhatsApp-like messages with signature verification.

**Request:**
```bash
# Compute HMAC-SHA256 signature
BODY='{"message_id":"m1","from":"+919876543210","to":"+14155550100","ts":"2025-01-15T10:00:00Z","text":"Hello"}'
SIGNATURE=$(echo -n "$BODY" | openssl dgst -sha256 -hmac "testsecret" | cut -d' ' -f2)

# Send request
curl -X POST http://localhost:8000/webhook \
  -H "Content-Type: application/json" \
  -H "X-Signature: $SIGNATURE" \
  -d "$BODY"
```

**Response:**
```json
{"status": "ok"}
```

**Validation:**

- `from`, `to`: E.164 format (e.g., +919876543210)
- `ts`: ISO-8601 UTC timestamp with Z suffix
- `text`: Optional, max 4096 characters

**Error Responses:**
- `401`: Invalid or missing signature
- `422`: Validation error (invalid payload)


**Query Parameters:**
- `limit` (default: 50, max: 100): Number of messages per page
- `offset` (default: 0): Number of messages to skip
- `from`: Filter by sender phone number
- `since`: Filter by timestamp (ISO-8601)
- `q`: Text search (case-insensitive)

**Examples:**
```bash
# Basic listing
curl "http://localhost:8000/messages"

# Pagination
curl "http://localhost:8000/messages?limit=10&offset=20"

# Filter by sender
curl "http://localhost:8000/messages?from=%2B919876543210"

# Filter by timestamp
curl "http://localhost:8000/messages?since=2025-01-15T09:00:00Z"

# Text search
curl "http://localhost:8000/messages?q=hello"

# Combined filters
curl "http://localhost:8000/messages?from=%2B919876543210&limit=5&q=hello"
```

**Response:**
```json
{
  "data": [
    {
      "message_id": "m1",
      "from": "+919876543210",
      "to": "+14155550100",
      "ts": "2025-01-15T10:00:00",
      "text": "Hello"
    }
  ],
  "total": 100,
  "limit": 50,
  "offset": 0
}
```

**Ordering:** Messages are sorted by `ts` ASC, then `message_id` ASC.

### 3. GET /stats

Get message statistics and aggregations.

**Example:**
```bash
curl "http://localhost:8000/stats"
```

**Response:**
```json
{
  "total_messages": 150,
  "senders_count": 25,
  "messages_per_sender": [
    {"from": "+919876543210", "count": 45},
    {"from": "+14155550100", "count": 30}
  ],
  "first_message_ts": "2025-01-15T09:00:00",
  "last_message_ts": "2025-01-15T18:30:00"
}
```

### 4. GET /metrics

Prometheus-compatible metrics endpoint.

**Example:**
```bash
curl "http://localhost:8000/metrics"
```

**Key Metrics:**
- `http_requests_total{path, status}`: Total HTTP requests by path and status
- `webhook_requests_total{result}`: Webhook requests by result (created, duplicate, invalid_signature)
- `request_latency_ms`: Request latency histogram in milliseconds

### 5. GET /health/live

Liveness probe - returns 200 if the application is running.

```bash
curl "http://localhost:8000/health/live"
# Response: {"status": "alive"}
```

### 6. GET /health/ready

Readiness probe - returns 200 if the application is ready to serve traffic.

```bash
curl "http://localhost:8000/health/ready"
# Response: {"status": "ready"}
```

Returns 503 if:
- Database is not reachable
- Database schema is not applied
- WEBHOOK_SECRET is not set

## Configuration

Environment variables (set in `.env` file):

```bash
# Required
WEBHOOK_SECRET=your-secret-key-here

# Optional
DATABASE_URL=sqlite:////data/app.db
LOG_LEVEL=INFO
APP_NAME=whatsapp-fastapi
```

## Design Decisions

### HMAC Signature Verification

**Implementation:**
- Signature is computed on the **raw request body bytes** (not parsed JSON)
- Uses HMAC-SHA256 with the `WEBHOOK_SECRET` environment variable
- Signature is passed via `X-Signature` HTTP header
- Timing-safe comparison using `hmac.compare_digest()` to prevent timing attacks

**Flow:**
1. Read raw request body: `raw_body = await request.body()`
2. Compute expected signature: `hmac.new(secret, raw_body, sha256).hexdigest()`
3. Compare with provided signature using constant-time comparison
4. Only parse and validate JSON after signature verification succeeds

**Why raw body?**
- Ensures signature verification is independent of JSON parsing
- Prevents attacks that exploit JSON serialization differences
- Matches industry standards (e.g., GitHub webhooks, Stripe webhooks)

### Pagination Contract

**Design:**
- **Cursor-free pagination** using `limit` and `offset` parameters
- Default limit: 50, maximum: 100
- Response includes `total`, `limit`, and `offset` for client-side pagination logic

**Response structure:**
```json
{
  "data": [...],      // Array of messages
  "total": 150,       // Total count matching the filter
  "limit": 50,        // Requested limit (echoed back)
  "offset": 0         // Requested offset (echoed back)
}
```

**Ordering guarantee:**
- Primary sort: `ts` ASC (timestamp ascending)
- Secondary sort: `message_id` ASC (for deterministic ordering when timestamps are equal)

**Why this approach?**
- Simple and predictable for clients
- Works well with SQL databases (LIMIT/OFFSET)
- Total count allows clients to calculate page numbers
- Deterministic ordering prevents duplicate/missing items across pages

**Trade-offs:**
- Not suitable for very large offsets (performance degrades)
- For high-volume use cases, consider cursor-based pagination in the future

### Statistics and Metrics

**Statistics Endpoint (`/stats`):**
- **Purpose**: Business-level aggregations for dashboards and reporting
- **Computed on-demand** from the database (not cached)
- **Includes:**
  - Total message count
  - Unique sender count
  - Top 10 senders by message count (sorted descending)
  - First and last message timestamps

**Metrics Endpoint (`/metrics`):**
- **Purpose**: Operational monitoring and alerting (Prometheus format)
- **Includes:**
  - `http_requests_total`: Counter by path and status code
  - `webhook_requests_total`: Counter by result (created, duplicate, invalid_signature)
  - `request_latency_ms`: Histogram of request latencies
  - Standard Python/process metrics (memory, CPU, GC stats)

**Why separate endpoints?**
- `/stats` is for business users and dashboards (JSON format)
- `/metrics` is for ops/SRE teams and monitoring systems (Prometheus format)
- Different update frequencies and caching strategies
- Different access control requirements in production

### Idempotency

**Implementation:**
- Primary key on `message_id` in the database
- Check for existing message before insert: `db.get(Message, message_id)`
- Return 200 for duplicates (idempotent behavior)
- Log duplicate attempts with `dup: true` field

**Why this matters:**
- Network retries won't create duplicate messages
- Clients can safely retry failed requests
- Simplifies client-side error handling

### Logging

**Structured JSON logging:**
- Every log line is valid JSON
- Includes: `ts`, `level`, `message`, `request_id`, `method`, `path`, `status`, `latency_ms`
- Webhook logs include: `message_id`, `dup`, `result`

**Benefits:**
- Easy to parse and query (e.g., with `jq`, Elasticsearch, CloudWatch Insights)
- Consistent format across all log entries
- Enables correlation via `request_id`

## Development

### Project Structure

```
whatsapp_fastapi/
├── app/
│   ├── __init__.py
│   ├── main.py           # FastAPI application and endpoints
│   ├── models.py         # SQLAlchemy models
│   ├── storage.py        # Database configuration
│   ├── config.py         # Settings and environment variables
│   ├── logging_utils.py  # JSON logging formatter
│   └── metrics.py        # Prometheus metrics definitions
├── tests/                # Test files
├── docker-compose.yml    # Docker Compose configuration
├── Dockerfile            # Container image definition
├── Makefile              # Convenience commands
├── requirements.txt      # Python dependencies
├── .env                  # Environment variables (not in git)
└── README.md            # This file
```

### Running Tests

```bash
# Run all tests
pytest

# Run with coverage
pytest --cov=app --cov-report=html

# Run specific test file
pytest tests/test_webhook.py
```

### Local Development (without Docker)

```bash
# Create virtual environment
python3 -m venv venv
source venv/bin/activate

# Install dependencies
pip install -r requirements.txt

# Set environment variables
export WEBHOOK_SECRET=testsecret
export DATABASE_URL=sqlite:///./data.db

# Run the application
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

## Troubleshooting

### Service won't start

Check if WEBHOOK_SECRET is set:
```bash
docker-compose logs api | grep WEBHOOK_SECRET
```

### Database issues

Reset the database:
```bash
make down  # Removes volumes
make up    # Fresh start
```

### View logs

```bash
# All logs
docker-compose logs api

# Follow logs
docker-compose logs -f api

# Last 50 lines
docker-compose logs --tail=50 api

# Parse JSON logs
docker-compose logs api | grep '{"ts":' | jq .
```

## Setup Used

This project was developed using:
- **VSCode** - Visual Studio Code as the primary IDE
- **Cline** - AI-powered coding assistant for rapid development and code generation
