from starlette.datastructures import Headers, MutableHeaders

from app.core.errors import safe_error


class AuthRequestLimits:
    def __init__(self, app, prefix: str):
        self.app = app
        self.webhook = f"{prefix}/webhooks/resend"
        self.prefixes = (
            f"{prefix}/auth/",
            f"{prefix}/users/",
            f"{prefix}/analysis/",
            f"{prefix}/incidents/",
            f"{prefix}/beneficiaries/",
            f"{prefix}/financial/",
            f"{prefix}/risk/",
            f"{prefix}/simulated-transactions/",
            f"{prefix}/contacts/",
            f"{prefix}/verifications/",
            f"{prefix}/public/verification/",
            f"{prefix}/public/demo-inbox",
            self.webhook,
        )
        self.collections = {
            f"{prefix}/dashboard",
            f"{prefix}/incidents",
            f"{prefix}/beneficiaries",
            f"{prefix}/simulated-transactions",
            f"{prefix}/contacts",
            f"{prefix}/verifications",
        }
        self.messages = f"{prefix}/analysis/messages"
        self.audio = f"{prefix}/analysis/audio"

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not (
            scope["path"].startswith(self.prefixes) or scope["path"] in self.collections
        ):
            await self.app(scope, receive, send)
            return

        async def private_response(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["Cache-Control"] = "no-store"
                headers["Referrer-Policy"] = "no-referrer"
                headers["X-Content-Type-Options"] = "nosniff"
            await send(message)

        if scope["method"] == "POST" and scope["path"] == self.audio:
            # The authenticated audio route streams and caps multipart bytes itself.
            await self.app(scope, receive, private_response)
            return
        if scope["method"] in {"POST", "PATCH", "DELETE"}:
            path = scope["path"].rstrip("/")
            limit = (
                65_536
                if path == self.webhook
                else 32_768
                if path == self.messages
                else 8192
            )
            body = bytearray()
            while True:
                chunk = await receive()
                if chunk["type"] == "http.disconnect":
                    return
                part = chunk.get("body", b"")
                if len(body) + len(part) > limit:
                    await safe_error(
                        413, "request_too_large", "The request exceeds the size limit."
                    )(scope, receive, private_response)
                    return
                body.extend(part)
                if not chunk.get("more_body", False):
                    break
            media_type = (
                Headers(scope=scope).get("content-type", "").partition(";")[0].strip().lower()
            )
            if body and media_type != "application/json":
                await safe_error(415, "unsupported_media_type", "Use a JSON request body.")(
                    scope, receive, private_response
                )
                return

            async def buffered():
                nonlocal body
                if body is None:
                    return await receive()
                message = {"type": "http.request", "body": bytes(body), "more_body": False}
                body = None
                return message

            await self.app(scope, buffered, private_response)
            return
        await self.app(scope, receive, private_response)
