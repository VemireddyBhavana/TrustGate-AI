from asyncio import gather
from datetime import timedelta

from app.db.risk import COLLECTION
from app.security.tokens import now_utc

ANALYSIS_KINDS = ("message", "audio", "video", "financial")
ACTIVITY_CODES = (
    "message_analyzed",
    "audio_analyzed",
    "video_analyzed",
    "financial_assessment_completed",
    "beneficiary_created",
    "beneficiary_updated",
    "beneficiary_archived",
    "simulation_created",
    "simulation_cancelled",
    "payment_request_restricted",
    "session_revoked",
    "reauthentication_succeeded",
    "risk_assessment_created",
    "risk_simulation_denied",
    "contact_enrollment_requested",
    "contact_consent_recorded",
    "contact_consent_declined",
    "contact_revoked",
    "contact_replaced",
    "verification_started",
    "verification_confirmed",
    "verification_denied",
    "verification_expired",
    "verification_revoked",
    "simulation_completed",
    "simulation_review_completed",
)


async def aggregate(collection, pipeline):
    cursor = await collection.aggregate(pipeline, maxTimeMS=5000)
    return await cursor.to_list()


async def dashboard_snapshot(store, identity):
    now = now_utc()
    first_day = now.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=13)
    visible = identity.owned({"is_demo_seed": False, "purge_at": {"$gt": now}})
    retained = identity.owned({"purge_at": {"$gt": now}})
    owner = identity.user["_id"]
    financial = {"$eq": ["$kind", "financial"]}
    audio = {"$eq": ["$kind", "audio"]}
    video = {"$eq": ["$kind", "video"]}
    signal_array = {
        "$ifNull": [
            {
                "$cond": [
                    audio,
                    "$evidence.result.textAnalysis.signals",
                    {
                        "$cond": [
                            video,
                            "$evidence.result.audio.analysis.textAnalysis.signals",
                            "$evidence.result.signals",
                        ]
                    },
                ]
            },
            [],
        ]
    }
    findings = {
        "$filter": {
            "input": {"$ifNull": ["$evidence.result.findings", []]},
            "as": "finding",
            "cond": {
                "$and": [
                    {"$in": ["$$finding.severity", ["review", "restriction"]]},
                    {"$eq": ["$$finding.status", "detected"]},
                ]
            },
        }
    }
    signals = {
        "$filter": {
            "input": signal_array,
            "as": "signal",
            "cond": {"$in": ["$$signal.severity", ["caution", "high"]]},
        }
    }
    risk_rows = store.auth.database[f"{store.auth.prefix}{COLLECTION}"]
    verification_rows = store.auth.database[f"{store.auth.prefix}verification_requests"]
    contact_rows = store.auth.database[f"{store.auth.prefix}contacts"]
    analyses, transactions, beneficiaries, activity, risk_rows_data, restrictions = await gather(
        aggregate(
            store.incidents,
            [
                {
                    "$match": visible
                    | {"kind": {"$in": list(ANALYSIS_KINDS)}, "status": "completed"}
                },
                {
                    "$lookup": {
                        "from": store.results.name,
                        "localField": "analysis_id",
                        "foreignField": "_id",
                        "let": {"incident": "$_id"},
                        "pipeline": [
                            {
                                "$match": {
                                    "owner_id": owner,
                                    "purge_at": {"$gt": now},
                                    "$expr": {"$eq": ["$incident_id", "$$incident"]},
                                }
                            },
                            {
                                "$project": {
                                    "_id": 0,
                                    "result.signals": 1,
                                    "result.textAnalysis.signals": 1,
                                    "result.audio.analysis.textAnalysis.signals": 1,
                                    "result.findings": 1,
                                }
                            },
                        ],
                        "as": "evidence",
                    }
                },
                {"$unwind": "$evidence"},
                {"$set": {"indicators": {"$cond": [financial, findings, signals]}}},
                {
                    "$facet": {
                        "counts": [
                            {
                                "$group": {
                                    "_id": "$kind",
                                    "count": {"$sum": 1},
                                    "suspicious": {
                                        "$sum": {
                                            "$cond": [{"$gt": [{"$size": "$indicators"}, 0]}, 1, 0]
                                        }
                                    },
                                }
                            }
                        ],
                        "daily": [
                            {"$match": {"created_at": {"$gte": first_day}}},
                            {
                                "$group": {
                                    "_id": {
                                        "day": {
                                            "$dateToString": {
                                                "date": "$created_at",
                                                "format": "%Y-%m-%d",
                                            }
                                        },
                                        "kind": "$kind",
                                    },
                                    "count": {"$sum": 1},
                                }
                            },
                        ],
                        "categories": [
                            {
                                "$project": {
                                    "categories": {"$setUnion": ["$indicators.category", []]}
                                }
                            },
                            {"$unwind": "$categories"},
                            {"$group": {"_id": "$categories", "count": {"$sum": 1}}},
                            {"$sort": {"count": -1, "_id": 1}},
                            {"$limit": 10},
                        ],
                        "recent": [
                            {"$sort": {"created_at": -1, "_id": -1}},
                            {"$limit": 6},
                            {
                                "$project": {
                                    "kind": 1,
                                    "preview": 1,
                                    "created_at": 1,
                                    "analysis_id": 1,
                                    "indicator_count": 1,
                                    "requiresReview": {"$gt": [{"$size": "$indicators"}, 0]},
                                }
                            },
                        ],
                    }
                },
            ],
        ),
        aggregate(
            store.transactions,
            [
                {"$match": visible},
                {
                    "$group": {
                        "_id": {
                            "$cond": [
                                {
                                    "$and": [
                                        {"$eq": ["$state", "ready_for_review"]},
                                        {"$lte": ["$assessment_valid_until", now]},
                                    ]
                                },
                                "paused",
                                "$state",
                            ]
                        },
                        "count": {"$sum": 1},
                    }
                },
                {"$sort": {"_id": 1}},
            ],
        ),
        store.beneficiaries.count_documents(identity.owned({"status": "active"}), maxTimeMS=5000),
        store.auth.audits.find(
            identity.owned({"event_type": {"$in": list(ACTIVITY_CODES)}, "purge_at": {"$gt": now}}),
            {"_id": 1, "event_type": 1, "created_at": 1},
        )
        .sort([("created_at", -1), ("_id", -1)])
        .limit(6)
        .max_time_ms(5000)
        .to_list(),
        aggregate(
            risk_rows,
            [
                {"$match": identity.owned({"purge_at": {"$gt": now}})},
                {
                    "$facet": {
                        "counts": [
                            {
                                "$group": {
                                    "_id": "$concern",
                                    "count": {"$sum": 1},
                                    "review": {
                                        "$sum": {
                                            "$cond": [
                                                {
                                                    "$eq": [
                                                        "$result.decision.independentVerification",
                                                        "required",
                                                    ]
                                                },
                                                1,
                                                0,
                                            ]
                                        }
                                    },
                                }
                            }
                        ],
                        "recent": [
                            {"$sort": {"created_at": -1, "_id": -1}},
                            {"$limit": 6},
                            {"$project": {"concern": 1, "created_at": 1, "disposition": 1}},
                        ],
                    }
                },
            ],
        ),
        store.auth.audits.count_documents(
            identity.owned(
                {
                    "event_type": "risk_simulation_denied",
                    "purge_at": {"$gt": now},
                }
            ),
            maxTimeMS=5000,
        ),
    )
    data = analyses[0] if analyses else {}
    by_kind = dict.fromkeys(ANALYSIS_KINDS, 0)
    by_kind.update((item["_id"], item["count"]) for item in data.get("counts", []))
    days = {
        (first_day + timedelta(days=offset)).date().isoformat(): dict.fromkeys(ANALYSIS_KINDS, 0)
        for offset in range(14)
    }
    for item in data.get("daily", []):
        if item["_id"]["day"] in days:
            days[item["_id"]["day"]][item["_id"]["kind"]] = item["count"]
    risk = risk_rows_data[0] if risk_rows_data else {}
    risk_counts = risk.get("counts", [])
    verification_counts_data = await aggregate(
        verification_rows,
        [
            {"$match": retained | {"purpose": "incident"}},
            {
                "$set": {
                    "effective_status": {
                        "$cond": [
                            {
                                "$and": [
                                    {"$eq": ["$status", "pending"]},
                                    {"$lte": ["$expires_at", now]},
                                ]
                            },
                            "expired",
                            "$status",
                        ]
                    }
                }
            },
            {"$group": {"_id": "$effective_status", "count": {"$sum": 1}}},
        ],
    )
    verification_counts = {item["_id"]: item["count"] for item in verification_counts_data}
    active_contacts = await contact_rows.count_documents(
        retained | {"status": "active"}, maxTimeMS=5000
    )
    return {
        "risk": {
            "totalAssessments": sum(item["count"] for item in risk_counts),
            "requiresReview": sum(item["review"] for item in risk_counts),
            "restrictedSimulationAttempts": restrictions,
            "evidenceModalities": [kind for kind, count in by_kind.items() if count],
            "concerns": sorted(
                ({"key": item["_id"], "count": item["count"]} for item in risk_counts),
                key=lambda item: item["key"],
            ),
            "recent": [
                {
                    "id": str(row["_id"]),
                    "concern": row["concern"],
                    "createdAt": row["created_at"],
                    "disposition": row["disposition"],
                }
                for row in risk.get("recent", [])
            ],
        },
        "summary": {
            "totalAnalyses": sum(by_kind.values()),
            "messages": by_kind["message"],
            "audio": by_kind["audio"],
            "video": by_kind["video"],
            "financial": by_kind["financial"],
            "suspiciousIncidents": sum(item["suspicious"] for item in data.get("counts", [])),
            "beneficiaries": beneficiaries,
            "simulatedPayments": sum(item["count"] for item in transactions),
            "pendingReviews": sum(
                item["count"]
                for item in transactions
                if item["_id"] in {"paused", "ready_for_review"}
            ),
        },
        "verificationSummary": {
            "activeContacts": active_contacts,
            "pending": verification_counts.get("pending", 0),
            "confirmed": verification_counts.get("confirmed", 0),
            "denied": verification_counts.get("denied", 0),
            "expired": verification_counts.get("expired", 0),
            "revoked": verification_counts.get("revoked", 0),
        },
        "timeline": [{"day": day, **counts} for day, counts in days.items()],
        "indicatorCategories": [
            {"key": item["_id"], "count": item["count"]} for item in data.get("categories", [])
        ],
        "paymentStates": [{"key": item["_id"], "count": item["count"]} for item in transactions],
        "recentIncidents": [
            {
                "id": str(item["_id"]),
                "analysisId": str(item["analysis_id"]),
                "kind": item["kind"],
                "label": item.get("preview") or "Financial assessment",
                "createdAt": item["created_at"],
                "indicatorCount": item.get("indicator_count"),
                "requiresReview": item["requiresReview"],
            }
            for item in data.get("recent", [])
        ],
        "activity": [
            {"id": str(item["_id"]), "event": item["event_type"], "createdAt": item["created_at"]}
            for item in activity
        ],
    }
