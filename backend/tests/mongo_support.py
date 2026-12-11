import os
from urllib.parse import urlsplit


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
