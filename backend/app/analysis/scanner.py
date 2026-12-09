from pathlib import Path

from app.analysis.model import SpamModel, load_artifact
from app.analysis.preprocess import detect_language
from app.analysis.rules import RULE_VERSION, check_links, extract_amounts, rule_findings
from app.schemas.messages import MessageInput, TextResult

SCORE_NOTE = "Uncalibrated SMS spam score. It does not estimate fraud or verify the sender."
NO_MODEL_NOTE = "The trained spam model is unavailable. Rule and offline link checks can still run."


class Scanner:
    def __init__(self, artifact: Path):
        self.model: SpamModel | None = None
        try:
            self.model = load_artifact(artifact)
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            AttributeError,
            OverflowError,
            RecursionError,
        ):
            # The user-facing status omits paths and parser details.
            pass

    def availability(self):
        return {
            "status": "available" if self.model else "unavailable",
            "version": self.model.version if self.model else None,
            "purpose": "English SMS spam classification",
            "ruleVersion": RULE_VERSION,
        }

    def classify(self, text, language):
        if not self.model:
            return {"status": "unavailable", "interpretation": NO_MODEL_NOTE}
        version = self.model.version
        if language != "en":
            return {
                "status": "not_evaluated",
                "version": version,
                "interpretation": "English coverage could not be established for this message.",
            }
        try:
            label, score = self.model.predict(text)
        except ValueError:
            return {
                "status": "inconclusive",
                "version": version,
                "interpretation": "The model could not produce a usable prediction.",
            }
        except (RuntimeError, TypeError, AttributeError, FloatingPointError):
            return {"status": "unavailable", "version": version, "interpretation": NO_MODEL_NOTE}
        if label not in {"ham", "spam"} or not 0 <= score <= 1:
            return {
                "status": "inconclusive",
                "version": version,
                "interpretation": "The model returned an unusable score.",
            }
        return {
            "status": "available",
            "version": version,
            "label": label,
            "score": score,
            "interpretation": SCORE_NOTE,
        }

    def analyze(self, message: MessageInput, *, classify_sms: bool = True) -> TextResult:
        text = message.text
        language = detect_language(text, message.languageHint)
        findings, context = rule_findings(text)
        links, truncated_links = check_links(text)
        marked_links = [link for link in links if link["characteristics"]]
        if marked_links:
            examples = ", ".join(f"Link {link['index']}" for link in marked_links[:6])
            findings.append(
                {
                    "code": "suspicious_url",
                    "category": "url",
                    "title": "Link characteristics to check",
                    "reason": "These link characteristics warrant a closer look.",
                    "severity": "caution",
                    "source": "offline_url",
                    "language": "all",
                    "evidence": examples,
                    "ruleVersion": RULE_VERSION,
                }
            )
        codes = {row["code"] for row in findings}
        financial = "financial_intent" in codes
        credential = "credential_request" in codes
        amounts, ambiguous = extract_amounts(text, financial)
        model = (
            self.classify(text, language.code)
            if classify_sms
            else {
                "status": "not_evaluated",
                "interpretation": "SMS model coverage does not include speech transcripts.",
            }
        )
        limits = ["Text cues cannot verify a sender or establish that a message is safe."]
        if language.coverage == "limited":
            limits.append(
                "Partial language coverage. Results show matching cues and offline link checks."
            )
        if model["status"] != "available":
            limits.append(model["interpretation"])
        elif message.source != "sms":
            limits.append(
                "The English model was evaluated on SMS. Results for this source may differ."
            )
        if context:
            limits.append("Some phrases appeared in warnings, negations, or reported examples.")
        if truncated_links:
            limits.append("Offline link checks were limited to the first 24 links.")
        tips = []
        if credential:
            tips.append(
                {
                    "code": "protect_credentials",
                    "text": "Keep OTPs, passwords and PINs private. Use official support channels.",
                }
            )
        if codes & {"impersonation", "emergency", "secrecy", "verification_avoidance", "threat"}:
            tips.append(
                {
                    "code": "verify_independently",
                    "text": "Check the request using contact details you already trust.",
                }
            )
        if financial or "claimed_beneficiary" in codes:
            tips.append(
                {
                    "code": "pause_payment",
                    "text": "Pause before paying. Independently confirm the amount and recipient.",
                }
            )
        if marked_links:
            tips.append(
                {
                    "code": "skip_link",
                    "text": "Leave the link unopened and use a known official website or app.",
                }
            )
        if not tips:
            tips.append(
                {
                    "code": "independent_check",
                    "text": "Verify unexpected requests before sharing details or sending money.",
                }
            )
        checks = [
            {
                "code": "financial_intent",
                "status": "detected" if financial else "clear",
                "reason": "Payment wording",
            },
            {
                "code": "credential_disclosure",
                "status": "detected" if credential else "clear",
                "reason": "Credential request wording",
            },
            {
                "code": "offline_links",
                "status": "inconclusive"
                if truncated_links
                else "detected"
                if marked_links
                else "clear",
                "reason": "Offline link characteristics",
            },
            {
                "code": "sms_classifier",
                "status": "detected"
                if model.get("label") == "spam"
                else "clear"
                if model["status"] == "available"
                else model["status"],
                "reason": model["interpretation"],
            },
        ]
        return TextResult.model_validate(
            {
                "coverage": "usable"
                if language.coverage == "usable"
                and model["status"] == "available"
                and not truncated_links
                else "limited",
                "language": language.code,
                "detectedLanguages": list(language.scripts),
                "rulesetVersion": RULE_VERSION,
                "modelEvidence": model,
                "signals": findings,
                "checks": checks,
                "financialIntent": financial,
                "credentialDisclosure": credential,
                "amounts": amounts,
                "candidateAmountMinor": amounts[0]["amountMinor"]
                if len(amounts) == 1 and not ambiguous
                else None,
                "amountAmbiguous": ambiguous,
                "links": links,
                "limitations": limits,
                "recommendations": tips,
            }
        )
