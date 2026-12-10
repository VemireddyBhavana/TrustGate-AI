import json
import logging
from datetime import UTC, datetime

logger = logging.getLogger("trustgate")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "event": record.getMessage() if record.name == "trustgate" else "asgi_server_event",
            "correlationId": getattr(record, "correlation_id", None),
        }
        for attr, key in (
            ("provider_error_category", "providerErrorCategory"),
            ("provider_http_code", "providerHttpCode"),
            ("provider_status", "providerStatus"),
        ):
            value = getattr(record, attr, None)
            if value is not None:
                payload[key] = value
        return json.dumps(payload)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    logger.handlers[:] = [handler]
    logger.propagate = False
    logger.setLevel(level)
    server_logger = logging.getLogger("uvicorn.error")
    server_logger.handlers[:] = [handler]
    server_logger.propagate = False
    server_logger.setLevel(logging.WARNING)
