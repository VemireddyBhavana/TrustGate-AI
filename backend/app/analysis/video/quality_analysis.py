from __future__ import annotations

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None


def analyze_quality(frames: list[dict], face_result: dict) -> dict:
    if cv2 is None or not frames:
        return {
            "coverage": "unavailable",
            "brightness": None,
            "blurScore": None,
            "sampledFrameCount": len(frames),
            "faceCoverageRatio": face_result["faceCoverageRatio"],
            "findings": ["No usable frame measurements are available."],
        }

    brightness = []
    blur = []
    for frame in frames:
        gray = cv2.cvtColor(frame["image"], cv2.COLOR_BGR2GRAY)
        brightness.append(float(gray.mean()))
        blur.append(float(cv2.Laplacian(gray, cv2.CV_64F).var()))

    average_brightness = round(sum(brightness) / len(brightness), 2)
    average_blur = round(sum(blur) / len(blur), 2)
    findings = []
    if average_brightness < 45:
        findings.append("The sampled frames are very dark.")
    elif average_brightness > 220:
        findings.append("The sampled frames are very bright.")
    if average_blur < 80:
        findings.append("The sampled frames have low sharpness.")

    coverage = "limited"
    if face_result["faceCoverageRatio"] >= 0.5 and average_blur >= 80:
        coverage = "usable"

    return {
        "coverage": coverage,
        "brightness": average_brightness,
        "blurScore": average_blur,
        "sampledFrameCount": len(frames),
        "faceCoverageRatio": face_result["faceCoverageRatio"],
        "findings": findings,
    }
