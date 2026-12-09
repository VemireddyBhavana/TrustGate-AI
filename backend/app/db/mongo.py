from pymongo import AsyncMongoClient, timeout
from pymongo.errors import PyMongoError

from app.core.config import Settings


class Database:
    def __init__(self, settings: Settings) -> None:
        if settings.mongodb_uri is None:
            raise ValueError("MongoDB configuration is missing.")
        tls_options = {}
        if settings.mongodb_tls_ca_file:
            tls_options["tlsCAFile"] = str(settings.mongodb_tls_ca_file)
        self.client = AsyncMongoClient(
            settings.mongodb_uri.get_secret_value(),
            connect=False,
            serverSelectionTimeoutMS=1500,
            timeoutMS=5000,
            tls=True,
            tz_aware=True,
            **tls_options,
        )
        self.database = self.client[settings.mongodb_database]

    async def is_ready(self) -> bool:
        try:
            with timeout(2):
                await self.client.admin.command("ping")
                topology = await self.client.admin.command("hello")
                sharded = topology.get("msg") == "isdbgrid"
                replica_primary = topology.get("setName") and topology.get("isWritablePrimary")
                if (
                    not (sharded or replica_primary)
                    or topology.get("logicalSessionTimeoutMinutes") is None
                    or topology.get("maxWireVersion", 0) < (8 if sharded else 7)
                ):
                    return False
                await self.database.command(
                    "listCollections", filter={"name": "_trustgate_readiness"}, nameOnly=True
                )
        except PyMongoError:
            return False
        return True

    async def close(self) -> None:
        await self.client.close()
