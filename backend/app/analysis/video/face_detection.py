from __future__ import annotations

from pathlib import Path

try:
    import cv2
except ImportError:  # pragma: no cover
    cv2 = None


def load_face_detector(model_path: Path):
    if cv2 is None:
        return None, "opencv_unavailable", "OpenCV is unavailable."
    if model_path.is_file():
        try:
            detector = cv2.FaceDetectorYN.create(str(model_path), "", (320, 320), 0.9, 0.3, 5000)
            return detector, "opencv_yunet", "OpenCV YuNet face detector"
        except (AttributeError, cv2.error):
            pass
    cascade_path = getattr(cv2.data, "haarcascades", "")
    cascade_file = Path(cascade_path) / "haarcascade_frontalface_default.xml"
    if cascade_file.is_file():
        detector = cv2.CascadeClassifier(str(cascade_file))
        if not detector.empty():
            return detector, "opencv_haar", "OpenCV frontal-face Haar cascade"
    return None, "unavailable", "No compatible face detector is available."


def detect_faces(frames: list[dict], model_path: Path) -> dict:
    detector, detector_id, detector_name = load_face_detector(model_path)
    if detector is None:
        return {
            "status": "unavailable",
            "detector": {"id": detector_id, "name": detector_name, "modelAvailable": False},
            "detectedFaceCount": 0,
            "faceBoxes": [],
            "framesContainingFaces": 0,
            "faceCoverageRatio": 0.0,
            "minimumFaceSize": 40,
            "limitations": [
                "Actual face detection could not run because no compatible detector was available."
            ],
        }

    boxes = []
    cropped = []
    frame_face_count = 0
    for frame in frames:
        image = frame["image"]
        height, width = image.shape[:2]
        frame_boxes = []
        if detector_id == "opencv_yunet":
            try:
                detector.setInputSize((width, height))
                _faces = detector.detect(image)
                found = _faces[1] if _faces is not None else None
            except cv2.error:
                found = None
            if found is not None:
                for item in found:
                    x, y, box_width, box_height = [float(value) for value in item[:4]]
                    confidence = float(item[14]) if len(item) > 14 else None
                    if box_width >= 40 and box_height >= 40:
                        frame_boxes.append(
                            {
                                "x": max(0, int(x)),
                                "y": max(0, int(y)),
                                "width": int(box_width),
                                "height": int(box_height),
                                "confidence": confidence,
                            }
                        )
        else:
            gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            found = detector.detectMultiScale(
                gray,
                scaleFactor=1.1,
                minNeighbors=5,
                minSize=(40, 40),
                flags=cv2.CASCADE_SCALE_IMAGE,
            )
            for x, y, box_width, box_height in found:
                frame_boxes.append(
                    {
                        "x": int(x),
                        "y": int(y),
                        "width": int(box_width),
                        "height": int(box_height),
                        "confidence": None,
                    }
                )

        if frame_boxes:
            frame_face_count += 1
        for box in frame_boxes:
            x, y, box_width, box_height = box["x"], box["y"], box["width"], box["height"]
            crop = image[
                max(0, y) : min(height, y + box_height), max(0, x) : min(width, x + box_width)
            ]
            if crop.size:
                cropped.append(
                    {"timestampSeconds": frame["timestampSeconds"], "image": crop, **box}
                )
            boxes.append({"timestampSeconds": frame["timestampSeconds"], **box})

    extracted_count = len(frames)
    return {
        "status": "evaluated",
        "detector": {"id": detector_id, "name": detector_name, "modelAvailable": True},
        "detectedFaceCount": len(boxes),
        "faceBoxes": boxes[:100],
        "crops": cropped[:32],
        "framesContainingFaces": frame_face_count,
        "faceCoverageRatio": round(frame_face_count / extracted_count, 4)
        if extracted_count
        else 0.0,
        "minimumFaceSize": 40,
        "limitations": []
        if frame_face_count
        else ["No faces met the minimum size requirement in sampled frames."],
    }
