# Scam detection guide

Use `/scan` after signing in. Paste a suspicious message, choose its source, and submit it. TrustGate AI reports the trained English SMS spam classification, explainable rule findings, and coverage limitations. `/incidents` shows the records created by real submissions to your account. A new account starts with an empty history.

| Concept | What it means in TrustGate AI |
| --- | --- |
| Artificial intelligence | The broad area of computer systems that perform tasks such as interpreting text or recognizing patterns. TrustGate AI uses a small learned classifier and explicit rules. |
| Machine learning | Learning a statistical pattern from examples. The spam classifier learns associations between message text and SMS spam labels. |
| Natural language processing | Preparing and analyzing language with software. Here it includes Unicode normalization, script and phrase checks, numeric extraction and text features. |
| Supervised learning | Training with known example labels. Each UCI SMS has the `spam` or `ham` label supplied by its dataset. |
| Training dataset | The examples used to fit the model. This project uses a licensed historical English SMS corpus. Submitted app messages stay outside training. |
| Feature and label | A feature is evidence the model can count, such as a word or a short character sequence. A label is the class used for training. Ham means ordinary SMS in the corpus. |
| Preprocessing | Validating rows, normalizing Unicode and spacing, masking likely private text and URLs, and grouping repeated templates before training. |
| TF-IDF | A number that weighs a word or character fragment by how useful it is across messages. Common fragments receive less weight than distinctive fragments. |
| Logistic Regression | A statistical model that combines feature weights into a classification score. The selected version uses both words and character fragments. |
| Complement Naive Bayes | A lightweight classifier that learns from feature counts in other classes. We compared it against Logistic Regression on the same validation data. |
| Inference | Using weights learned during training to predict on new text. The API loads verified model data and runs local inference for supported English input. |
| Train, validation, and test splits | Train fits the model, validation chooses among candidates, and the held-out test measures the chosen model on separate groups. |
| Overfitting | Learning quirks of the training examples that fail to transfer. Repeated spam templates make this especially easy. |
| Data leakage | Letting information from validation or test examples influence training. TrustGate AI separates duplicate groups before splitting and fits vectorizers only on training text. |
| Accuracy | All correct predictions divided by all evaluated messages. Both legitimate and spam predictions contribute. |
| Precision | Of the messages predicted as spam, the fraction actually labeled spam. |
| Recall | Of the messages labeled spam, the fraction the model found. |
| F1 | A score that balances precision and recall. Validation spam F1 selects the candidate in this phase. |
| Confusion matrix | The four counts for correct and incorrect predictions by label. Rows are actual ham then spam. Columns are predicted ham then spam. |
| False positive | A legitimate message flagged as spam. The user still gets evidence and can check the source. |
| False negative | A spam message the model misses. Explainable rules can still surface independent cues, and a quiet result never verifies a sender. |
| Social engineering | Pressing people to act through fear, urgency, secrecy, authority, or trust. The rule engine describes the wording it detected. |
| Phishing and smishing | A deceptive request for access or information, with smishing occurring over SMS. Offline links and credential wording give limited evidence about these threats. |
| Impersonation | Claiming to be a trusted person or organization. A message can claim an identity, and independent contact is the way to verify it. |
| Credential theft | Trying to obtain secrets such as OTPs or passwords. The scanner flags disclosure requests, omits values from stored excerpts, and recognizes common safety warnings. |
| Explainable rules | Versioned text patterns with a reason and a bounded evidence excerpt. They complement the learned spam output. |
| Multilingual limitations | English SMS has held-out measurements. Hindi and Telugu use selected native-script and Romanized rules, with no native-speaker review yet. Mixed, unsupported, and uncertain inputs can still get matching rules and offline link checks. |

## Training pipeline

```mermaid
flowchart LR
    Data[Licensed English SMS corpus] --> Prep[Validate redact and normalize]
    Prep --> Groups[Deduplicate and group similar templates]
    Groups --> Split[Seeded stratified group split]
    Split --> Train[Fit three training-only candidates]
    Train --> Valid[Select by validation spam F1]
    Valid --> Export[Export checked JSON parameters]
    Export --> Test[Measure held-out SMS predictions]
```

## Message analysis

```mermaid
flowchart TD
    Paste[Authenticated message submission] --> Bounded[Validate and normalize within limits]
    Bounded --> Language[Check language evidence]
    Language --> Model[Run supported model or report unavailable]
    Language --> Rules[Check wording, amounts and links offline]
    Rules --> Result[Build evidence and recommendations]
    Model --> Result
    Result --> Save[Persist minimal results]
```

## Incident persistence

```mermaid
sequenceDiagram
    participant Browser
    participant API as FastAPI
    participant DB as MongoDB
    Browser->>API: Submit message with session and CSRF
    API->>API: Analyze message and discard free-form text
    API->>DB: Transaction stores incident, result and audit
    alt Transaction committed
        API-->>Browser: Return saved incident and result
        Browser->>API: Request owner incident history
        API->>DB: Query saved records scoped to owner
        API-->>Browser: Record page or empty history
    else Transaction failed
        API-->>Browser: Safe service error
    end
```

## What the measurements cover

The selected word-and-character TF-IDF Logistic Regression scored **98.83% accuracy**, **99.13% spam precision**, **91.20% spam recall**, and **0.950 spam F1** on 1,029 held-out UCI SMS messages. The matrix was `[[903, 1], [11, 114]]`. Nine of the eleven missed spam messages were longer than 60 characters. These metrics apply to the historical SMS labels. The browser challenge uses clearly labeled synthetic inputs to check functionality. [Evaluation data](scam-evaluation.json) · [Browser challenge results](scam-smoke-results.json) · [UCI corpus](https://archive.ics.uci.edu/dataset/228/sms%2Bspam%2Bcollection)

The local-browser regression fixture `Urgent: I need ₹50,000 sent to my new payment account right now.` checks separate urgency, payment-intent, amount, and claimed-new-destination findings. It is one synthetic rule case, not an accuracy claim, sender verification, or financial authorization.
