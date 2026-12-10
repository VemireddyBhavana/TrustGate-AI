import asyncio
import os
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pymongo import AsyncMongoClient
from pymongo.errors import OperationFailure

from app.core.config import Settings
from app.db.mongo import Database
from app.main import create_app

pytestmark = pytest.mark.mongodb


@pytest.fixture(scope="module")
def mongo_settings() -> Settings:
    if os.environ.get("TRUSTGATE_RUN_MONGODB_INTEGRATION") != "1":
        pytest.skip("Local MongoDB integration requires explicit opt-in.")
    settings = Settings(app_env="test", enable_live_email=False, enable_gemini=False)
    assert settings.mongodb_uri is not None, "Start the dedicated local MongoDB before this suite."
    assert settings.mongodb_database == "trustgate_ai_dev"
    uri = urlsplit(settings.mongodb_uri.get_secret_value())
    assert uri.hostname in {"127.0.0.1", "localhost"} and uri.port == 27028
    return settings


def test_actual_api_health_and_mongo_readiness(mongo_settings):
    with TestClient(create_app(mongo_settings)) as client:
        assert client.get("/api/v1/health").json()["status"] == "ok"
        response = client.get("/api/v1/ready")
        assert response.status_code == 200
        assert response.json() == {"status": "ready", "database": "available"}


def test_actual_mongo_requires_credentials(mongo_settings):
    async def verify():
        async with AsyncMongoClient(
            "localhost",
            27028,
            directConnection=True,
            tls=True,
            tlsCAFile=str(mongo_settings.mongodb_tls_ca_file),
            serverSelectionTimeoutMS=1500,
        ) as client:
            with pytest.raises(OperationFailure) as error:
                await client[mongo_settings.mongodb_database].command("listCollections")
            assert error.value.code == 13

    asyncio.run(verify())


@pytest.mark.parametrize("commit", [True, False], ids=["commit", "rollback"])
def test_actual_mongo_transaction_and_cleanup(mongo_settings, commit):
    async def verify():
        database = Database(mongo_settings)
        name = f"_phase2_probe_{uuid4().hex}"
        try:
            assert (await database.client.admin.command("ping"))["ok"] == 1
            assert await database.is_ready()
            collection = await database.database.create_collection(name)
            try:
                async with database.client.start_session() as session:
                    await session.start_transaction()
                    await collection.insert_one({"_id": "phase2-synthetic"}, session=session)
                    if commit:
                        await session.commit_transaction()
                    else:
                        await session.abort_transaction()
                stored = await collection.find_one({"_id": "phase2-synthetic"})
                assert (stored is not None) is commit
            finally:
                await collection.drop()
            assert not await database.database.list_collection_names(filter={"name": name})
        finally:
            await database.close()

    asyncio.run(verify())
