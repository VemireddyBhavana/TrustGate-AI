from anyio import CapacityLimiter, to_thread
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

HASHER = PasswordHasher(time_cost=2, memory_cost=19456, parallelism=1, type=Type.ID)


class Passwords:
    def __init__(self) -> None:
        self.limiter = CapacityLimiter(2)

    async def hash(self, password: str) -> str:
        return await to_thread.run_sync(HASHER.hash, password, limiter=self.limiter)

    async def verify(self, stored: str, password: str) -> tuple[bool, bool]:
        def check() -> tuple[bool, bool]:
            try:
                return HASHER.verify(stored, password), HASHER.check_needs_rehash(stored)
            except (VerificationError, InvalidHashError):
                return False, False

        return await to_thread.run_sync(check, limiter=self.limiter)
