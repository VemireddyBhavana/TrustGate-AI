# TrustGate AI security report design

The report preview presents an account-owned saved result in a white document with navy headings, emerald branding, red restrictions, amber warnings, and gray evidence gaps. Every status has a text label. The report uses TrustGate AI's shield mark and the workspace's existing action styles.

## Reusable report layers

| Layer | Responsibility |
| --- | --- |
| `frontend/src/pages/ReportPage.jsx` | Authorize through the existing private APIs, validate the requested report kind, load the saved result, and handle unavailable results before enabling export. |
| `frontend/src/services/reportPresentation.js` | Translate the saved record into report sections, user-facing terminology and a short type-prefixed reference. Preserve original codes, source references and versions for the appendix. When repeated findings share an explanation, list their distinct sources once in the readable view and retain every observation row for audit. |
| `frontend/src/components/SecurityReport.jsx` | Render the executive summary, evidence coverage, categorized findings, local policy rationale, financial details, actions, and dedicated technical appendix. Use semantic headings, tables, text statuses and native keyboard-accessible controls. |
| `frontend/src/report.css` | Style the responsive preview and named A4 portrait print page. Use 17 mm side margins, report-specific repeating headers and footers, page counts and repeating table headings. Keep rows and short finding blocks together. |

The first page shows the saved outcome, simulated amount, decision rationale, verification guidance and recommended next actions. The same date format uses India Standard Time (UTC+05:30) across preview and print. The short reference identifies the report in conversation or a filename. The appendix contains the complete identifiers for record matching.

## Evidence, privacy and export

- A label such as **Analyzed** describes processing. **Checked with no finding** requires a saved check. **Not evaluated**, **Insufficient history**, **Inconclusive** and **Unavailable** remain gaps. A non-spam SMS label supplies the classifier's context, and credential restrictions come from the saved policy. The preview never recomputes concern or simulation disposition.
- The combined report obtains the saved beneficiary name and existing masked destination hint only from the owner-protected financial result with a matching assessment ID and version, beneficiary and destination versions, amount, currency, method and purpose. If that projection is unavailable, show the minimized saved payment context.
- The printable view uses controlled findings and recommendations, with audit codes and versions retained. It omits message excerpts, raw transcripts, recordings, and full destination references. React renders dynamic values as text. Existing JSON export schemas and their stored evidence fields remain available. Treat all downloaded exports as private.
- The print action invokes the browser's native dialog. Choose **Save as PDF** for a local PDF or select a printer. The document title proposes a descriptive filename. Chrome and Edge versions with CSS paged margin boxes show repeated report headers and page numbers. Print backgrounds and page-margin support can vary by browser and printer.
- Fonts are served locally. The report uses the existing Inter Variable family and pinned Noto Sans Devanagari and Telugu subsets. The Noto fonts use SIL Open Font License 1.1, and their npm packages include license notices. Reports display saved language coverage with native script labels. The surrounding report copy is English. [Devanagari font](https://github.com/notofonts/devanagari) · [Telugu font](https://github.com/notofonts/telugu) · [Chromium print margin support](https://developer.chrome.com/blog/print-margins)

## Phase 9 verification report

The verification route loads owner-scoped `GET /verifications/{id}` data. Its event timeline is built only from retained persisted audit events, ordered by database timestamp; it does not invent intermediate states from the current status. The technical appendix records the bound request, contact, assessment, policy and simulator snapshot identifiers and versions.

Verification JSON uses an explicit allowlist of saved fields and audit events. It excludes capability values, full contact destinations, provider payloads and raw message/media content. Financial details appear only while the current simulator snapshot matches the immutable digest stored on the verification; a mismatch is labeled and the changed context is omitted. Enrollment records correctly show financial context as not applicable. PDF output is the professional, print-styled report opened through Chrome's native **Print / Save as PDF** action; the application does not claim to generate a binary PDF itself.

Demo transport is synthetic only. A configured Resend route is labeled **configured, not tested** until provider evidence exists. Resend acceptance, signed delivery events, recipient-mail-server acceptance, mailbox arrival, contact channel possession and identity verification are separate outcomes.

## Phase 7 extension

After Phase 7 supplies authorized, versioned video results, map the saved video evidence into the shared coverage, findings and appendix sections. Reuse the same report shell and pagination. Add only approved, minimized visual and transcript-derived evidence fields. Keep raw media and experimental authenticity claims outside report summaries. The current reports show recorded unavailable video evidence from the combined assessment. [Video integration contract](PHASE_7_INTEGRATION_CONTRACT.md)
