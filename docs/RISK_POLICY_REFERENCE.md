# Central risk policy reference

`phase8-categorical-1` is the deterministic concern policy. `phase8-evidence-1` identifies the adapter mappings. Values are categories and rule codes. The engine produces no fraud probability or combined numeric score.

| Order | Rule | Result |
| --- | --- | --- |
| 1 | `credential_guard` | A detected credential request in any selected owned source, or an existing financial restriction, yields **Restricted**. For a financial subject, it prohibits creating a simulator request with the bound assessment. |
| 2 | `combined_warning_groups` | Pressure together with isolation, or at least two independent warning categories with financial context, payment wording or identity claims, yields **High concern**. A bound simulated request stays paused. |
| 3 | `observed_warning_group` | One warning category yields **Elevated concern**. Existing simulator rules still apply. |
| 4 | `limited_observed_warnings` | Supported wording checks or current financial context ran and reported few qualifying warnings. **Lower observed concern** is limited to those checks. |
| 5 | `insufficient_supported_checks` | The saved sources lack enough supported evidence for an observed concern category. |

The warning groups are pressure, identity, isolation, suspicious links, recipient changes or missing familiarity, amount anomalies, and repeated or unusually frequent requests. Payment wording provides context. The English SMS model provides an actual label and artifact version when available. Ham and spam do not change the authoritative category by themselves. If ham accompanies rule warnings, the interface reports classifier and rule divergence. A positive and a checked negative for the same code on different sources remain visible. Positive credentials take precedence.

The engine preserves source references and deduplicates identical observations. Several urgency rules or urgency across channels contribute one pressure category. A financial comparison and a supporting transcript repeating that comparison remain separate evidence references but contribute one amount category. A source linked by financial assessment is loaded once, including when the user also selects it. New, recently added and changed recipients count within one recipient category. Insufficient history is displayed as a gap. Lack of destination familiarity warrants review without assuming fraud.

Financial dispositions follow the existing assessment. A stale beneficiary or destination binding pauses the new decision, as do high concern or an already paused Phase 5 assessment. The simulator selects the most restrictive retained combined disposition for that exact financial assessment, checks the immutable payment binding and verifies referenced result versions in its write transaction. A new combined result cannot erase a retained restriction on the original financial assessment. Changed payment details require a newly assessed context.

Missing inputs, unavailable models, unevaluated checks, unsupported-language gaps, inconclusive findings, insufficient history, and stale evidence remain distinct. An evaluated negative check supplies only the coverage for that check. The video adapter currently returns unavailable; synthetic model output and acoustic/video quality have no weight in the policy. [Evidence contract](PHASE_8_RISK_ENGINE_DESIGN.md)
