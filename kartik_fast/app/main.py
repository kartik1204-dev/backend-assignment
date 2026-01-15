import hmac
import hashlib
import time
import logging
from datetime import datetime
from typing import Optional
from fastapi import FastAPI, Depends, HTTPException, Request, Query, Header
from sqlalchemy.orm import Session
from sqlalchemy import text, inspect
from prometheus_client import generate_latest
from starlette.responses import Response

from .storage import engine as db_engine, get_db as get_database
from .models import Base as DbBase, Message as MessageModel
from .config import settings as app_settings

# Pydantic schemas (inline)
from pydantic import BaseModel, Field, validator
from typing import List
import re

E164_PATTERN = r"^\+\d+$"


class IncomingMessage(BaseModel):
    msg_id: str = Field(..., min_length=1)
    sender: str = Field(..., alias="from")
    receiver: str = Field(..., alias="to")
    timestamp: datetime
    body: Optional[str] = Field(None, max_length=4096)

    class Config:
        populate_by_name = True

    @validator("sender", "receiver")
    def validate_phone(cls, value):
        if not re.fullmatch(E164_PATTERN, value):
            raise ValueError("must be in E.164 format")
        return value


class OutgoingMessage(IncomingMessage):
    class Config:
        from_attributes = True


class MessagesListResponse(BaseModel):
    data: List[OutgoingMessage]
    total: int
    limit: int
    offset: int


# Prometheus metrics
from prometheus_client import Counter, Histogram
from starlette.middleware.base import BaseHTTPMiddleware

http_request_counter = Counter(
    "http_requests_total",
    "Total HTTP requests",
    ["path", "status"]
)

webhook_request_counter = Counter(
    "webhook_requests_total",
    "Total webhook requests by result",
    ["result"]
)

request_latency_histogram = Histogram(
    "request_latency_ms",
    "Request latency in milliseconds",
    buckets=[10, 50, 100, 250, 500, 1000, 2500, 5000, 10000]
)

# Setup structured JSON logging
import json as json_lib
import uuid
from datetime import datetime as utc_dt


class StructuredJSONFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "ts": utc_dt.utcnow().isoformat() + "Z",
            "level": record.levelname,
            "message": record.getMessage()
        }

        if hasattr(record, "request_id"):
            payload["request_id"] = record.request_id
        if hasattr(record, "method"):
            payload["method"] = record.method
        if hasattr(record, "path"):
            payload["path"] = record.path
        if hasattr(record, "status"):
            payload["status"] = record.status
        if hasattr(record, "latency_ms"):
            payload["latency_ms"] = record.latency_ms
        if hasattr(record, "message_id"):
            payload["message_id"] = record.message_id
        if hasattr(record, "dup"):
            payload["dup"] = record.dup
        if hasattr(record, "result"):
            payload["result"] = record.result

        return json_lib.dumps(payload)


log_handler = logging.StreamHandler()
log_handler.setFormatter(StructuredJSONFormatter())

root_logger = logging.getLogger()
root_logger.setLevel(app_settings.log_level)
root_logger.handlers = [log_handler]


# Ensure webhook secret is set
if not app_settings.webhook_secret:
    logging.critical("WEBHOOK_SECRET is not set. Startup failed.")
    raise RuntimeError("WEBHOOK_SECRET must be set")


# Create DB tables
DbBase.metadata.create_all(bind=db_engine)

# Debug: check if tables exist
db_inspector = inspect(db_engine)
logging.info("Tables in DB: %s", db_inspector.get_table_names())

app = FastAPI(title=app_settings.app_name)


# -------------------
# Middleware for metrics and logging
# -------------------
class MetricsLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, http_request: Request, call_next):
        req_id = str(uuid.uuid4())
        http_request.state.request_id = req_id
        start_ts = time.time()

        http_response = await call_next(http_request)

        elapsed_ms = (time.time() - start_ts) * 1000

        http_request_counter.labels(
            path=http_request.url.path,
            status=str(http_response.status_code)
        ).inc()

        request_latency_histogram.observe(elapsed_ms)

        log_entry = logging.LogRecord(
            name="request",
            level=logging.INFO,
            pathname="",
            lineno=0,
            msg="Request completed",
            args=(),
            exc_info=None
        )

        log_entry.request_id = req_id
        log_entry.method = http_request.method
        log_entry.path = http_request.url.path
        log_entry.status = http_response.status_code
        log_entry.latency_ms = round(elapsed_ms, 2)

        if hasattr(http_request.state, "message_id"):
            log_entry.message_id = http_request.state.message_id
        if hasattr(http_request.state, "dup"):
            log_entry.dup = http_request.state.dup
        if hasattr(http_request.state, "result"):
            log_entry.result = http_request.state.result

        root_logger.handle(log_entry)

        return http_response


app.add_middleware(MetricsLoggingMiddleware)



def validate_signature(raw_payload: bytes, signature_header: str):
    expected_signature = hmac.new(
        app_settings.webhook_secret.encode(),
        raw_payload,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(expected_signature, signature_header):
        logging.error("Invalid signature for payload: %s", raw_payload.decode())
        raise HTTPException(status_code=401, detail="invalid signature")



@app.post("/webhook")
async def receive_webhook(
    http_request: Request,
    signature_header: str = Header(..., alias="X-Signature"),
    db_session: Session = Depends(get_database)
):
    try:
        raw_payload = await http_request.body()

        try:
            validate_signature(raw_payload, signature_header)
        except HTTPException:
            webhook_request_counter.labels(result="invalid_signature").inc()
            http_request.state.result = "invalid_signature"
            http_request.state.dup = False
            raise

        import json as json_parser
        try:
            payload_dict = json_parser.loads(raw_payload)
            incoming_msg = IncomingMessage(**payload_dict)
        except Exception as exc:
            webhook_request_counter.labels(result="validation_error").inc()
            http_request.state.result = "validation_error"
            http_request.state.dup = False
            logging.error(f"Message validation error: {str(exc)}")
            raise HTTPException(status_code=422, detail=str(exc))

        http_request.state.message_id = incoming_msg.msg_id

        is_duplicate = db_session.get(MessageModel, incoming_msg.msg_id) is not None

        if is_duplicate:
            webhook_request_counter.labels(result="duplicate").inc()
            http_request.state.result = "duplicate"
            http_request.state.dup = True
            return {"status": "ok"}

        new_message = MessageModel(
            message_id=incoming_msg.msg_id,
            from_=incoming_msg.sender,
            to=incoming_msg.receiver,
            ts=incoming_msg.timestamp,
            text=incoming_msg.body
        )

        db_session.add(new_message)
        db_session.commit()

        webhook_request_counter.labels(result="created").inc()
        http_request.state.result = "created"
        http_request.state.dup = False
        return {"status": "ok"}

    except HTTPException:
        raise
    except Exception as exc:
        webhook_request_counter.labels(result="validation_error").inc()
        http_request.state.result = "validation_error"
        http_request.state.dup = False
        logging.error(f"Webhook processing error: {str(exc)}")
        raise HTTPException(status_code=400, detail=str(exc))


@app.get("/health/live")
def liveness():
    return {"status": "alive"}



