"""Generate workspace-scoped development authentication keys once."""

import os
from pathlib import Path
from secrets import token_urlsafe

from local_mongo import private_directory

folder = Path(
    os.environ.get(
        "TRUSTGATE_AUTH_DIR",
        str(Path(__file__).resolve().parent.parent / ".local" / "auth"),
    )
)
private_directory(folder)
target = folder / "runtime.env"
if not target.exists():
    temporary = folder / f"auth-{token_urlsafe(12)}.tmp"
    try:
        temporary.write_text(
            "AUTH_ENABLED=true\n"
            f"AUTH_JWT_SECRET={token_urlsafe(48)}\n"
            f"AUTH_DIGEST_SECRET={token_urlsafe(48)}\n",
            encoding="ascii",
        )
        try:
            temporary.rename(target)
        except FileExistsError:
            pass
    finally:
        temporary.unlink(missing_ok=True)
