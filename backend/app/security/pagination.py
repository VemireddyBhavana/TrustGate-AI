import hmac
from datetime import UTC, datetime, timedelta

from bson import ObjectId

from app.core.errors import ApiError

EPOCH = datetime(1970, 1, 1, tzinfo=UTC)


def cursor_for(tokens, scope, owner, row):
    age = row["created_at"] - EPOCH
    millis = age.days * 86_400_000 + age.seconds * 1000 + age.microseconds // 1000
    value = f"{millis}.{row['_id']}"
    return f"{value}.{tokens.digest(scope, f'{owner}:{value}')}"


def decode_cursor(tokens, scope, owner, cursor, request_id):
    try:
        millis, iid, digest = cursor.split(".")
        expected = tokens.digest(scope, f"{owner}:{millis}.{iid}")
        if not digest.isascii() or not hmac.compare_digest(digest, expected):
            raise ValueError("Invalid cursor signature.")
        return EPOCH + timedelta(milliseconds=int(millis)), ObjectId(iid)
    except (ValueError, OverflowError, OSError):
        raise ApiError(
            400, "invalid_cursor", "Start from the first history page.", correlation=request_id
        ) from None


def before_query(before):
    if before is None:
        return {}
    stamp, iid = before
    return {"$or": [{"created_at": {"$lt": stamp}}, {"created_at": stamp, "_id": {"$lt": iid}}]}
