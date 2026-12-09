"""Private local inference subprocess. Inputs are server-produced PCM, never uploads."""

import json
import sys
import time

import numpy as np
from faster_whisper import WhisperModel


def main():
    model_path, pcm_path, hint = sys.argv[1:]
    start = time.perf_counter()
    model = WhisperModel(
        model_path,
        device="cpu",
        compute_type="int8",
        cpu_threads=2,
        num_workers=1,
        local_files_only=True,
    )
    pcm = np.fromfile(pcm_path, dtype="<i2").astype(np.float32) / 32768
    peak = float(np.max(np.abs(pcm)))
    if peak and float(np.mean(pcm**2)) < 0.000316:
        pcm *= min(32.0, 0.8 / peak)
    segments, info = model.transcribe(
        pcm,
        task="transcribe",
        language=None if hint == "auto" else hint,
        beam_size=3,
        temperature=0.0,
        condition_on_previous_text=False,
        vad_filter=True,
        max_new_tokens=128,
    )
    output = []
    remaining = 8000
    uncertain_segments = False
    for segment in segments:
        text = segment.text.strip()[:remaining]
        if text:
            output.append(
                {
                    "startSeconds": segment.start,
                    "endSeconds": segment.end,
                    "text": text,
                }
            )
            uncertain_segments |= segment.avg_logprob < -1.0 or segment.compression_ratio > 2.4
            remaining -= len(text) + 1
        if remaining <= 0 or len(output) >= 100:
            break
    print(
        json.dumps(
            {
                "segments": output,
                "language": info.language,
                "languageScore": info.language_probability if hint == "auto" else None,
                "uncertainSegments": uncertain_segments,
                "inferenceMilliseconds": round((time.perf_counter() - start) * 1000),
            },
            ensure_ascii=True,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    main()
