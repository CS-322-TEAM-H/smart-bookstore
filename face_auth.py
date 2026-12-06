
"""YOLO detection and pretrained SFace identity verification."""

from __future__ import annotations

import sys
import time

IMAGE_SIZE = 112
LOGIN_CONFIDENCE = 0.50
from pathlib import Path


class FaceAuthError(Exception):
    pass


def _dependencies():
    try:
        import cv2
        import numpy as np

    except ImportError as exc:
        raise FaceAuthError(
            "Install camera support: pip install -r requirements.txt"
        ) from exc

    return cv2, np


def _open_camera(cv2):
    backend = (
        cv2.CAP_DSHOW
        if sys.platform.startswith("win")
        else cv2.CAP_ANY
    )

    cap = cv2.VideoCapture(0, backend)

    if not cap.isOpened():
        cap.release()
        raise FaceAuthError(
            "Camera unavailable. Check camera permissions."
        )

    # Camera quality settings
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
    cap.set(cv2.CAP_PROP_FPS, 30)
    cap.set(cv2.CAP_PROP_AUTOFOCUS, 1)

    return cap


def _detector(cv2):
    """Load a YOLOv8 face-only detection checkpoint (not COCO weights)."""
    try:
        from ultralytics import YOLO
        path = Path(__file__).resolve().parent / "models" / "yolov8n-face.pt"
        if not path.is_file():
            raise FaceAuthError("Missing models/yolov8n-face.pt. Install face-trained YOLO weights first.")
        model = YOLO(str(path), task="detect")
        names = model.names
        if len(names) != 1 or str(names[0]).lower() != "face":
            raise FaceAuthError("Use a single-class face-trained YOLO model.")
        # Warm up before the timed camera scan.
        import numpy as np
        model.predict(np.zeros((640, 640, 3), dtype=np.uint8), imgsz=640, device="cpu", verbose=False)
        return model
    except FaceAuthError:
        raise
    except Exception as exc:
        raise FaceAuthError(f"YOLO initialization failed: {exc}") from exc


def _detect_faces(detector, frame):
    try:
        result = detector.predict(frame, imgsz=640, conf=0.5, device="cpu", verbose=False)[0]
        height, width = frame.shape[:2]
        faces = []
        for box in result.boxes.xyxy.cpu().tolist():
            x1, y1, x2, y2 = map(int, box)
            x1, y1 = max(0, x1), max(0, y1)
            x2, y2 = min(width, x2), min(height, y2)
            if x2-x1 >= 75 and y2-y1 >= 75:
                faces.append((x1, y1, x2-x1, y2-y1))
        return faces
    except Exception as exc:
        raise FaceAuthError(f"YOLO face detection failed: {exc}") from exc


def _sample(cv2, frame, face):
    x, y, w, h = face

    return cv2.resize(frame[y:y+h, x:x+w], (IMAGE_SIZE, IMAGE_SIZE))


def _oval_dimensions(display):
    height, width = display.shape[:2]

    center_x = width // 2
    center_y = int(height * 0.54)

    radius_x = max(1, int(height * 0.24))
    radius_y = max(1, int(height * 0.34))

    return center_x, center_y, radius_x, radius_y


def _draw_oval(cv2, display, color):
    center_x, center_y, radius_x, radius_y = (
        _oval_dimensions(display)
    )

    cv2.ellipse(
        display,
        (center_x, center_y),
        (radius_x, radius_y),
        0,
        0,
        360,
        color,
        3,
        cv2.LINE_AA
    )


def _face_guide(display, faces):

    center_x, center_y, radius_x, radius_y = (
        _oval_dimensions(display)
    )

    # Yellow: face positioning required
    color = (0, 255, 255)

    status = "Position your face inside the oval"
    ready = False

    if len(faces) == 1:

        x, y, w, h = faces[0]

        face_x = x + w // 2
        face_y = y + h // 2

        position = (
            ((face_x - center_x) / radius_x) ** 2
            + ((face_y - center_y) / radius_y) ** 2
        )

        if position > 0.25:

            status = "Center your face"

        elif w < radius_x * 1.05:

            status = "Move closer"

        elif w > radius_x * 1.85:

            status = "Move back"

        else:

            ready = True

            # Blue: ready for recognition
            color = (255, 200, 0)

            status = "Checking face..."

    elif len(faces) > 1:

        status = "Only one person at a time"

    return ready, status, color


def _display(cv2, display, window, heading, status, color):

    # Draw oval using current recognition status
    _draw_oval(cv2, display, color)

    # Dark background for readable instructions
    cv2.rectangle(
        display,
        (0, 0),
        (display.shape[1], 85),
        (0, 0, 0),
        -1
    )

    cv2.putText(
        display,
        heading,
        (12, 30),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.7,
        (255, 255, 255),
        2,
        cv2.LINE_AA
    )

    cv2.putText(
        display,
        status,
        (12, 65),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.65,
        color,
        2,
        cv2.LINE_AA
    )

    cv2.imshow(window, display)

    key = cv2.waitKey(60) & 0xFF

    if key in (ord("q"), 27):
        raise FaceAuthError("Face scan cancelled.")


def _close_camera(cv2, cap, window):

    cap.release()

    try:
        cv2.destroyWindow(window)

    except cv2.error:
        pass


def _recognizer(cv2):
    path = Path(__file__).resolve().parent / "models" / "face_recognition_sface_2021dec.onnx"
    if not path.is_file():
        raise FaceAuthError("Missing SFace model.")
    return cv2.FaceRecognizerSF_create(str(path), "")


def _embedding(cv2, np, model, frame, face):
    # Prototype: use the same YOLO crop for enrollment and verification.
    # No landmark alignment; threshold must be validated on real users.
    crop = _sample(cv2, frame, face)
    vector = np.asarray(model.feature(crop), dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vector))
    if not np.isfinite(vector).all() or norm <= 1e-8:
        raise FaceAuthError("Invalid facial features.")
    return vector / norm


def enroll(user_id, storage_folder):
    cv2, np = _dependencies()
    try:
        model = _recognizer(cv2)
        detector = _detector(cv2)
        cap = _open_camera(cv2)
        window = "Lumina - Face Enrollment"
        samples = []
        deadline = time.monotonic() + 30
        last = 0.0
        try:
            while time.monotonic() < deadline and len(samples) < 8:
                ok, frame = cap.read()
                if not ok:
                    time.sleep(.05)
                    continue
                faces = _detect_faces(detector, frame)
                ready, status, color = _face_guide(frame, faces)
                if ready and time.monotonic() - last >= .4:
                    samples.append(_embedding(cv2, np, model, frame, faces[0]))
                    last = time.monotonic()
                if ready:
                    status = f"Look at camera: {len(samples)}/8"
                _display(cv2, frame.copy(), window, "Face enrollment | Q = cancel", status, color)
        finally:
            _close_camera(cv2, cap, window)
        if len(samples) < 8:
            raise FaceAuthError("Enrollment timed out. Try again in good lighting.")
        folder = Path(storage_folder).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / f"user_{user_id}.npy"
        staging = target.with_suffix(".tmp")
        with staging.open("wb") as out:
            np.save(out, np.stack(samples), allow_pickle=False)
        staging.replace(target)
        return str(target)
    except FaceAuthError:
        raise
    except Exception as exc:
        raise FaceAuthError(f"Face enrollment failed: {exc}") from exc


def verify(profile_path):
    cv2, np = _dependencies()
    try:
        profile = Path(profile_path)
        if profile.suffix != ".npy" or not profile.is_file():
            raise FaceAuthError("Face profile unavailable. Re-enrollment required.")
        samples = np.load(profile, allow_pickle=False)
        if samples.shape != (8, 128) or not np.isfinite(samples).all():
            raise FaceAuthError("Invalid face profile. Re-enrollment required.")
        model = _recognizer(cv2)
        detector = _detector(cv2)
        # Warm up SFace before opening the timed scan.
        model.feature(np.zeros((112, 112, 3), dtype=np.uint8))
        cap = _open_camera(cv2)
        window = "Lumina - Face Recognition"
        deadline = time.monotonic() + 10
        streak = 0
        best = 0.0
        try:
            while time.monotonic() < deadline:
                ok, frame = cap.read()
                if not ok:
                    streak = 0
                    time.sleep(.05)
                    continue
                faces = _detect_faces(detector, frame)
                ready, status, color = _face_guide(frame, faces)
                if ready:
                    vector = _embedding(cv2, np, model, frame, faces[0])
                    score = float(np.median(samples @ vector))
                    best = max(best, score)
                    streak = streak + 1 if score >= LOGIN_CONFIDENCE else 0
                    status = f"Checking face: {streak}/3"
                    if streak >= 3 and time.monotonic() < deadline:
                        return True, score
                else:
                    streak = 0
                if time.monotonic() >= deadline:
                    break
                _display(cv2, frame.copy(), window, "Face verification | Q = cancel", status, color)
            return False, best
        finally:
            _close_camera(cv2, cap, window)
    except FaceAuthError:
        raise
    except Exception as exc:
        raise FaceAuthError(f"Face verification failed: {exc}") from exc
