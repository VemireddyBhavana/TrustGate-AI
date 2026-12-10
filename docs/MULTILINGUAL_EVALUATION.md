# TrustGate AI multilingual evaluation

**Scope:** evidence available in the local Phase 1–6 prototype as of 2026-12-09. These measurements do not establish real-world fraud-detection performance.

## Current language support

| Component | English | Hindi | Telugu |
| --- | --- | --- | --- |
| SMS spam classifier | Local inference with a held-out English SMS evaluation. | Not supported by the trained classifier. | Not supported by the trained classifier. |
| Message rules | English cues and financial-intent rules. | Selected native-script and Romanized cues; no native-speaker review or measured precision/recall. | Selected native-script and Romanized cues; no native-speaker review or measured precision/recall. |
| Audio transcription | Local Faster Whisper inference; this checkout's live English WAV smoke test completed. | Local inference available, but the small evaluation showed substantial wording errors. | Language identification occurred in the evaluation, but no transcript was available for the three evaluated clips. |
| AI Security Assistant | Local rule-based fallback is in English. | Gemini explanation quality not verified. | Gemini explanation quality not verified. |

The app must not treat a language hint, classifier label, matching rule or speech transcript as proof of identity or payment legitimacy. Review the original message or recording and verify unexpected requests through a channel already trusted.

## Audio transcription sample

The 2026-12-09 repeat evaluation with the same local fixture manifest reproduced the word and character error counts below. The ignored result is `.local/phase-1-6-speech-recheck.json`. The follow-up browser run used a separate synthetic emergency recording. [Google FLEURS dataset and license](https://huggingface.co/datasets/google/fleurs)

The measured subset uses the first three eligible test WAVs per language from Google FLEURS, CC BY 4.0. The sample is too small to establish production accuracy, and speaker independence or training overlap was not established. Word error rate (WER) and character error rate (CER) measure transcription differences against the provided read-speech references; they do **not** measure scam detection.

| Language | Clips | WER | CER | Auto-language matches | Available transcripts |
| --- | ---: | ---: | ---: | ---: | ---: |
| English | 3 | 9.59% | 3.10% | 3/3 | 3/3 |
| Hindi | 3 | 66.13% | 37.85% | 3/3 | 3/3 |
| Telugu | 3 | 100.00% | 85.21% | 3/3 | 0/3 |

The selected runtime model was `Systran/faster-whisper-small`. Hindi transcripts included material wording errors. Telugu outputs remained unusable despite automatic language matches. The UI can withhold or limit transcript-derived findings, but available output still requires comparison with the original recording.

The later browser smoke test used a single English Windows SAPI-generated WAV. Local inference completed and a synthetic OTP request was flagged, with the transcript withheld. This is a functional path check only; it is not included in the FLEURS metrics and is not an evaluation of voice cloning or fraud prevalence.

## Text and message limitations

The trained spam model is English-only. Its held-out evaluation is on the historical UCI SMS corpus and is documented in [scam-evaluation.json](scam-evaluation.json) and the [scam detection guide](SCAM_DETECTION_GUIDE.md). Its reported metrics apply to SMS spam labels, not financial fraud, impersonation, or Hindi/Telugu messages.

Hindi and Telugu text analysis relies on selected deterministic wording cues, not a trained or measured per-language classifier. No native-speaker review, held-out multilingual scam set, or per-language precision, recall, F1, false-positive or false-negative rate is available. Mixed-language, transliterated, dialectal and misspelled inputs can be missed.

## Synthetic-voice model candidate review

The public Hugging Face model `MelodyMachine/Deepfake-audio-detection-V2` was inspected as a candidate, but it was not downloaded, configured, or run. The Hub metadata labels it Apache-2.0 and identifies a Wav2Vec2 sequence classifier with 94.6 million float32 parameters. Its checkpoint is 378,302,360 bytes at revision `de3cde5a29c449bb5268814e421b46bf6ebdcd72`; the Hub metadata reports SHA-256 `997d9ce59e63151d5e444a6fa7c863986d0e56d515f67321bd705ac3b01bc38c`.

The model card describes its training data only as a generic `audiofolder` dataset, says more information is needed for intended use and training data, and reports a self-reported 99.73% accuracy result that is not independently verified. No CPU benchmark, artifact download/integrity check on this machine, or evaluation against authorized genuine and synthetic recordings was performed. The large float32 checkpoint and missing dataset provenance are insufficient evidence to enable it. Keep synthetic-voice detection explicitly unavailable; do not interpret a score from this candidate as proof that a voice is genuine or fake.

Sources: [model card](https://huggingface.co/MelodyMachine/Deepfake-audio-detection-V2) · [Hub metadata and file hashes](https://huggingface.co/api/models/MelodyMachine/Deepfake-audio-detection-V2?blobs=true).

## Next evaluation gate

Before making language performance claims or depending on these results:

1. Use authorized, consented data with documented provenance and reviewer-approved labels.
2. Keep speakers, templates and near-duplicate messages disjoint between development and held-out sets.
3. Measure native-script, transliterated and mixed-language cases separately for each language and modality.
4. Report sample counts, available-analysis coverage, precision, recall, false positives, false negatives, transcription WER/CER, uncertainty and error examples.
5. Have fluent reviewers assess policy-critical phrases, including amounts, secrecy, threats, credential requests and benign lookalikes.
6. Keep unsupported, unavailable and inconclusive outcomes explicit; do not route an unvalidated model into financial decisions.

## Evidence

- [Audio evaluation manifest and per-clip results](audio-transcription-evaluation.json)
- [Phase 6 model comparison and limitations](PHASE_6_PROGRESS.md#actual-speech-model-comparison)
- [Text-model evaluation](scam-evaluation.json)
- [Scam detection rules and held-out SMS limitations](SCAM_DETECTION_GUIDE.md)
- [Current local verification report](PHASE_1_TO_6_FINAL_REPORT.md)
