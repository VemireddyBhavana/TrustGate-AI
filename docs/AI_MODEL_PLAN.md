# AI and evaluation plan

## Phase 5 deterministic financial analysis

The financial evaluator consumes saved Phase 4 wording indicators, amount extraction and model status. It combines those observations with reviewed INR and owner-scoped simulator activity. A model label, including ham, has no authority over credential restrictions or financial findings. The experiment remains an English SMS spam classifier. The selected Hindi, Telugu and mixed-language wording checks describe rule coverage only. No retraining, combined risk score, or real-world fraud accuracy claim is part of Phase 5. [Synthetic challenge results](financial-challenge-results.json)

## Phase 4 measured result

Used the [verified UCI SMS Spam Collection](../datasets/manifest.json) with 5,574 original rows, 4,827 ham and 747 spam. Normalization, exact deduplication, and checks for conflicting labels left 5,144 rows in 4,974 groups. Near duplicates used stateless character cosine similarity at a 0.90 cutoff. Seed 42 produced split sizes of 3,086 training, 1,029 validation, and 1,029 held-out test rows. Each group appears in one split. TF-IDF features were fitted using the training split only.

| Candidate | Validation spam F1 | Fit time on this workstation |
| --- | ---: | ---: |
| Word TF-IDF Logistic Regression | 0.9398 | 0.283 s |
| Word and character TF-IDF Logistic Regression | 0.9465 | 0.905 s |
| Word TF-IDF Complement Naive Bayes | 0.9091 | 0.194 s |

The highest validation F1 selected word and character Logistic Regression. The untouched test matrix was `[[903, 1], [11, 114]]`, with 98.83% accuracy, 99.13% spam precision, 91.20% spam recall and 0.950 spam F1. The exported JSON was 2,157,104 bytes. Median inference was 3.72 ms and p95 was 5.65 ms for 1,029 local test predictions. A separate evaluation-only run reproduced the held-out classification metrics. Timings varied across runs. [Full machine-readable evaluation](scam-evaluation.json)

The selected model identifies general English SMS spam. Hindi and Telugu have selected native and Romanized rule patterns. Supported dialects, classifier transfer to other message sources, and financial scam accuracy were unmeasured. A clearly synthetic 14-message functional challenge exercised the application and multilingual rules. The loader validates size, checksum, format, and pinned dependency versions before rebuilding transformers and parameters from JSON. Its checksum is a local integrity check. Restrict access to the artifact and sidecar together. [Synthetic browser results](scam-smoke-results.json) · [Training commands](DEVELOPMENT_SETUP.md#train-and-evaluate-the-sms-model)

## Tasks and implementation choices

| Task | Planned approach | What it can establish |
| --- | --- | --- |
| Message and manipulation analysis | Start with curated language-aware rules, safe Unicode normalization, bounded parsing, negation and context fixtures, and explainable reasons. | Evidence of transfer or credential intent, suspicious link patterns, or social pressure in the submitted content. |
| INR extraction and beneficiary checks | Parse candidate amounts using script-aware digits and common Indian number formatting. Ask the owner to review structured payment details. Check prior owner-only simulations against the stated financial rules. | Evidence about unfamiliarity, ambiguity, and how a proposed INR amount compares to simulation history. |
| Multilingual text | English first. Add Telugu and Hindi lexicons and locally reviewed examples for each native script. Recognize selected Roman-script variants and code-switching with explicit unknown handling. | Measured results for the language and script evaluated. Language labels and model tokenization alone give no assurance. |
| Audio and video speech | Optional pretrained multilingual ASR, or automatic speech recognition, with local bounded inference. Video reuses the audio pipeline. Run transcript contents through the same text analyzer in memory. | Spoken content cues when speech is usable. Poor transcription and missing audio leave explicit evidence gaps. |
| Synthetic-media indicators | Evaluate separately. For audio, consider a published anti-spoofing baseline and waveform or spectral features. For video, bound frame sampling, use face detection for localization, and assess a research manipulation detector. | Experimental model-specific indicators. A face, voice, or model score cannot authenticate someone. |
| Explainable aggregation | Use the versioned rules in [ARCHITECTURE.md](ARCHITECTURE.md). Store signal, source, coverage and reason. Keep media indicators advisory and independent of the simulation gate in `rules-v1`. | A rule score with supporting observations and explicit unknowns. Statistical calibration and advanced aggregation are future experiments. |

Training a large multilingual text, speech, or synthetic-media model is outside the ten-day plan. A lightweight supervised text baseline using scikit-learn may be compared after the rules are validated and suitable labels exist. A Transformers encoder needs a task-specific head and labeled evaluation. Prefer local pretrained inference for speech and gated experiments.

## Resources verified at the documentation level

Phase 1 reviewed the linked publisher pages. Verify the terms for each exact revision before downloading. Review metadata and redistribution restrictions even when a source is public. No models, benchmark corpora, or weights were downloaded or run for this plan.

| Resource | Verified fact and intended use |
| --- | --- |
| UCI SMS Spam Collection | Publisher lists CC BY 4.0. Consider it an auxiliary spam baseline, with attribution and a privacy review. Its spam labels cannot stand in for fraud, intent, or Telugu/Hindi evaluation. Use synthetic or consented fixtures for project test runs. [UCI publisher entry](https://archive.ics.uci.edu/dataset/228/sms%2Bspam%2Bcollection) |
| OpenAI Whisper `tiny` or `base` | Upstream publishes multilingual variants, lists approximate GPU VRAM of ~1 GB for each variant, and publishes an MIT license. Its tokenizer lists English, Telugu and Hindi. Upstream documents variable language performance and possible invented transcription. Language availability is separate from demo readiness. [Whisper documentation](https://github.com/openai/whisper#available-models-and-languages) · [License](https://github.com/openai/whisper/blob/main/LICENSE) · [Languages](https://github.com/openai/whisper/blob/main/whisper/tokenizer.py) · [Model card](https://github.com/openai/whisper/blob/main/model-card.md) |
| Google FLEURS | Publisher card lists CC BY 4.0. Consider relevant published language configurations for an auxiliary ASR comparison after inspecting release, target configs, provenance, redistribution terms, and permitted evaluation use. Read speech differs from noisy scam recordings. [FLEURS dataset card](https://huggingface.co/datasets/google/fleurs) |
| FacebookAI XLM-RoBERTa base | Publisher lists MIT. Candidate multilingual pretrained encoder for a later task-specific comparison. It has no TrustGate fraud labels or validated project performance. [XLM-RoBERTa model card](https://huggingface.co/FacebookAI/xlm-roberta-base) |
| ASVspoof 2021 Speech Deepfake | The Zenodo record lists ODC Open Database License v1.0. Challenge baseline code includes RawNet2. Treat the database as potential research evaluation material, keep its splits, and confirm artifact-specific licenses and acquisition terms. [Zenodo dataset](https://zenodo.org/records/4835108) · [Organizers' baselines](https://github.com/asvspoof-challenge/2021) |
| FaceForensics++ | Research repository and separate dataset terms are published. Review eligibility, access and consent restrictions, and compression mismatch. No assumption of unrestricted redistribution or suitable pretrained weights. [Research repository](https://github.com/ondyari/FaceForensics) · [Dataset terms](https://kaldir.vc.in.tum.de/faceforensics_tos.pdf) |

## Candidates requiring further research

- The primary evaluation corpus is a planned suite of self-authored messages and permissioned spoken samples. Confirm native-speaker review availability, label rubric, artifacts, consent scope, and language/script balance. Store fixtures without real OTPs, bank details, or personal identifiers.
- Review an exact RawNet2 or other defensive audio baseline checkpoint and a suitable face-localization and video-classification artifact. Check checkpoint availability, licensing, provenance, supported formats, dependencies, bias and validation method. Research papers and code repos establish neither deployment-ready weights nor authorization to redistribute media.
- Confirm FLEURS configurations per target language and check sample provenance before use. Keep public dataset work separate from mandatory synthetic or consented release tests. Defer auxiliary datasets if privacy, licensing, or scope remains unclear.

## Resource budget and privacy

Keep the detector MVP CPU-only. Use a single optional decoder worker, with a proposed per-job budget of one logical core, 2 GiB memory and 120 seconds on a pilot host. Verify those budgets against actual Windows development and deployment targets before selecting a model and package versions. Upstream GPU VRAM values do not estimate CPU memory, execution time, or a host's ability to run FFmpeg and the model together. If CPU inference cannot meet the budget, keep the feature disabled. Video classification may need more memory or acceleration. Record estimates as estimates and disable any model whose prerequisites cannot be measured.

Process consenting users' input locally by default, preserve only structured and redacted evidence, and enforce deletion. Do not add voiceprints or face templates. Do not send private recordings to external inference providers or train on user submissions without separate approval and permission. Pin model artifacts and hashes, review storage format safety, and disallow arbitrary remote code execution through loader configuration.

## Evaluation design and fallback

1. Use a label guide with benign and fraudulent scenarios and separate per-signal truth labels. Separate train, tuning, and held-out sets by scenario family and template source. For media also separate speakers and source clips. Use a fixed seed and documented manifests. Hold out paraphrases and native-script variants from any tuning family.
2. For message detection, report confusion matrices, precision, recall, F1, false-positive and false-negative rates, and coverage or abstention. Assess amount parsing with exact minor-unit matches and ambiguity handling. Slice results by language, script, modality and signal type. Compare rules and any proposed learned baseline on the same frozen set. Include sample sizes and confidence intervals where practical.
3. For transcription, report word error rate and character error rate, plus recall of financial cues and exact amount transcription by language. Include noise, accents, compressed media, missing speech, and code-switching. For any synthetic-media detector report thresholded precision/recall, false-positive rates, and AUROC or equal-error rate where meaningful on a held-out, documented benchmark. Report different compression and source conditions independently if the sample permits it.
4. Aim for at least 50 benign and 50 harmful labeled cases per language as a pilot evaluation target. Report actual sample sizes and their limitations. English coverage is the mandatory release baseline. Release gates require every predefined policy-critical case to pause or block correctly under the documented inputs. Set numeric candidate-model acceptance targets in Phase 11 before running the held-out tests. No metric is a Phase 1 result or a production guarantee.
5. Review false negatives first for exposed harm, especially credential requests and urgent unfamiliar beneficiaries. Review false positives for alert fatigue and improve explanations and fixtures. Show a distinct `inconclusive`, `unavailable`, or `missing` state for failed/disabled models, poor speech, and unknown language. Offer a manually reviewed text or structured financial path. A safe answer remains available when signals are sparse, and a lack of media evidence does not authorize a simulation.

See the [test plan](TEST_PLAN.md) for release evidence.
