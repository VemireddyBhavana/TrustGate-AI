"""Evaluate a local, licensed FLEURS test subset with labeled reference transcripts."""

import argparse
import json
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.analysis.scanner import Scanner  # noqa: E402
from app.core.config import Settings  # noqa: E402
from app.schemas.audio import AnalysisOptions  # noqa: E402
from app.services.audio_analysis import AudioAnalyzer  # noqa: E402


def edit_distance(reference, hypothesis):
    row = list(range(len(hypothesis) + 1))
    for index, expected in enumerate(reference, start=1):
        new = [index]
        for column, actual in enumerate(hypothesis, start=1):
            new.append(min(new[-1] + 1, row[column] + 1, row[column - 1] + (expected != actual)))
        row = new
    return row[-1]


def normalized_tokens(text):
    normalized = unicodedata.normalize("NFC", text.casefold())
    return "".join(
        " " if unicodedata.category(char).startswith(("P", "S")) else char for char in normalized
    ).split()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--variant", choices=("base", "small"), default="small")
    args = parser.parse_args()
    root = args.manifest.resolve().parent
    rows = json.loads(args.manifest.read_text(encoding="utf-8-sig"))
    config = Settings(
        enable_audio_analysis=True, audio_scratch_path=root, audio_speech_variant=args.variant
    )
    analyzer = AudioAnalyzer(config, Scanner(config.scam_model_path))
    if analyzer.speech is None or analyzer.speech.reason:
        raise SystemExit("The verified local speech model is required for evaluation.")
    cases, summary = [], {}
    for row in rows:
        expected_lang = row["locale"].split("_")[0]
        reference = normalized_tokens(row["reference"])
        ref_chars = "".join(reference)
        path = root / f"{row['case']}.wav"
        started = time.perf_counter()
        result = analyzer.analyze_audio_file(path, AnalysisOptions())
        elapsed = time.perf_counter() - started
        speech = result.transcription
        hypothesis = normalized_tokens(speech.transcript or "")
        words = edit_distance(reference, hypothesis)
        chars = edit_distance(ref_chars, "".join(hypothesis))
        timing = round(elapsed * 1000)
        raw = summary.setdefault(expected_lang, Counter())
        raw.update(
            clips=1,
            wordEdits=words,
            referenceWords=len(reference),
            characterEdits=chars,
            referenceCharacters=len(ref_chars),
            autoLanguageMatches=int(speech.language == expected_lang),
            availableTranscripts=int(speech.status == "available"),
            elapsedMilliseconds=timing,
        )
        cases.append(
            {
                **{key: value for key, value in row.items() if key != "reference"},
                "transcript": speech.transcript,
                "detectedLanguage": speech.language,
                "languageScore": speech.languageScore,
                "status": speech.status,
                "wordEdits": words,
                "referenceWords": len(reference),
                "characterEdits": chars,
                "referenceCharacters": len(ref_chars),
                "durationSeconds": result.metadata.durationSeconds,
                "inferenceMilliseconds": speech.inferenceMilliseconds,
                "pipelineMilliseconds": timing,
                "realTimeFactor": round(elapsed / result.metadata.durationSeconds, 3),
            }
        )
    for counter in summary.values():
        counter["wordErrorRate"] = round(counter["wordEdits"] / counter["referenceWords"], 4)
        counter["characterErrorRate"] = round(
            counter["characterEdits"] / counter["referenceCharacters"], 4
        )
    report = {
        "dataset": "Google FLEURS",
        "source": "https://huggingface.co/datasets/google/fleurs",
        "license": "CC BY 4.0",
        "revision": "70bb2e84b976b7e960aa89f1c648e09c59f894dd",
        "split": "test",
        "selection": "First three eligible WAV files in each original test archive.",
        "languageSetting": "auto",
        **analyzer.speech.metadata,
        "limits": [
            "Small convenience subset. Speaker IDs and training overlap were not established.",
            "Error rates use punctuation-free normalized words and Unicode code points.",
            "This evaluation measures transcription of read speech, not scam detection.",
        ],
        "summary": summary,
        "cases": cases,
    }
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
