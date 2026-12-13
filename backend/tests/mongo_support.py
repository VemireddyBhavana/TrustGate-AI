import os
import re
from urllib.parse import urlsplit

from app.db.auth import VALIDATORS
from app.db.financial import FINANCIAL_VALIDATORS
from app.db.messages import MESSAGE_VALIDATORS

TEST_COLLECTION_SUFFIXES = frozenset(
    (
        *VALIDATORS,
        *MESSAGE_VALIDATORS,
        *FINANCIAL_VALIDATORS,
        "risk_assessments",
        "contacts",
        "verification_requests",
        "resend_webhook_events",
        "video_uploads",
        "video_jobs",
        "video_worker_jobs",
        "video_queue_state",
    )
)
TEST_COLLECTION_PREFIX = re.compile(
    r"_phase(?:3|4|5|6)_[0-9a-f]{32}_|_phase10_video_[0-9a-f]{32}_"
)


def assert_mongo_test_target(settings):
    assert settings.mongodb_uri is not None, (
        "Start the isolated workspace MongoDB before this suite."
    )
    uri = urlsplit(settings.mongodb_uri.get_secret_value())
    assert uri.hostname in {"127.0.0.1", "localhost"}
    assert uri.port is not None and settings.mongodb_database.startswith("trustgate_ai_")
    expected_port = os.environ.get("TRUSTGATE_TEST_MONGODB_PORT")
    expected_database = os.environ.get("TRUSTGATE_TEST_MONGODB_DATABASE")
    if expected_port:
        assert uri.port == int(expected_port)
    if expected_database:
        assert settings.mongodb_database == expected_database
    return uri


async def cleanup_mongo_test_collections(database, prefix):
    if not TEST_COLLECTION_PREFIX.fullmatch(prefix):
        raise ValueError("Refusing to clean collections without a generated test prefix.")

    names = await database.list_collection_names()
    prefixed_names = {name for name in names if name.startswith(prefix)}
    unexpected = {
        name[len(prefix) :]
        for name in prefixed_names
        if name[len(prefix) :] not in TEST_COLLECTION_SUFFIXES
    }
    if unexpected:
        raise RuntimeError(f"Unexpected MongoDB test collections: {sorted(unexpected)}")

    for name in prefixed_names:
        await database.drop_collection(name)
