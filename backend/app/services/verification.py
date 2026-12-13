import asyncio
import hmac
import json
from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe
from uuid import uuid4

from bson import ObjectId
from email_validator import EmailNotValidError, validate_email
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.analysis.financial import canonical_digest
from app.core.errors import ApiError
from app.core.logging import logger
from app.db.financial import financial_now
from app.db.messages import RETENTION_DAYS
from app.db.risk import payment_binding
from app.db.verification import VerificationStore
from app.schemas.verification import CONSENT_VERSION, VerificationProof
from app.security.contact_vault import ContactVault
from app.security.pagination import before_query, cursor_for, decode_cursor
from app.security.resend_webhooks import verify_resend_signature
from app.services.financial import checked_snapshot, public_simulation, stale
from app.services.risk import bound_payment

CONTACT_COOLING = timedelta(hours=24)
ENROLLMENT_LIFETIME = timedelta(minutes=30)
INCIDENT_LIFETIME = timedelta(minutes=15)
MAX_INCIDENT_ATTEMPTS = 3
USABLE_DELIVERY_STATUSES = (
    "demo_available",
    "accepted",
    "sent",
    "delivered",
    "delayed",
)
DEMO_DESTINATIONS = frozenset(
    {
        "contact-01@demo.invalid",
        "contact-02@demo.invalid",
        "contact-03@demo.invalid",
        "contact-04@demo.invalid",
    }
)


def unavailable(rid):
    return ApiError(
        404,
        "verification_unavailable",
        "This verification is unavailable.",
        correlation=rid,
    )


def conflict(rid, code="verification_state_changed"):
    return ApiError(
        409,
        code,
        "The request is no longer eligible. Reload its current details.",
        correlation=rid,
    )


class _OwnerScope:
    """Minimal owner fence for reusing existing evidence readers inside transactions."""

    def __init__(self, owner_id):
        self.user = {"_id": owner_id}

    def owned(self, query):
        return {"owner_id": self.user["_id"], **query}


class VerificationService:
    def __init__(self, financial):
        self.financial = financial
        self.auth = financial.auth
        self.store = VerificationStore(financial)
        self.settings = self.auth.settings
        self.vault = ContactVault(self.auth.tokens.digest_key.decode())
        self._outbox: dict[str, dict] = {}
        self._outbox_lock = asyncio.Lock()
        self._ready = False
        self._ready_lock = asyncio.Lock()

    @property
    def contact_transport_mode(self):
        if self.settings.trusted_contact_mode == "disabled":
            return "disabled"
        if self.settings.trusted_contact_mode == "demo":
            return "demo" if self.settings.app_env in {"development", "test"} else "disabled"
        if (
            self.settings.trusted_contact_mode == "email"
            and self.auth.email.configured
            and self.settings.resend_contact_tracking_disabled
            and self.settings.resend_webhook_secret
        ):
            return "email"
        return "disabled"

    async def initialize(self):
        async with self._ready_lock:
            if self._ready:
                return
            await self.auth.initialize()
            await self.store.initialize()
            await self._recover_pending_deliveries()
            self._ready = True

    async def _recover_pending_deliveries(self):
        rows = await self.store.requests.find(
            {
                "status": "pending",
                "purpose": {"$in": ["enrollment", "incident"]},
                "$or": [
                    {"delivery.transport": "demo"},
                    {"delivery.transport": {"$exists": False}},
                ],
            }
        ).to_list()
        for row in rows:

            async def revoke(tx, current=row):
                now = financial_now()
                changed = await self.store.requests.find_one_and_update(
                    {
                        "_id": current["_id"],
                        "status": "pending",
                        "delivery.status": {
                            "$in": ["queued", "sent", "attempting", "demo_available"]
                        },
                    },
                    {
                        "$set": {
                            "status": "revoked",
                            "delivery.status": "unknown",
                            "updated_at": now,
                            "reason_code": "demo_delivery_lost_on_restart",
                        },
                        "$unset": {"token_digest": "", "token_key_id": ""},
                    },
                    session=tx,
                    return_document=ReturnDocument.AFTER,
                )
                if changed:
                    await self.auth.store.audit(
                        "verification_delivery_lost",
                        uuid4().hex,
                        owner=current["owner_id"],
                        target=current["_id"],
                        target_type="verification",
                        outcome="failure",
                        reason="demo_delivery_lost_on_restart",
                        actor_type="service",
                        tx=tx,
                    )

            await self.auth.store.transaction(revoke)

        await self.store.requests.update_many(
            {
                "status": "pending",
                "delivery.transport": "email",
                "delivery.status": "attempting",
            },
            {
                "$set": {
                    "delivery.status": "unknown",
                    "delivery.recovery_reason": "provider_outcome_unknown_after_restart",
                    "updated_at": financial_now(),
                }
            },
        )

    def _contact_destination(self, owner, data, rid):
        mode = self.contact_transport_mode
        if mode == "disabled":
            raise ApiError(
                503,
                "trusted_contact_unavailable",
                "Trusted-contact delivery is not configured.",
                correlation=rid,
            )
        destination = data.destination.strip()
        if mode == "demo":
            if destination not in DEMO_DESTINATIONS:
                raise ApiError(
                    422,
                    "invalid_demo_destination",
                    "Choose one of the assigned synthetic inboxes.",
                    correlation=rid,
                )
            return mode, destination
        if not data.invitationAuthorized:
            raise ApiError(
                422,
                "contact_permission_required",
                "Confirm that the contact agreed to receive this invitation before sending it.",
                correlation=rid,
            )
        if not owner.user.get("email_verified"):
            raise ApiError(
                403,
                "verified_owner_email_required",
                "Verify your account email before inviting a trusted contact.",
                correlation=rid,
            )
        try:
            destination = validate_email(destination, check_deliverability=False).normalized
        except EmailNotValidError:
            raise ApiError(
                422,
                "invalid_contact_email",
                "Enter a valid contact email address.",
                correlation=rid,
            ) from None
        return mode, destination

    async def _owner_throttle(self, owner, rid, *, write=False):
        await self.auth.throttle(
            "verification_write" if write else "verification_read",
            "owner",
            str(owner.user["_id"]),
            self.settings.finance_write_limit if write else self.settings.finance_read_limit,
            rid,
            owner=owner.user["_id"],
        )

    async def _public_throttle(self, ip, rid):
        address_key = self.auth.tokens.digest("public_verification_ip", ip or "unknown")
        await self.auth.throttle(
            "public_verification",
            "ip",
            address_key,
            10,
            rid,
        )

    async def _fresh_owner_session(self, owner, tx, rid):
        now = financial_now()
        session = await self.auth.store.live_session(
            owner.session["_id"], now, tx, owner=owner.user["_id"]
        )
        if session is None:
            raise ApiError(401, "authentication_required", "Sign in to continue.", correlation=rid)
        self.auth.require_recent(session, rid)
        return session

    def _encrypt_contact(self, owner_id, contact_id, display_name, destination):
        return {
            "display_name_cipher": self.vault.encrypt(
                str(owner_id), str(contact_id), "display_name", display_name
            ),
            "destination_cipher": self.vault.encrypt(
                str(owner_id), str(contact_id), "destination", destination
            ),
            "destination_digest": self.auth.tokens.digest("contact_destination", destination),
        }

    def _decrypt_contact(self, row):
        owner_id, contact_id = str(row["owner_id"]), str(row["_id"])
        try:
            display_name = self.vault.decrypt(
                owner_id, contact_id, "display_name", row["display_name_cipher"]
            )
            destination = self.vault.decrypt(
                owner_id, contact_id, "destination", row["destination_cipher"]
            )
        except (ValueError, TypeError):
            raise ApiError(503, "contact_unavailable", "Contact details are unavailable.") from None
        return display_name, destination

    def _public_contact(self, row):
        name, destination = self._decrypt_contact(row)
        local, domain = destination.split("@", 1)
        return {
            "id": str(row["_id"]),
            "displayName": name,
            "channel": row["channel"],
            "destinationHint": f"{local[:8]}@{domain}",
            "transportMode": row.get("transport_mode", "demo"),
            "status": row["status"],
            "version": row["version"],
            "consentVersion": row.get("consent_version"),
            "createdAt": row["created_at"],
            "verifiedAt": row.get("verified_at"),
            "eligibleAfter": row.get("eligible_after"),
            "simulation": True,
            "notificationStatus": row.get("last_notification", {}).get("status"),
            "ownerNotificationStatus": row.get("owner_notification", {}).get("status"),
        }

    def _new_request(self, *, owner_id, contact, purpose, now, expires, extra=None, attempt=1):
        request_id = ObjectId()
        capability = token_urlsafe(32)
        digest = self.auth.tokens.digest(f"verification:{purpose}:{request_id}", capability)
        row = {
            "_id": request_id,
            "owner_id": owner_id,
            "contact_id": contact["_id"],
            "contact_version": contact["version"],
            "purpose": purpose,
            "status": "pending",
            "delivery": {
                "status": "queued",
                "attempt": attempt,
                "transport": contact.get("transport_mode", "demo"),
            },
            "token_digest": digest,
            "token_key_id": "auth-digest-v1",
            "expires_at": expires,
            "created_at": now,
            "updated_at": now,
            "purge_at": now + timedelta(days=RETENTION_DAYS),
            "attempt": attempt,
            "schema_version": 1,
        }
        if extra:
            row.update(extra)
        return row, capability

    def _public_verification(self, row, *, replayed=False):
        notifications = row.get("notifications", {})
        return {
            "id": str(row["_id"]),
            "purpose": row["purpose"],
            "status": row["status"],
            "deliveryStatus": row["delivery"]["status"],
            "transport": row["delivery"].get("transport", "demo"),
            "deliveryEventStatus": row["delivery"].get("event_status"),
            "notifications": {
                key: {"status": item.get("status"), "eventStatus": item.get("event_status")}
                for key, item in notifications.items()
                if isinstance(item, dict)
            },
            "contactId": str(row["contact_id"]),
            "transactionId": str(row["transaction_id"]) if row.get("transaction_id") else None,
            "contactVersion": row["contact_version"],
            "expiresAt": row["expires_at"],
            "createdAt": row["created_at"],
            "reasonCode": row.get("reason_code"),
            "simulation": True,
            "replayed": replayed,
        }

    def _transport_is_current(self, row):
        transport = row.get("delivery", {}).get("transport", "demo")
        return transport in {"demo", "email"} and transport == self.contact_transport_mode

    async def _dispatch(self, row, capability, destination, rid):
        link = f"{self.settings.public_app_url}/contact-review/{row['_id']}#{capability}"
        transport = row["delivery"].get("transport", "demo")
        if transport == "demo":
            if self.contact_transport_mode != "demo":
                await self._revoke_request(row, rid, "demo_transport_disabled")
                raise ApiError(
                    503,
                    "trusted_contact_unavailable",
                    "The synthetic contact inbox is unavailable.",
                    correlation=rid,
                )
            async with self._outbox_lock:
                self._outbox[str(row["_id"])] = {
                    "id": str(row["_id"]),
                    "ownerId": str(row["owner_id"]),
                    "contactId": str(row["contact_id"]),
                    "destination": destination,
                    "purpose": row["purpose"],
                    "link": link,
                    "createdAt": row["created_at"],
                    "expiresAt": row["expires_at"],
                }

            async def mark_demo_available(tx):
                now = financial_now()
                return await self.store.requests.find_one_and_update(
                    {
                        "_id": row["_id"],
                        "status": "pending",
                        "delivery.status": "queued",
                        "delivery.transport": "demo",
                        "expires_at": {"$gt": now},
                    },
                    {"$set": {"delivery.status": "demo_available", "updated_at": now}},
                    session=tx,
                    return_document=ReturnDocument.AFTER,
                )

            sent = await self.auth.store.transaction(mark_demo_available)
            if sent is None:
                async with self._outbox_lock:
                    self._outbox.pop(str(row["_id"]), None)
                await self._revoke_request(row, rid, "demo_delivery_failed")
                raise ApiError(
                    503,
                    "demo_delivery_unavailable",
                    "The isolated demo inbox could not accept this request.",
                    correlation=rid,
                )
            return sent

        if transport != "email" or self.contact_transport_mode != "email":
            await self._revoke_request(row, rid, "email_transport_unavailable")
            raise ApiError(
                503,
                "trusted_contact_unavailable",
                "Trusted-contact email is not configured.",
                correlation=rid,
            )

        async def mark_attempting(tx):
            return await self.store.requests.find_one_and_update(
                {
                    "_id": row["_id"],
                    "status": "pending",
                    "delivery.status": "queued",
                    "expires_at": {"$gt": financial_now()},
                },
                {"$set": {"delivery.status": "attempting", "updated_at": financial_now()}},
                session=tx,
                return_document=ReturnDocument.AFTER,
            )

        attempting = await self.auth.store.transaction(mark_attempting)
        if attempting is None:
            raise conflict(rid, "verification_delivery_state_changed")
        contact = await self.store.contacts.find_one(
            {"_id": row["contact_id"], "owner_id": row["owner_id"]}
        )
        display_name = self._decrypt_contact(contact)[0] if contact else "there"
        expires_at = row["expires_at"].astimezone(UTC).isoformat()
        idempotency_key = f"trusted-contact/{row['purpose']}/{row['_id']}"
        if row["purpose"] == "enrollment":
            receipt = await self.auth.email.send_contact_invitation(
                destination, display_name, link, expires_at, idempotency_key, rid
            )
        else:
            receipt = await self.auth.email.send_contact_request(
                destination, display_name, link, expires_at, idempotency_key, rid
            )

        async def finish_delivery(tx):
            now = financial_now()
            return await self.store.requests.find_one_and_update(
                {
                    "_id": row["_id"],
                    "status": "pending",
                    "delivery.status": "attempting",
                    "expires_at": {"$gt": now},
                },
                {
                    "$set": {
                        "delivery.status": receipt.status,
                        "delivery.provider": "resend",
                        "delivery.provider_message_id": receipt.provider_message_id,
                        "delivery.accepted_at": now if receipt.status == "accepted" else None,
                        "updated_at": now,
                    }
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )

        updated = await self.auth.store.transaction(finish_delivery)
        if updated is None or receipt.status != "accepted" or not receipt.provider_message_id:
            await self._revoke_request(row, rid, "email_delivery_not_accepted")
            raise ApiError(
                503,
                "trusted_contact_delivery_failed",
                "The email service did not accept the invitation.",
                correlation=rid,
            )
        await self._apply_known_delivery_events(receipt.provider_message_id)
        return await self.store.requests.find_one({"_id": row["_id"]})

    async def _send_notice(self, collection, row, path, recipient, display_name, event, rid):
        transport = row.get("transport_mode") or row.get("delivery", {}).get("transport", "demo")
        if transport != "email" or self.contact_transport_mode != "email":
            state = "demo_only" if transport == "demo" else "unavailable"
            await collection.update_one(
                {"_id": row["_id"], "owner_id": row["owner_id"]},
                {"$set": {f"{path}.status": state, f"{path}.event": event,
                          f"{path}.updated_at": financial_now()}},
            )
            return state

        await collection.update_one(
            {"_id": row["_id"], "owner_id": row["owner_id"]},
            {"$set": {f"{path}.status": "queued", f"{path}.event": event,
                      f"{path}.provider": "resend", f"{path}.updated_at": financial_now()},
             "$unset": {f"{path}.provider_message_id": "", f"{path}.event_status": ""}},
        )
        key = f"trusted-contact/{event}/{row['_id']}/{path.replace('.', '-') }"
        if path == "notifications.owner" or path == "owner_notification":
            receipt = await self.auth.email.send_account_notice(
                recipient, display_name, event, key, rid
            )
        else:
            receipt = await self.auth.email.send_contact_notice(
                recipient, display_name, event, key, rid
            )
        values = {
            f"{path}.status": receipt.status,
            f"{path}.provider": "resend",
            f"{path}.updated_at": financial_now(),
        }
        if receipt.provider_message_id:
            values[f"{path}.provider_message_id"] = receipt.provider_message_id
        await collection.update_one(
            {"_id": row["_id"], "owner_id": row["owner_id"]},
            {"$set": values},
        )
        if receipt.provider_message_id:
            await self._apply_known_delivery_events(receipt.provider_message_id)
        return receipt.status

    async def _verified_owner_email(self, owner_id):
        user = await self.auth.store.users.find_one(
            {"_id": owner_id, "status": "active", "email_verified": True}
        )
        return user.get("email_normalized") if user else None

    async def _notify_contact_change(self, contact, revoked_requests, rid):
        display_name, destination = self._decrypt_contact(contact)
        event = "contact_changed" if contact["status"] == "active" else "contact_revoked"
        if contact.get("transport_mode", "demo") == "email":
            if revoked_requests:
                for request in revoked_requests:
                    await self._send_notice(
                        self.store.requests,
                        request,
                        "notifications.contact",
                        destination,
                        display_name,
                        "request_cancelled",
                        rid,
                    )
            else:
                await self._send_notice(
                    self.store.contacts,
                    contact,
                    "last_notification",
                    destination,
                    display_name,
                    event,
                    rid,
                )
        owner_email = await self._verified_owner_email(contact["owner_id"])
        if owner_email:
            await self._send_notice(
                self.store.contacts,
                contact,
                "owner_notification",
                owner_email,
                display_name,
                "contact_changed",
                rid,
            )

    async def _best_effort_contact_change(self, contact, requests, rid):
        try:
            await self._notify_contact_change(contact, requests, rid)
        except Exception:
            logger.warning("trusted_contact_notice_update_failed", extra={"correlation_id": rid})

    async def _best_effort_request_response(self, request_row, decision, rid):
        try:
            await self._notify_request_response(request_row, decision, rid)
        except Exception:
            logger.warning("trusted_contact_notice_update_failed", extra={"correlation_id": rid})

    async def _best_effort_cancellation(self, requests, rid):
        try:
            await self._notify_cancelled_requests(requests, rid)
        except Exception:
            logger.warning("trusted_contact_notice_update_failed", extra={"correlation_id": rid})

    async def _notify_request_response(self, request_row, decision, rid):
        contact = await self.store.contacts.find_one(
            {"_id": request_row["contact_id"], "owner_id": request_row["owner_id"]}
        )
        if contact is None:
            return
        display_name, destination = self._decrypt_contact(contact)
        if request_row["purpose"] == "enrollment":
            event = "consent_accepted" if decision == "accept" else "consent_declined"
            if decision == "accept":
                await self._send_notice(
                    self.store.requests,
                    request_row,
                    "notifications.contact",
                    destination,
                    display_name,
                    event,
                    rid,
                )
        else:
            event = "request_confirmed" if decision == "confirm" else "request_denied"
            await self._send_notice(
                self.store.requests,
                request_row,
                "notifications.contact",
                destination,
                display_name,
                event,
                rid,
            )
        owner_email = await self._verified_owner_email(request_row["owner_id"])
        if owner_email:
            await self._send_notice(
                self.store.requests,
                request_row,
                "notifications.owner",
                owner_email,
                display_name,
                event,
                rid,
            )

    async def _notify_cancelled_requests(self, requests, rid):
        for request in requests:
            contact = await self.store.contacts.find_one(
                {"_id": request["contact_id"], "owner_id": request["owner_id"]}
            )
            if contact is None:
                continue
            display_name, destination = self._decrypt_contact(contact)
            if contact.get("transport_mode", "demo") == "email":
                await self._send_notice(
                    self.store.requests,
                    request,
                    "notifications.contact",
                    destination,
                    display_name,
                    "request_cancelled",
                    rid,
                )
            owner_email = await self._verified_owner_email(request["owner_id"])
            if owner_email:
                await self._send_notice(
                    self.store.requests,
                    request,
                    "notifications.owner",
                    owner_email,
                    display_name,
                    "request_cancelled",
                    rid,
                )

    @staticmethod
    def _delivery_event_status(event_type):
        if not isinstance(event_type, str):
            return None
        return {
            "email.sent": "sent",
            "email.delivered": "delivered",
            "email.delivery_delayed": "delayed",
            "email.bounced": "bounced",
            "email.complained": "complained",
            "email.failed": "failed",
            "email.suppressed": "suppressed",
        }.get(event_type)

    @staticmethod
    def _event_datetime(value):
        if not isinstance(value, str) or len(value) > 40:
            return financial_now()
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return financial_now()
        return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)

    async def _apply_delivery_event(self, email_id, event_type, event_at, tx=None):
        status = self._delivery_event_status(event_type)
        if status is None:
            return
        row = await self.store.requests.find_one(
            {"delivery.provider_message_id": email_id}, session=tx
        )
        if row:
            path = "delivery"
            await self.store.requests.update_one(
                {
                    "_id": row["_id"],
                    f"{path}.provider_message_id": email_id,
                    "$or": [
                        {f"{path}.event_at": {"$exists": False}},
                        {f"{path}.event_at": {"$lte": event_at}},
                    ],
                },
                {
                    "$set": {
                        f"{path}.status": status,
                        f"{path}.event_status": status,
                        f"{path}.event_at": event_at,
                        "updated_at": financial_now(),
                    }
                },
                session=tx,
            )
            return

        row = await self.store.requests.find_one(
            {"notifications.provider_message_id": email_id}, session=tx
        )
        if row:
            for key, item in row.get("notifications", {}).items():
                if not isinstance(item, dict) or item.get("provider_message_id") != email_id:
                    continue
                path = f"notifications.{key}"
                await self.store.requests.update_one(
                    {
                        "_id": row["_id"],
                        f"{path}.provider_message_id": email_id,
                        "$or": [
                            {f"{path}.event_at": {"$exists": False}},
                            {f"{path}.event_at": {"$lte": event_at}},
                        ],
                    },
                    {
                        "$set": {
                            f"{path}.status": status,
                            f"{path}.event_status": status,
                            f"{path}.event_at": event_at,
                        }
                    },
                    session=tx,
                )
                return

        for path in ("last_notification", "owner_notification"):
            row = await self.store.contacts.find_one(
                {f"{path}.provider_message_id": email_id}, session=tx
            )
            if row:
                await self.store.contacts.update_one(
                    {
                        "_id": row["_id"],
                        f"{path}.provider_message_id": email_id,
                        "$or": [
                            {f"{path}.event_at": {"$exists": False}},
                            {f"{path}.event_at": {"$lte": event_at}},
                        ],
                    },
                    {
                        "$set": {
                            f"{path}.status": status,
                            f"{path}.event_status": status,
                            f"{path}.event_at": event_at,
                        }
                    },
                    session=tx,
                )
                return

    async def _apply_known_delivery_events(self, email_id):
        events = await self.store.resend_events.find({"email_id": email_id}).sort(
            "event_at", 1
        ).to_list()
        for event in events:
            await self._apply_delivery_event(
                email_id, event["event_type"], event["event_at"]
            )

    async def handle_resend_webhook(self, raw_body, message_id, timestamp, signature, rid):
        secret = self.settings.resend_webhook_secret
        if secret is None:
            raise ApiError(
                503,
                "email_events_unavailable",
                "Email delivery events are not configured.",
                correlation=rid,
            )
        if not verify_resend_signature(
            raw_body=raw_body,
            message_id=message_id,
            timestamp=timestamp,
            signature=signature,
            secret=secret.get_secret_value(),
        ):
            raise ApiError(401, "invalid_webhook", "Webhook signature is invalid.", correlation=rid)
        try:
            payload = json.loads(raw_body)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise ApiError(
                400, "invalid_webhook", "Webhook payload is invalid.", correlation=rid
            ) from None
        if not isinstance(payload, dict) or not isinstance(payload.get("data"), dict):
            raise ApiError(400, "invalid_webhook", "Webhook payload is invalid.", correlation=rid)
        event_type = payload.get("type")
        data = payload["data"]
        email_id = data.get("email_id")
        if not isinstance(event_type, str) or not 1 <= len(event_type) <= 80:
            raise ApiError(400, "invalid_webhook", "Webhook payload is invalid.", correlation=rid)
        status = self._delivery_event_status(event_type)
        if status is None:
            return "ignored"
        if not isinstance(email_id, str) or not 1 <= len(email_id) <= 200:
            raise ApiError(400, "invalid_webhook", "Webhook payload is invalid.", correlation=rid)
        event_at = self._event_datetime(data.get("created_at"))

        async def record(tx):
            await self.store.resend_events.insert_one(
                {
                    "_id": message_id,
                    "event_type": event_type,
                    "email_id": email_id,
                    "event_at": event_at,
                    "received_at": financial_now(),
                    "purge_at": financial_now() + timedelta(days=30),
                    "schema_version": 1,
                },
                session=tx,
            )
            await self._apply_delivery_event(email_id, event_type, event_at, tx)

        try:
            await self.auth.store.transaction(record)
        except DuplicateKeyError:
            return "duplicate"
        return "recorded"

    async def _revoke_request(self, row, rid, reason):
        async def revoke(tx):
            now = financial_now()
            changed = await self.store.requests.find_one_and_update(
                {"_id": row["_id"], "status": "pending"},
                {
                    "$set": {"status": "revoked", "updated_at": now, "reason_code": reason},
                    "$unset": {"token_digest": "", "token_key_id": ""},
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if changed:
                await self.auth.store.audit(
                    "verification_delivery_failed",
                    rid,
                    owner=row["owner_id"],
                    target=row["_id"],
                    target_type="verification",
                    outcome="failure",
                    reason=reason,
                    actor_type="service",
                    tx=tx,
                )

        await self.auth.store.transaction(revoke)

    async def _revoke_pending_for_contact(self, contact, now, rid, tx):
        rows = await self.store.requests.find(
            {"owner_id": contact["owner_id"], "contact_id": contact["_id"], "status": "pending"},
            session=tx,
        ).to_list()
        for row in rows:
            await self.store.requests.update_one(
                {"_id": row["_id"], "status": "pending"},
                {
                    "$set": {
                        "status": "revoked",
                        "updated_at": now,
                        "reason_code": "contact_changed",
                    },
                    "$unset": {"token_digest": "", "token_key_id": ""},
                },
                session=tx,
            )
            await self.auth.store.audit(
                "verification_revoked",
                rid,
                owner=contact["owner_id"],
                target=row["_id"],
                target_type="verification",
                reason="contact_changed",
                tx=tx,
            )
        return rows

    async def add_contact(self, owner, data, rid):
        await self._owner_throttle(owner, rid, write=True)
        transport_mode, destination = self._contact_destination(owner, data, rid)
        owner_id = owner.user["_id"]
        now = financial_now()
        contact_id = ObjectId()
        contact = owner.owned(
            {
                "_id": contact_id,
                **self._encrypt_contact(owner_id, contact_id, data.displayName, destination),
                "channel": data.channel,
                "transport_mode": transport_mode,
                "status": "pending",
                "version": 1,
                "created_at": now,
                "updated_at": now,
                "purge_at": now + timedelta(days=RETENTION_DAYS),
                "schema_version": 1,
            }
        )
        request, capability = self._new_request(
            owner_id=owner_id,
            contact=contact,
            purpose="enrollment",
            now=now,
            expires=now + ENROLLMENT_LIFETIME,
        )

        async def create(tx):
            await self._fresh_owner_session(owner, tx, rid)
            await self.store.contacts.insert_one(contact, session=tx)
            await self.store.requests.insert_one(request, session=tx)
            await self.auth.store.audit(
                "contact_enrollment_requested",
                rid,
                owner=owner_id,
                target=contact_id,
                target_type="contact",
                tx=tx,
            )
            await self.auth.store.audit(
                "verification_started",
                rid,
                owner=owner_id,
                target=request["_id"],
                target_type="verification",
                reason="enrollment",
                tx=tx,
            )

        try:
            await self.financial.store.write(owner, rid, create)
        except DuplicateKeyError:
            raise ApiError(
                409,
                "contact_destination_in_use",
                "That contact destination is already enrolled.",
                correlation=rid,
            ) from None
        sent = await self._dispatch(request, capability, destination, rid)
        return {
            "contact": self._public_contact(contact),
            "verification": self._public_verification(sent),
            "transportMode": transport_mode,
        }

    async def replace_contact(self, owner, contact_id, data, rid):
        await self._owner_throttle(owner, rid, write=True)
        transport_mode, destination = self._contact_destination(owner, data, rid)
        owner_id = owner.user["_id"]
        now = financial_now()
        new_id = ObjectId()
        new_contact = owner.owned(
            {
                "_id": new_id,
                **self._encrypt_contact(owner_id, new_id, data.displayName, destination),
                "channel": data.channel,
                "transport_mode": transport_mode,
                "status": "pending",
                "version": 1,
                "created_at": now,
                "updated_at": now,
                "purge_at": now + timedelta(days=RETENTION_DAYS),
                "schema_version": 1,
            }
        )
        request, capability = self._new_request(
            owner_id=owner_id,
            contact=new_contact,
            purpose="enrollment",
            now=now,
            expires=now + ENROLLMENT_LIFETIME,
        )

        async def replace(tx):
            await self._fresh_owner_session(owner, tx, rid)
            current = await self.store.contacts.find_one(
                owner.owned(
                    {
                        "_id": contact_id,
                        "version": data.expectedVersion,
                        "status": {"$in": ["pending", "active"]},
                    }
                ),
                session=tx,
            )
            if current is None:
                return None
            pending = await self._revoke_pending_for_contact(current, now, rid, tx)
            changed = await self.store.contacts.update_one(
                {
                    "_id": current["_id"],
                    "owner_id": owner_id,
                    "version": data.expectedVersion,
                    "status": current["status"],
                },
                {
                    "$set": {"status": "revoked", "revoked_at": now, "updated_at": now},
                    "$inc": {"version": 1},
                },
                session=tx,
            )
            if not changed.modified_count:
                return None
            await self.store.contacts.insert_one(new_contact, session=tx)
            await self.store.requests.insert_one(request, session=tx)
            await self.auth.store.audit(
                "contact_replaced",
                rid,
                owner=owner_id,
                target=current["_id"],
                target_type="contact",
                tx=tx,
            )
            await self.auth.store.audit(
                "contact_enrollment_requested",
                rid,
                owner=owner_id,
                target=new_id,
                target_type="contact",
                tx=tx,
            )
            await self.auth.store.audit(
                "verification_started",
                rid,
                owner=owner_id,
                target=request["_id"],
                target_type="verification",
                reason="enrollment",
                tx=tx,
            )
            return current, pending

        try:
            replaced = await self.financial.store.write(owner, rid, replace)
        except DuplicateKeyError:
            raise ApiError(
                409,
                "contact_destination_in_use",
                "That contact destination is already enrolled.",
                correlation=rid,
            ) from None
        if replaced is None:
            raise conflict(rid, "contact_changed")
        previous_contact, revoked_requests = replaced
        await self._best_effort_contact_change(previous_contact, revoked_requests, rid)
        sent = await self._dispatch(request, capability, destination, rid)
        return {
            "contact": self._public_contact(new_contact),
            "verification": self._public_verification(sent),
            "transportMode": transport_mode,
        }

    async def contacts(self, owner, rid, *, limit=20, cursor=None):
        await self._owner_throttle(owner, rid)
        before = (
            decode_cursor(self.auth.tokens, "contacts", owner.user["_id"], cursor, rid)
            if cursor
            else None
        )
        rows = (
            await self.store.contacts.find(owner.owned(before_query(before)))
            .sort([("created_at", -1), ("_id", -1)])
            .limit(limit + 1)
            .to_list()
        )
        next_cursor = (
            cursor_for(self.auth.tokens, "contacts", owner.user["_id"], rows[limit - 1])
            if len(rows) > limit
            else None
        )
        return {
            "items": [self._public_contact(row) for row in rows[:limit]],
            "nextCursor": next_cursor,
            "transportMode": self.contact_transport_mode,
        }

    async def revoke_contact(self, owner, contact_id, expected_version, rid):
        await self._owner_throttle(owner, rid, write=True)

        async def revoke(tx):
            now = financial_now()
            await self._fresh_owner_session(owner, tx, rid)
            contact = await self.store.contacts.find_one(
                owner.owned(
                    {
                        "_id": contact_id,
                        "version": expected_version,
                        "status": {"$in": ["pending", "active"]},
                    }
                ),
                session=tx,
            )
            if contact is None:
                return None
            pending = await self._revoke_pending_for_contact(contact, now, rid, tx)
            changed = await self.store.contacts.update_one(
                {"_id": contact_id, "owner_id": owner.user["_id"], "version": expected_version},
                {
                    "$set": {"status": "revoked", "revoked_at": now, "updated_at": now},
                    "$inc": {"version": 1},
                },
                session=tx,
            )
            if not changed.modified_count:
                return None
            await self.auth.store.audit(
                "contact_revoked",
                rid,
                owner=owner.user["_id"],
                target=contact_id,
                target_type="contact",
                tx=tx,
            )
            return contact, pending

        result = await self.financial.store.write(owner, rid, revoke)
        if result is None:
            raise conflict(rid, "contact_changed")
        contact, pending = result
        await self._best_effort_contact_change(contact, pending, rid)

    async def _load_payment_binding(self, owner, transaction, now, tx, rid):
        snapshot = checked_snapshot(transaction, rid)
        if transaction["assessment_valid_until"] <= now or transaction["purge_at"] <= now:
            raise stale(rid)
        pair = await self.financial.store.find_assessment(owner, transaction["assessment_id"], tx)
        if pair is None:
            raise unavailable(rid)
        incident, analysis = pair
        result = analysis["result"]
        if (
            incident["_id"] != transaction["incident_id"]
            or analysis["result_version"] != transaction["assessment_version"]
            or result.get("credentialRestricted")
            or result["payment"]["amountMinor"] != transaction["amount_minor"]
            or result["payment"]["beneficiaryId"] != str(transaction["beneficiary_id"])
            or snapshot.get("assessmentVersion") != analysis["result_version"]
            or snapshot.get("assessmentId") != str(analysis["_id"])
        ):
            raise stale(rid)
        beneficiary = await self.financial.beneficiaries.load(
            owner, ObjectId(snapshot["beneficiaryId"]), tx
        )
        if (
            beneficiary is None
            or beneficiary["status"] != "active"
            or beneficiary["version"] != result["payment"]["beneficiaryVersion"]
            or beneficiary["destination_version"] != snapshot["destinationVersion"]
            or beneficiary["reference"] != snapshot["recipientReference"]
        ):
            raise stale(rid)
        source_id = incident.get("source_incident_id")
        if source_id:
            source = await self.financial.source(owner, source_id, tx)
            if (
                source is None
                or source[0].get("eligibility_cutoff_at") != incident["eligibility_cutoff_at"]
                or str(source[1]["_id"]) != result.get("sourceAnalysisId")
                or source[1]["result_version"] != result.get("sourceAnalysisVersion")
            ):
                raise stale(rid)
        return incident, analysis, result, snapshot, beneficiary

    async def _load_current_risk(self, owner, incident, analysis, now, tx, rid):
        assessment = await self.financial.risk.for_payment(owner, analysis["_id"], now, tx)
        if assessment is None:
            return None
        payment = bound_payment(incident, analysis)
        expected = payment_binding(owner.user["_id"], payment)
        if (
            assessment["expires_at"] <= now
            or assessment["purge_at"] <= now
            or not hmac.compare_digest(assessment.get("binding_digest", ""), expected)
            or assessment["result"]["decision"].get("financialAuthority") == "authorized"
        ):
            raise stale(rid)
        for reference in assessment["result"].get("sources", []):
            if reference.get("kind") == "financial":
                if (reference.get("analysisId"), reference.get("version")) != (
                    str(analysis["_id"]),
                    analysis["result_version"],
                ):
                    raise stale(rid)
                continue
            source = await self.financial.source(owner, ObjectId(reference["incidentId"]), tx)
            if source is None or (str(source[1]["_id"]), source[1]["result_version"]) != (
                reference["analysisId"],
                reference["version"],
            ):
                raise stale(rid)
        return assessment

    def _eligible_contact(self, contact, incident, cutoff, expected_version):
        return bool(
            contact
            and contact["status"] == "active"
            and contact["version"] == expected_version
            and contact.get("eligible_after") is not None
            and contact["eligible_after"] <= cutoff
            and contact.get("verified_at") is not None
            and contact["verified_at"] <= cutoff
            and incident["eligibility_cutoff_at"] == cutoff
        )

    async def start_incident(self, owner, transaction_id, data, raw_key, rid):
        await self._owner_throttle(owner, rid, write=True)
        if (
            not raw_key
            or not 16 <= len(raw_key) <= 128
            or not raw_key.isascii()
            or not all(char.isalnum() or char in "_-" for char in raw_key)
        ):
            raise ApiError(
                422, "invalid_idempotency_key", "Use a valid request key.", correlation=rid
            )
        owner_id = owner.user["_id"]
        transaction_id = ObjectId(transaction_id)
        request_key = self.auth.tokens.digest("verification_start", f"{owner_id}:{raw_key}")
        fingerprint = canonical_digest(
            [
                str(transaction_id),
                data.contactId,
                data.expectedContactVersion,
                data.expectedTransactionVersion,
            ]
        )
        existing = await self.store.requests.find_one(
            owner.owned({"request_key_digest": request_key})
        )
        if existing:
            if not hmac.compare_digest(existing["request_fingerprint"], fingerprint):
                raise conflict(rid, "idempotency_conflict")
            return self._public_verification(existing, replayed=True)
        contact_id = ObjectId(data.contactId)
        capability = token_urlsafe(32)
        destination = None
        request_row = None

        async def create(tx):
            nonlocal destination, request_row
            now = financial_now()
            await self._fresh_owner_session(owner, tx, rid)
            transaction = await self.financial.store.transactions.find_one(
                owner.owned({"_id": transaction_id, "purge_at": {"$gt": now}}), session=tx
            )
            if (
                transaction is None
                or transaction["state"] != "paused"
                or transaction["state_version"] != data.expectedTransactionVersion
            ):
                raise conflict(rid)
            incident, analysis, result, snapshot, beneficiary = await self._load_payment_binding(
                owner, transaction, now, tx, rid
            )
            risk = await self._load_current_risk(owner, incident, analysis, now, tx, rid)
            if (
                risk is None
                or risk["result"]["decision"]["independentVerification"] != "required"
                or risk["disposition"] == "restricted"
            ):
                raise conflict(rid, "current_independent_assessment_required")
            contact = await self.store.contacts.find_one(
                owner.owned(
                    {
                        "_id": contact_id,
                        "version": data.expectedContactVersion,
                        "purge_at": {"$gt": now},
                    }
                ),
                session=tx,
            )
            cutoff = incident["eligibility_cutoff_at"]
            if not self._eligible_contact(contact, incident, cutoff, data.expectedContactVersion):
                raise conflict(rid, "contact_not_eligible")
            if result["credentialRestricted"]:
                raise ApiError(
                    422, "credential_disclosure", "This request is restricted.", correlation=rid
                )
            past_attempts = await self.store.requests.count_documents(
                owner.owned({"transaction_id": transaction_id, "purpose": "incident"}),
                session=tx,
            )
            if past_attempts >= MAX_INCIDENT_ATTEMPTS:
                raise ApiError(
                    429,
                    "verification_limit",
                    "No more demo verification attempts are available.",
                    correlation=rid,
                )
            prior_terminal = await self.store.requests.find_one(
                owner.owned(
                    {
                        "transaction_id": transaction_id,
                        "purpose": "incident",
                        "status": {"$in": ["denied", "expired"]},
                    }
                ),
                session=tx,
            )
            if prior_terminal:
                raise conflict(rid, "verification_terminal")
            destination = self._decrypt_contact(contact)[1]
            expires = min(
                now + INCIDENT_LIFETIME, transaction["assessment_valid_until"], risk["expires_at"]
            )
            if expires <= now:
                raise stale(rid)
            request_row, _unused = self._new_request(
                owner_id=owner_id,
                contact=contact,
                purpose="incident",
                now=now,
                expires=expires,
                attempt=past_attempts + 1,
                extra={
                    "incident_id": incident["_id"],
                    "transaction_id": transaction_id,
                    "transaction_version": transaction["state_version"],
                    "assessment_id": analysis["_id"],
                    "assessment_version": analysis["result_version"],
                    "risk_assessment_id": risk["_id"],
                    "risk_policy_version": risk["policy_version"],
                    "risk_normalization_version": risk["normalization_version"],
                    "financial_binding_digest": risk["binding_digest"],
                    "snapshot_digest": transaction["snapshot_digest"],
                    "request_key_digest": request_key,
                    "request_fingerprint": fingerprint,
                },
            )
            request_row["token_digest"] = self.auth.tokens.digest(
                f"verification:incident:{request_row['_id']}", capability
            )
            await self.store.requests.insert_one(request_row, session=tx)
            await self.auth.store.audit(
                "verification_started",
                rid,
                owner=owner_id,
                target=request_row["_id"],
                target_type="verification",
                reason="incident",
                tx=tx,
            )

        try:
            await self.financial.store.write(owner, rid, create)
        except DuplicateKeyError:
            raise conflict(rid, "verification_already_pending") from None
        sent = await self._dispatch(request_row, capability, destination, rid)
        return self._public_verification(sent)

    async def verifications(
        self, owner, rid, *, status=None, purpose=None, transaction_id=None, limit=20, cursor=None
    ):
        await self._owner_throttle(owner, rid)
        query = {}
        if status:
            query["status"] = status
        if purpose:
            query["purpose"] = purpose
        if transaction_id:
            query["transaction_id"] = ObjectId(transaction_id)
        scope = f"verifications:{status}:{purpose}:{transaction_id}"
        before = (
            decode_cursor(self.auth.tokens, scope, owner.user["_id"], cursor, rid)
            if cursor
            else None
        )
        rows = (
            await self.store.requests.find(owner.owned(query | before_query(before)))
            .sort([("created_at", -1), ("_id", -1)])
            .limit(limit + 1)
            .to_list()
        )
        next_cursor = (
            cursor_for(self.auth.tokens, scope, owner.user["_id"], rows[limit - 1])
            if len(rows) > limit
            else None
        )
        items = []
        for row in rows[:limit]:
            if row["status"] == "pending" and row["expires_at"] <= financial_now():
                row = await self._expire_request(row, rid)
            items.append(self._public_verification(row))
        return {"items": items, "nextCursor": next_cursor}

    async def verification_detail(self, owner, verification_id, rid):
        await self._owner_throttle(owner, rid)
        row = await self.store.requests.find_one(owner.owned({"_id": verification_id}))
        if row is None:
            raise unavailable(rid)
        if row["status"] == "pending" and row["expires_at"] <= financial_now():
            row = await self._expire_request(row, rid)
        at = financial_now()
        targets = [{"target_type": "verification", "target_id": verification_id}]
        if row.get("transaction_id") is not None:
            targets.append(
                {"target_type": "simulation", "target_id": row["transaction_id"]}
            )
        events = await self.auth.store.audits.find(
            owner.owned({"$or": targets, "purge_at": {"$gt": at}}),
            {
                "_id": 1,
                "event_type": 1,
                "actor_type": 1,
                "outcome": 1,
                "reason_code": 1,
                "created_at": 1,
                "correlation_id": 1,
            },
        ).sort([("created_at", 1), ("_id", 1)]).limit(100).to_list()

        correlation_ids = {event["correlation_id"] for event in events}
        if correlation_ids:
            contact_events = await self.auth.store.audits.find(
                owner.owned(
                    {
                        "target_type": "contact",
                        "target_id": row["contact_id"],
                        "correlation_id": {"$in": list(correlation_ids)},
                        "purge_at": {"$gt": at},
                    }
                ),
                {
                    "_id": 1,
                    "event_type": 1,
                    "actor_type": 1,
                    "outcome": 1,
                    "reason_code": 1,
                    "created_at": 1,
                    "correlation_id": 1,
                },
            ).to_list()
            events.extend(contact_events)

        events.sort(key=lambda event: (event["created_at"], event["_id"]))
        financial_context = None
        financial_context_status = "not_applicable"
        if row.get("transaction_id") is not None:
            financial_context_status = "unavailable"
            transaction = await self.financial.store.transactions.find_one(
                owner.owned(
                    {
                        "_id": row["transaction_id"],
                        "purge_at": {"$gt": at},
                    }
                )
            )
            if transaction is not None:
                if not hmac.compare_digest(
                    transaction.get("snapshot_digest", ""), row.get("snapshot_digest", "")
                ):
                    financial_context_status = "changed"
                else:
                    financial_context = public_simulation(transaction, rid)
                    financial_context_status = "available"

        result = self._public_verification(row)
        result.update(
            {
                "binding": {
                    "incidentId": str(row["incident_id"]) if row.get("incident_id") else None,
                    "transactionId": str(row["transaction_id"])
                    if row.get("transaction_id")
                    else None,
                    "transactionVersion": row.get("transaction_version"),
                    "assessmentId": str(row["assessment_id"])
                    if row.get("assessment_id")
                    else None,
                    "assessmentVersion": row.get("assessment_version"),
                    "riskAssessmentId": str(row["risk_assessment_id"])
                    if row.get("risk_assessment_id")
                    else None,
                    "riskPolicyVersion": row.get("risk_policy_version"),
                    "riskNormalizationVersion": row.get("risk_normalization_version"),
                    "financialBindingDigest": row.get("financial_binding_digest"),
                    "snapshotDigest": row.get("snapshot_digest"),
                },
                "financialContext": financial_context,
                "financialContextStatus": financial_context_status,
                "timeline": [
                    {
                        "id": str(event["_id"]),
                        "event": event["event_type"],
                        "actor": event["actor_type"],
                        "outcome": event["outcome"],
                        "reasonCode": event.get("reason_code"),
                        "createdAt": event["created_at"],
                    }
                    for event in events
                ],
            }
        )
        return result

    async def _expire_request(self, row, rid):
        async def expire(tx):
            now = financial_now()
            changed = await self.store.requests.find_one_and_update(
                {"_id": row["_id"], "status": "pending", "expires_at": {"$lte": now}},
                {
                    "$set": {
                        "status": "expired",
                        "updated_at": now,
                        "consumed_at": now,
                        "reason_code": "capability_expired",
                    },
                    "$unset": {"token_digest": "", "token_key_id": ""},
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if changed:
                await self.auth.store.audit(
                    "verification_expired",
                    rid,
                    owner=row["owner_id"],
                    target=row["_id"],
                    target_type="verification",
                    outcome="failure",
                    reason="capability_expired",
                    tx=tx,
                )
                return changed
            return await self.store.requests.find_one({"_id": row["_id"]}, session=tx)

        return await self.auth.store.transaction(expire)

    async def demo_inbox(self, destination, ip, rid):
        await self._public_throttle(ip, rid)
        if self.contact_transport_mode != "demo" or destination not in DEMO_DESTINATIONS:
            raise unavailable(rid)
        async with self._outbox_lock:
            candidates = [
                item.copy() for item in self._outbox.values() if item["destination"] == destination
            ]
        items = []
        now = financial_now()
        for item in candidates:
            row = await self.store.requests.find_one(
                {
                    "_id": ObjectId(item["id"]),
                    "status": "pending",
                    "delivery.status": "demo_available",
                    "expires_at": {"$gt": now},
                }
            )
            if row:
                items.append(
                    {
                        "verificationId": item["id"],
                        "purpose": item["purpose"],
                        "createdAt": item["createdAt"],
                        "expiresAt": item["expiresAt"],
                        "link": item["link"],
                    }
                )
            else:
                async with self._outbox_lock:
                    self._outbox.pop(item["id"], None)
        return {
            "transport": "isolated_demo_inbox",
            "identityAssurance": "synthetic_only",
            "items": sorted(items, key=lambda item: item["createdAt"], reverse=True),
        }

    async def _capability_row(self, proof: VerificationProof, purpose, ip, rid):
        await self._public_throttle(ip, rid)
        if self.contact_transport_mode == "disabled":
            raise unavailable(rid)
        request_id = ObjectId(proof.requestId)
        token = proof.token.get_secret_value()
        digest = self.auth.tokens.digest(f"verification:{purpose}:{request_id}", token)
        now = financial_now()
        row = await self.store.requests.find_one(
            {
                "_id": request_id,
                "purpose": purpose,
                "status": "pending",
                "delivery.transport": self.contact_transport_mode,
                "delivery.status": {"$in": USABLE_DELIVERY_STATUSES},
                "token_digest": digest,
                "expires_at": {"$gt": now},
            }
        )
        if row is None:
            raise unavailable(rid)
        return row

    async def _public_preview(self, request_row, rid, tx=None):
        now = financial_now()
        contact = await self.store.contacts.find_one(
            {
                "_id": request_row["contact_id"],
                "owner_id": request_row["owner_id"],
                "version": request_row["contact_version"],
            },
            session=tx,
        )
        user = await self.auth.store.users.find_one(
            {"_id": request_row["owner_id"], "status": "active"}, session=tx
        )
        if contact is None or user is None:
            raise unavailable(rid)
        if (
            not self._transport_is_current(request_row)
            or contact.get("transport_mode", "demo")
            != request_row.get("delivery", {}).get("transport", "demo")
        ):
            raise unavailable(rid)
        name, destination = self._decrypt_contact(contact)
        if request_row["purpose"] == "enrollment":
            if contact["status"] != "pending":
                raise unavailable(rid)
            local, domain = destination.split("@", 1)
            return {
                "id": str(request_row["_id"]),
                "purpose": "enrollment",
                "contactName": name,
                "channel": contact["channel"],
                "destinationHint": f"{local[:8]}@{domain}",
                "expiresAt": request_row["expires_at"],
                "consentVersion": CONSENT_VERSION,
                "simulation": True,
                "identityAssurance": "synthetic_only"
                if contact.get("transport_mode", "demo") == "demo"
                else "email_channel_possession",
            }
        owner = _OwnerScope(request_row["owner_id"])
        transaction = await self.financial.store.transactions.find_one(
            {"_id": request_row["transaction_id"], "owner_id": request_row["owner_id"]},
            session=tx,
        )
        if (
            transaction is None
            or transaction["state"] != "paused"
            or transaction["state_version"] != request_row["transaction_version"]
            or transaction["snapshot_digest"] != request_row["snapshot_digest"]
        ):
            raise unavailable(rid)
        incident, analysis, result, snapshot, _beneficiary = await self._load_payment_binding(
            owner, transaction, now, tx, rid
        )
        risk = await self._load_current_risk(owner, incident, analysis, now, tx, rid)
        if (
            risk is None
            or analysis["_id"] != request_row.get("assessment_id")
            or analysis["result_version"] != request_row.get("assessment_version")
            or risk["_id"] != request_row["risk_assessment_id"]
            or risk["policy_version"] != request_row["risk_policy_version"]
            or risk["normalization_version"] != request_row["risk_normalization_version"]
            or risk["binding_digest"] != request_row["financial_binding_digest"]
            or risk["result"]["decision"]["independentVerification"] != "required"
            or risk["disposition"] == "restricted"
        ):
            raise unavailable(rid)
        if contact["status"] != "active" or not self._eligible_contact(
            contact, incident, incident["eligibility_cutoff_at"], request_row["contact_version"]
        ):
            raise unavailable(rid)
        return {
            "id": str(request_row["_id"]),
            "purpose": "incident",
            "contactName": name,
            "amountMinor": snapshot["amountMinor"],
            "currency": snapshot["currency"],
            "beneficiaryName": snapshot["beneficiaryName"],
            "method": snapshot["method"],
            "purposeLabel": snapshot["purpose"],
            "expiresAt": request_row["expires_at"],
            "simulation": True,
            "identityAssurance": "synthetic_only"
            if contact.get("transport_mode", "demo") == "demo"
            else "email_channel_possession",
            "riskAssessmentId": str(risk["_id"]),
        }

    async def preview_proof(self, proof, ip, rid):
        # Purpose is looked up from the request ID only after validating the provided secret
        # against both purpose domains, avoiding a purpose oracle.
        await self._public_throttle(ip, rid)
        if self.contact_transport_mode == "disabled":
            raise unavailable(rid)
        request_id = ObjectId(proof.requestId)
        token = proof.token.get_secret_value()
        for purpose in ("enrollment", "incident"):
            digest = self.auth.tokens.digest(f"verification:{purpose}:{request_id}", token)
            row = await self.store.requests.find_one(
                {
                    "_id": request_id,
                    "purpose": purpose,
                    "status": "pending",
                    "delivery.transport": self.contact_transport_mode,
                    "delivery.status": {"$in": USABLE_DELIVERY_STATUSES},
                    "token_digest": digest,
                    "expires_at": {"$gt": financial_now()},
                }
            )
            if row:
                try:
                    return await self._public_preview(row, rid)
                except ApiError as error:
                    if error.status < 500:
                        raise unavailable(rid) from None
                    raise
        raise unavailable(rid)

    async def respond_enrollment(self, proof, decision, consent_version, ip, rid):
        row = await self._capability_row(proof, "enrollment", ip, rid)
        request_id = row["_id"]
        capability_digest = row["token_digest"]

        async def respond(tx):
            now = financial_now()
            current = await self.store.requests.find_one(
                {
                    "_id": request_id,
                    "status": "pending",
                    "purpose": "enrollment",
                    "delivery.transport": self.contact_transport_mode,
                    "delivery.status": {"$in": USABLE_DELIVERY_STATUSES},
                    "token_digest": capability_digest,
                    "expires_at": {"$gt": now},
                },
                session=tx,
            )
            if current is None or consent_version != CONSENT_VERSION:
                raise unavailable(rid)
            user = await self.auth.store.users.find_one(
                {"_id": current["owner_id"], "status": "active"}, session=tx
            )
            contact = await self.store.contacts.find_one(
                {
                    "_id": current["contact_id"],
                    "owner_id": current["owner_id"],
                    "version": current["contact_version"],
                    "status": "pending",
                },
                session=tx,
            )
            if user is None or contact is None:
                raise unavailable(rid)
            if await self.auth.store.fence_account(user, tx) is None:
                raise unavailable(rid)
            consumed = await self.store.requests.find_one_and_update(
                {
                    "_id": request_id,
                    "status": "pending",
                    "token_digest": capability_digest,
                    "expires_at": {"$gt": now},
                },
                {
                    "$set": {
                        "status": "confirmed" if decision == "accept" else "denied",
                        "consumed_at": now,
                        "updated_at": now,
                        "reason_code": "consent_accepted"
                        if decision == "accept"
                        else "consent_declined",
                    },
                    "$unset": {"token_digest": "", "token_key_id": ""},
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if consumed is None:
                raise unavailable(rid)
            contact_fields = {
                "status": "active" if decision == "accept" else "declined",
                "updated_at": now,
            }
            if decision == "accept":
                contact_fields.update(
                    {
                        "consent_version": CONSENT_VERSION,
                        "verified_at": now,
                        "eligible_after": now + CONTACT_COOLING,
                    }
                )
            else:
                contact_fields["revoked_at"] = now
            changed = await self.store.contacts.update_one(
                {
                    "_id": contact["_id"],
                    "owner_id": contact["owner_id"],
                    "version": contact["version"],
                    "status": "pending",
                },
                {"$set": contact_fields, "$inc": {"version": 1}},
                session=tx,
            )
            if not changed.modified_count:
                raise unavailable(rid)
            await self.auth.store.audit(
                "contact_consent_recorded" if decision == "accept" else "contact_consent_declined",
                rid,
                owner=contact["owner_id"],
                target=contact["_id"],
                target_type="contact",
                reason="consent_v1" if decision == "accept" else "declined",
                actor_type="contact",
                tx=tx,
            )
            await self.auth.store.audit(
                "verification_confirmed" if decision == "accept" else "verification_denied",
                rid,
                owner=current["owner_id"],
                target=request_id,
                target_type="verification",
                reason="enrollment",
                actor_type="contact",
                tx=tx,
            )

        try:
            await self.auth.store.transaction(respond)
        except ApiError as error:
            if error.status in {401, 404, 409, 422}:
                raise unavailable(rid) from None
            raise
        await self._best_effort_request_response(row, decision, rid)

    async def respond_incident(self, proof, decision, ip, rid):
        row = await self._capability_row(proof, "incident", ip, rid)
        request_id = row["_id"]
        capability_digest = row["token_digest"]

        async def respond(tx):
            now = financial_now()
            current = await self.store.requests.find_one(
                {
                    "_id": request_id,
                    "status": "pending",
                    "purpose": "incident",
                "delivery.transport": self.contact_transport_mode,
                    "delivery.status": {"$in": USABLE_DELIVERY_STATUSES},
                    "token_digest": capability_digest,
                    "expires_at": {"$gt": now},
                },
                session=tx,
            )
            if current is None:
                raise unavailable(rid)
            owner = _OwnerScope(current["owner_id"])
            transaction = await self.financial.store.transactions.find_one(
                {
                    "_id": current["transaction_id"],
                    "owner_id": current["owner_id"],
                    "state": "paused",
                    "state_version": current["transaction_version"],
                    "snapshot_digest": current["snapshot_digest"],
                    "assessment_valid_until": {"$gt": now},
                    "purge_at": {"$gt": now},
                },
                session=tx,
            )
            contact = await self.store.contacts.find_one(
                {
                    "_id": current["contact_id"],
                    "owner_id": current["owner_id"],
                    "status": "active",
                    "version": current["contact_version"],
                },
                session=tx,
            )
            user = await self.auth.store.users.find_one(
                {
                    "_id": current["owner_id"],
                    "status": "active",
                },
                session=tx,
            )
            if transaction is None or contact is None or user is None:
                raise unavailable(rid)
            if await self.auth.store.fence_account(user, tx) is None:
                raise unavailable(rid)
            incident, analysis, result, _snapshot, _beneficiary = await self._load_payment_binding(
                owner, transaction, now, tx, rid
            )
            risk = await self._load_current_risk(owner, incident, analysis, now, tx, rid)
            if (
                risk is None
                or risk["_id"] != current["risk_assessment_id"]
                or analysis["_id"] != current["assessment_id"]
                or analysis["result_version"] != current["assessment_version"]
                or risk["policy_version"] != current["risk_policy_version"]
                or risk["normalization_version"] != current["risk_normalization_version"]
                or risk["binding_digest"] != current["financial_binding_digest"]
                or risk["result"]["decision"]["independentVerification"] != "required"
                or risk["disposition"] == "restricted"
                or result["credentialRestricted"]
            ):
                raise unavailable(rid)
            if not self._eligible_contact(
                contact, incident, incident["eligibility_cutoff_at"], current["contact_version"]
            ):
                raise unavailable(rid)
            consumed = await self.store.requests.find_one_and_update(
                {
                    "_id": request_id,
                    "status": "pending",
                    "token_digest": capability_digest,
                    "expires_at": {"$gt": now},
                },
                {
                    "$set": {
                        "status": "confirmed" if decision == "confirm" else "denied",
                        "consumed_at": now,
                        "updated_at": now,
                        "reason_code": "contact_confirmed"
                        if decision == "confirm"
                        else "contact_denied",
                    },
                    "$unset": {"token_digest": "", "token_key_id": ""},
                },
                session=tx,
                return_document=ReturnDocument.AFTER,
            )
            if consumed is None:
                raise unavailable(rid)
            await self.auth.store.audit(
                "verification_confirmed" if decision == "confirm" else "verification_denied",
                rid,
                owner=current["owner_id"],
                target=request_id,
                target_type="verification",
                reason="contact_confirmed" if decision == "confirm" else "contact_denied",
                actor_type="contact",
                tx=tx,
            )

        try:
            await self.auth.store.transaction(respond)
        except ApiError as error:
            if error.status in {401, 404, 409, 422}:
                raise unavailable(rid) from None
            raise
        await self._best_effort_request_response(row, decision, rid)

    async def _revoke_transaction_requests(self, transaction, now, rid, tx):
        rows = await self.store.requests.find(
            {
                "owner_id": transaction["owner_id"],
                "transaction_id": transaction["_id"],
                "purpose": "incident",
                "status": "pending",
            },
            session=tx,
        ).to_list()
        for row in rows:
            await self.store.requests.update_one(
                {"_id": row["_id"], "status": "pending"},
                {
                    "$set": {
                        "status": "revoked",
                        "updated_at": now,
                        "reason_code": "simulation_cancelled",
                    },
                    "$unset": {"token_digest": "", "token_key_id": ""},
                },
                session=tx,
            )
            await self.auth.store.audit(
                "verification_revoked",
                rid,
                owner=transaction["owner_id"],
                target=row["_id"],
                target_type="verification",
                reason="simulation_cancelled",
                tx=tx,
            )
        return rows

    async def review(self, owner, transaction_id, data, rid):
        await self._owner_throttle(owner, rid, write=True)
        transaction_id = ObjectId(transaction_id)
        owner_id = owner.user["_id"]

        async def decide(tx):
            now = financial_now()
            await self._fresh_owner_session(owner, tx, rid)
            query = owner.owned({"_id": transaction_id, "purge_at": {"$gt": now}})
            transaction = await self.financial.store.transactions.find_one(query, session=tx)
            if transaction is None:
                raise unavailable(rid)
            checked_snapshot(transaction, rid)
            if (
                transaction["state"] not in {"paused", "ready_for_review"}
                or transaction["state_version"] != data.expectedVersion
            ):
                await self.auth.store.audit(
                    "invalid_state_transition",
                    rid,
                    owner=owner_id,
                    target=transaction_id,
                    target_type="simulation",
                    outcome="failure",
                    tx=tx,
                )
                raise conflict(rid, "state_conflict")
            if data.decision == "cancel":
                updated = await self.financial.store.transactions.find_one_and_update(
                    query | {"state": transaction["state"], "state_version": data.expectedVersion},
                    {
                        "$set": {
                            "state": "cancelled",
                            "updated_at": now,
                            "decided_at": now,
                            "last_reason_code": "owner_cancelled",
                        },
                        "$inc": {"state_version": 1},
                    },
                    return_document=ReturnDocument.AFTER,
                    session=tx,
                )
                if updated is None:
                    raise conflict(rid, "state_conflict")
                cancelled_requests = await self._revoke_transaction_requests(
                    transaction, now, rid, tx
                )
                await self.auth.store.audit(
                    "simulation_cancelled",
                    rid,
                    owner=owner_id,
                    target=transaction_id,
                    target_type="simulation",
                    tx=tx,
                )
                return {"result": public_simulation(updated, rid), "cancelled": cancelled_requests}

            if transaction["assessment_valid_until"] <= now:
                raise stale(rid)
            incident, analysis, result, snapshot, _beneficiary = await self._load_payment_binding(
                owner, transaction, now, tx, rid
            )
            risk = await self._load_current_risk(owner, incident, analysis, now, tx, rid)
            if risk and risk["disposition"] == "restricted":
                raise ApiError(
                    422,
                    "risk_restricted",
                    "The current findings restrict this simulation.",
                    correlation=rid,
                )
            if result["credentialRestricted"]:
                raise ApiError(
                    422, "credential_disclosure", "This request is restricted.", correlation=rid
                )
            if (
                transaction["state"] == "ready_for_review"
                and result.get("provisionalStatus") != "ready_for_review"
            ):
                raise stale(rid)
            requires_contact = bool(
                transaction["state"] == "paused"
                or (risk and risk["result"]["decision"]["independentVerification"] == "required")
            )
            if requires_contact:
                if (
                    risk is None
                    or risk["result"]["decision"]["independentVerification"] != "required"
                ):
                    raise conflict(rid, "current_independent_assessment_required")
                confirmed = await self.store.requests.find_one(
                    {
                        "owner_id": owner_id,
                        "transaction_id": transaction_id,
                        "purpose": "incident",
                        "status": "confirmed",
                        "contact_version": {"$gt": 0},
                        "risk_assessment_id": risk["_id"],
                        "risk_policy_version": risk["policy_version"],
                        "risk_normalization_version": risk["normalization_version"],
                        "financial_binding_digest": risk["binding_digest"],
                        "snapshot_digest": transaction["snapshot_digest"],
                        "assessment_id": analysis["_id"],
                        "assessment_version": analysis["result_version"],
                        "transaction_version": transaction["state_version"],
                        "expires_at": {"$gt": now},
                    },
                    session=tx,
                )
                if confirmed is None:
                    raise conflict(rid, "independent_verification_required")
                contact = await self.store.contacts.find_one(
                    {
                        "_id": confirmed["contact_id"],
                        "owner_id": owner_id,
                        "status": "active",
                        "version": confirmed["contact_version"],
                        "consent_version": CONSENT_VERSION,
                    },
                    session=tx,
                )
                if not self._eligible_contact(
                    contact,
                    incident,
                    incident["eligibility_cutoff_at"],
                    confirmed["contact_version"],
                ):
                    raise conflict(rid, "contact_no_longer_eligible")
            # A contact response is advisory evidence; only this fresh owner action
            # records completion, and the record remains a simulated transaction.
            updated = await self.financial.store.transactions.find_one_and_update(
                query
                | {
                    "state": transaction["state"],
                    "state_version": data.expectedVersion,
                    "snapshot_digest": transaction["snapshot_digest"],
                    "assessment_valid_until": {"$gt": now},
                },
                {
                    "$set": {
                        "state": "completed",
                        "updated_at": now,
                        "decided_at": now,
                        "last_reason_code": "owner_manual_review_completed",
                    },
                    "$inc": {"state_version": 1},
                },
                return_document=ReturnDocument.AFTER,
                session=tx,
            )
            if updated is None:
                raise conflict(rid, "state_conflict")
            await self._revoke_transaction_requests(transaction, now, rid, tx)
            await self.auth.store.audit(
                "simulation_completed",
                rid,
                owner=owner_id,
                target=transaction_id,
                target_type="simulation",
                reason="owner_manual_review",
                tx=tx,
            )
            await self.auth.store.audit(
                "simulation_review_completed",
                rid,
                owner=owner_id,
                target=transaction_id,
                target_type="simulation",
                reason="simulated_only",
                tx=tx,
            )
            return {"result": public_simulation(updated, rid), "cancelled": []}

        outcome = await self.financial.store.write(owner, rid, decide)
        await self._best_effort_cancellation(outcome["cancelled"], rid)
        return outcome["result"]
