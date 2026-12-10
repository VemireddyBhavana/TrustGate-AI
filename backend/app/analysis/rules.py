import re
from dataclasses import dataclass
from decimal import Decimal
from ipaddress import ip_address
from urllib.parse import urlsplit

from app.analysis.preprocess import PRIVATE, URL

RULE_VERSION = "phase4-text-rules-2"
CREDENTIAL = (
    r"(?:otps?|one[- ]time (?:password|code)|passwords?|(?:upi|atm)\s+pin|pins?|"
    r"cvv|bank(?:ing)? credentials?|account login|recovery codes?|authentication tokens?|"
    r"aadhaar (?:number|details)|identity document)"
)
WARNING = re.compile(
    r"(?:never|do not|don['’]t|should not|must not|not to|avoid)\s+(?:ever\s+)?$", re.I
)
QUOTED = re.compile(
    r"(?:for example|example(?: scam)? message|scammer wrote|scam message says|"
    r"training example)\s*[:'’\"“ ]*$",
    re.I,
)
AMOUNT = re.compile(
    r"(?i)(?<!\w)(?:(₹|rs\.?|inr|rupees?|रु\.?|రూ\.?)\s*)?"
    r"([0-9][0-9,]{0,17}(?:\.[0-9]{1,2})?)\s*(thousand|lakhs?|crores?|rupees?)?"
    r"(?![0-9,]|\.[0-9]|\w)"
)
GROUPED = re.compile(r"(?:\d+|\d{1,3}(?:,\d{3})+|\d{1,2}(?:,\d{2})*,\d{3})")
SCALES = {
    "thousand": 1000,
    "lakh": 100_000,
    "lakhs": 100_000,
    "crore": 10_000_000,
    "crores": 10_000_000,
}
SHORTENERS = {"bit.ly", "t.co", "tinyurl.com", "is.gd", "ow.ly"}


@dataclass(frozen=True)
class Rule:
    code: str
    title: str
    reason: str
    severity: str
    patterns: tuple[tuple[str, re.Pattern], ...]


def rule(code, title, reason, severity, english, hindi="", telugu="", roman_hi="", roman_te=""):
    return Rule(
        code,
        title,
        reason,
        severity,
        tuple(
            (language, re.compile(pattern, re.I))
            for language, pattern in (
                ("en", english),
                ("hi", hindi),
                ("te", telugu),
                ("hi-Latn", roman_hi),
                ("te-Latn", roman_te),
            )
            if pattern
        ),
    )


RULES = (
    rule(
        "urgency",
        "Time pressure",
        "The wording presses for a quick decision. Pause and verify before acting.",
        "caution",
        r"\b(?:urgent(?:ly)?|right now|act immediately|send (?:the )?money now|"
        r"pay (?:now|immediately)|"
        r"do not delay|last chance|within (?:[0-9]{1,3}|five|ten|fifteen|thirty) minutes?|"
        r"respond immediately|urgent payment)\b",
        r"तुरंत|अभी भेजो|आखिरी मौका|देर मत करो",
        r"వెంటనే|ఆలస్యం చేయవద్దు|చివరి అవకాశం",
        r"\b(?:jaldi bhejo|turant bhejo)\b",
        r"\bventane pampu\b",
    ),
    rule(
        "threat",
        "Threat or fear cue",
        "A threatened penalty can pressure the recipient into acting.",
        "caution",
        r"\b(?:(?:account|card) (?:will be|is being) (?:blocked|suspended|frozen)|"
        r"you (?:will|may) be arrested|"
        r"legal action|you will lose (?:your )?money|arrest warrant)\b",
        r"खाता बंद हो जाएगा|गिरफ्तार कर लिया जाएगा",
        r"ఖాతా బ్లాక్ అవుతుంది|అరెస్టు చేస్తారు",
    ),
    rule(
        "emergency",
        "Claimed emergency",
        "A claimed emergency may be genuine. Check through a known channel.",
        "caution",
        r"\b(?:family emergency|medical emergency|emergency payment|in the hospital|"
        r"hospital emergency|"
        r"need (?:your )?help urgently|please help me now)\b",
        r"अस्पताल में|आपातकाल|मेडिकल इमरजेंसी",
        r"ఆసుపత్రిలో|అత్యవసరం|అత్యవసరంగా",
    ),
    rule(
        "emotional_pressure",
        "Emotional pressure",
        "The wording uses guilt or a relationship to press for action.",
        "caution",
        r"\b(?:if you (?:really )?care about me|you are my only hope|only you can help me|"
        r"don['’]t let me down|you owe me this)\b",
    ),
    rule(
        "impersonation",
        "Unverified identity or authority claim",
        "The sender claims a relationship or role. The app has no identity proof for that claim.",
        "caution",
        r"\b(?:(?:this is|i am|i['’]m) (?:your )?(?:son|daughter|mother|father|friend|"
        r"bank (?:officer|manager|employee)|"
        r"police officer|government officer|ceo|delivery agent|tech(?:nical)? support)|"
        r"(?:calling|messaging|writing) from (?:your )?(?:bank|customer service|"
        r"technical support|the police))\b",
        r"मैं (?:तुम्हारा बेटा|तुम्हारी बेटी|बैंक अधिकारी|पुलिस अधिकारी) हूँ",
        r"నేను మీ (?:కొడుకు|కూతురు|బ్యాంకు అధికారి|స్నేహితుడిని)",
    ),
    rule(
        "secrecy",
        "Request for secrecy",
        "Keeping the request secret can make it harder to get an independent opinion.",
        "caution",
        r"\b(?:do not tell anyone|don['’]t tell anyone|"
        r"keep this (?:confidential|secret)|tell no one)\b",
        r"किसी को मत बताओ|यह बात गुप्त रखो",
        r"ఎవరికీ చెప్పవద్దు|రహస్యంగా ఉంచండి",
        r"\bkisi ko mat batao\b",
        r"\bevariki cheppaku\b",
    ),
    rule(
        "verification_avoidance",
        "Discourages independent verification",
        "Use a number or official channel you already know to check the request.",
        "high",
        r"\b(?:(?:don['’]t|do not) (?:call me|contact the bank|"
        r"ask your family|verify with anyone(?: else)?)|"
        r"only (?:communicate|contact me) (?:through|on) this number)\b",
        r"मुझे फोन मत करो|बैंक से संपर्क मत करो",
        r"నాకు ఫోన్ చేయవద్దు|బ్యాంకును సంప్రదించవద్దు",
    ),
    rule(
        "financial_intent",
        "Payment or financial instruction",
        "Verify the purpose of this payment instruction through a known channel.",
        "info",
        r"\b(?:send (?:the )?money|transfer (?:the )?(?:money|funds|payment)|"
        r"please (?:pay|transfer)|pay(?:ing)? (?:now|immediately|the invoice|"
        r"a processing fee|via upi|by qr code)|upi payment|bank transfer|"
        r"scan (?:the |this )?qr code (?:to pay|for payment)|"
        r"payment link|processing fee|advance payment|investment deposit|"
        r"claim (?:your |a )?refund|refund request|"
        r"(?:i|we|you|they)\s+(?:need|want|request)\s+(?:₹|rs\.?|inr)\s*"
        r"[0-9][0-9,]{0,17}(?:\.[0-9]{1,2})?\s+(?:sent|transferred|paid)|"
        r"emergency payment|(?:pay|send|transfer)(?=\s+(?:(?:₹|rs\.?|inr\b)\s*[0-9]|"
        r"[0-9][0-9,]{0,17}\s+(?:thousand|lakhs?|crores?)\b)))\b",
        r"पैसे (?:भेजो|भेजें)|भुगतान (?:करो|करें)|यूपीआई से भुगतान",
        r"డబ్బు (?:పంపండి|పంపు)|చెల్లించండి|యూపీఐ ద్వారా చెల్లింపు",
        r"\bpaise bhejo\b",
        r"\b(?:dabbu pampu|ventane pampu)\b",
    ),
    rule(
        "claimed_beneficiary",
        "Claimed new payment destination",
        "A new destination in the message deserves independent confirmation.",
        "caution",
        r"\b(?:new (?:bank )?account|new payment account|new beneficiary|new upi id|"
        r"changed (?:bank )?account)\b",
        r"(?:नया|बदला हुआ) (?:बैंक खाता|यूपीआई आईडी)|नए (?:बैंक )?खाते",
        r"(?:కొత్త|మారిన) (?:బ్యాంకు ఖాతా|యూపీఐ ఐడీ)",
        r"\b(?:naya|naye) (?:bank account|upi id)\b",
        r"\b(?:kotha|kottha) (?:bank account|upi id)\b",
    ),
    rule(
        "credential_request",
        "Sensitive information request",
        "Sharing credentials can give another person access. Keep them private.",
        "high",
        rf"\b(?:(?:share|send|forward|tell|provide|disclose|give|reply with|confirm)\s+"
        rf"(?:(?:me|us|your|the|this|my|six[- ]digit|6[- ]digit)\s+){{0,5}}{CREDENTIAL})\b",
        r"(?:ओटीपी|ओ टी पी|OTP|पासवर्ड|पिन)\s*(?:भेजो|भेजें|बताओ|बताएं)",
        r"(?:ఓటీపీ|పాస్‌వర్డ్|పాస్వర్డ్|పిన్|OTP)\s*(?:చెప్పండి|పంపండి|చెప్పు)",
        r"\botp batao\b",
        r"\botp cheppu\b",
    ),
)


def rule_findings(text):
    blocked = tuple(match.span() for match in URL.finditer(text))
    findings = []
    context_suppressed = False
    for definition in RULES:
        candidates = sorted(
            (match.start(), language, match)
            for language, pattern in definition.patterns
            for match in pattern.finditer(text)
        )
        for start, language, match in candidates:
            if any(begin <= start < end for begin, end in blocked):
                continue
            before = text[max(0, start - 80) : start].casefold()
            after = text[match.end() : match.end() + 55].casefold()
            negative_suffix = definition.code == "credential_request" and re.match(
                r"\s*(?:मत|नहीं|వద్దు|చెప్పవద్దు|పంపవద్దు)\b",
                after,
            )
            quoted_context = QUOTED.search(before) or re.search(
                r"(?i)(?:for example|scammer wrote|scam message says|training example)\s*[:'’\"“ ]",
                before,
            )
            if WARNING.search(before) or quoted_context or negative_suffix:
                context_suppressed = True
                continue
            findings.append(
                {
                    "code": definition.code,
                    "category": definition.code,
                    "title": definition.title,
                    "reason": definition.reason,
                    "severity": definition.severity,
                    "source": "rules",
                    "language": language,
                    "evidence": PRIVATE.sub("[redacted]", match[0]),
                    "start": start,
                    "end": match.end(),
                    "ruleVersion": RULE_VERSION,
                }
            )
            break
    return findings, context_suppressed


def extract_amounts(text, financial):
    amounts = {}
    ambiguous = False
    if not financial:
        return [], False
    for match in AMOUNT.finditer(URL.sub(lambda link: " " * len(link[0]), text)):
        currency, number, scale = match.groups()
        if not currency and not scale:
            continue
        if re.search(
            r"(?i)\b(?:otp|pin|cvv|code)\s*(?:is|:|=)?\s*$",
            text[max(0, match.start() - 18) : match.start()],
        ):
            continue
        if not GROUPED.fullmatch(number.partition(".")[0]):
            ambiguous = True
            continue
        minor = int(
            Decimal(number.replace(",", "")) * SCALES.get((scale or "").casefold(), 1) * 100
        )
        if 0 < minor <= 10**14:
            amounts.setdefault(
                minor, {"currency": "INR", "amountMinor": minor, "evidence": match[0].strip()}
            )
        else:
            ambiguous = True
        if len(amounts) >= 10:
            return list(amounts.values()), True
    return list(amounts.values()), ambiguous or len(amounts) > 1


def check_links(text):
    links = []
    for index, match in enumerate(URL.finditer(text), start=1):
        if index > 24:
            return links, True
        url = match[0].rstrip(".,!?)];")
        characteristics = []
        try:
            parsed = urlsplit(f"https://{url}" if url.lower().startswith("www.") else url)
            host = (parsed.hostname or "").rstrip(".").lower()
            if not host or any(char.isspace() for char in host):
                raise ValueError("Invalid host.")
            _ = (
                parsed.port
            )  # Validates malformed and out-of-range ports without resolving the host.
            if parsed.username is not None or parsed.password is not None:
                characteristics.append("embedded_user_info")
            try:
                ip_address(host)
            except ValueError:
                if not all(
                    label and label[0] != "-" and label[-1] != "-" for label in host.split(".")
                ):
                    characteristics.append("malformed_host")
                if len(host.split(".")) >= 5:
                    characteristics.append("many_domain_labels")
                if any(label.startswith("xn--") for label in host.split(".")) or not host.isascii():
                    characteristics.append("internationalized_domain")
                if re.search(r"(?:secure-login|account-verify|bank-update|verify-account)", host):
                    characteristics.append("security_terms_in_domain")
            else:
                characteristics.append("ip_address_host")
            if host in SHORTENERS:
                characteristics.append("shortened_link")
            if len(re.findall(r"%[a-f0-9]{2}", url, re.I)) >= 4:
                characteristics.append("heavy_encoding")
            if "\\" in url or len(url) > 512 or re.search(r"%(?![a-f0-9]{2})", url, re.I):
                characteristics.append("unusual_structure")
        except ValueError:
            characteristics.append("malformed_link")
        links.append({"index": index, "characteristics": characteristics})
    return links, False
