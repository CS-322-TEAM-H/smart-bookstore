"""Local image matching for Lumina's book covers and internal illustrations.

This is a *catalog image matcher*, not an internet-wide book identifier.
An authorized superuser must first associate cover/figure images with books.
OpenCV (already required for face login) powers visual feature matching.
"""
from __future__ import annotations

import base64
from pathlib import Path

import cv2
import numpy as np

ALLOWED_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp"}
MAX_FILE_BYTES = 15 * 1024 * 1024
MAX_PIXELS = 32_000_000


def read_image(path: str | Path) -> np.ndarray:
    """Safely open a local image, including Windows paths containing Unicode."""
    path = Path(path)
    if path.suffix.lower() not in ALLOWED_SUFFIXES:
        raise ValueError("Choose a JPG, PNG or WebP image.")
    if not path.is_file():
        raise ValueError("Image file was not found.")
    if not 0 < path.stat().st_size <= MAX_FILE_BYTES:
        raise ValueError("Image must be nonempty and no larger than 15 MB.")
    try:
        encoded = np.fromfile(str(path), dtype=np.uint8)
        image = cv2.imdecode(encoded, cv2.IMREAD_COLOR)
    except (OSError, cv2.error, ValueError) as exc:
        raise ValueError("Unable to read the selected image.") from exc
    if image is None or len(image.shape) != 3:
        raise ValueError("This file is not a supported image.")
    h, w = image.shape[:2]
    if min(h, w) < 32 or h * w > MAX_PIXELS:
        raise ValueError("The image is too small or has too many pixels.")
    return image


def _shrink(image: np.ndarray, maximum: int) -> np.ndarray:
    height, width = image.shape[:2]
    if max(width, height) <= maximum:
        return image
    scale = maximum / max(width, height)
    return cv2.resize(image, (max(1, round(width * scale)), max(1, round(height * scale))),
                      interpolation=cv2.INTER_AREA)


def save_catalog_image(source: str | Path, destination: str | Path) -> None:
    """Normalize uploaded images to PNG and strip EXIF before storing."""
    image = _shrink(read_image(source), 1800)
    success, encoded = cv2.imencode(".png", image, [cv2.IMWRITE_PNG_COMPRESSION, 5])
    if not success:
        raise ValueError("The selected image could not be saved.")
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(encoded.tobytes())


def preview_png_base64(path: str | Path, width: int = 250, height: int = 190) -> str:
    """Return image data Tkinter PhotoImage can display (JPG included)."""
    image = read_image(path)
    factor = min(width / image.shape[1], height / image.shape[0], 1.0)
    if factor < 1:
        image = cv2.resize(image, (max(1, round(image.shape[1] * factor)),
                                   max(1, round(image.shape[0] * factor))),
                           interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("Cannot display this image.")
    return base64.b64encode(encoded.tobytes()).decode("ascii")


def _phash(image: np.ndarray) -> np.ndarray:
    small = cv2.cvtColor(cv2.resize(image, (32, 32), interpolation=cv2.INTER_AREA),
                         cv2.COLOR_BGR2GRAY)
    dct = cv2.dct(np.float32(small))[:8, :8].flatten()[1:]
    return dct > np.median(dct)


def _colors(image: np.ndarray) -> np.ndarray:
    hsv = cv2.cvtColor(_shrink(image, 400), cv2.COLOR_BGR2HSV)
    hist = cv2.calcHist([hsv], [0, 1], None, [12, 8], [0, 180, 0, 256]).flatten()
    total = float(hist.sum())
    return hist / total if total else hist


def _visual_correlation(a: np.ndarray, b: np.ndarray, mask: np.ndarray | None = None) -> float:
    """Compare image structure after normalizing size; prevents false positives
    from covers that use a similar layout but have different pictures/text.
    """
    aa = cv2.cvtColor(cv2.resize(a, (160, 160)), cv2.COLOR_BGR2GRAY).astype(np.float32)
    bb = cv2.cvtColor(cv2.resize(b, (160, 160)), cv2.COLOR_BGR2GRAY).astype(np.float32)
    if mask is not None:
        selected = cv2.resize(mask, (160, 160), interpolation=cv2.INTER_NEAREST) > 0
        if int(selected.sum()) < 160 * 160 * 0.18:
            return 0.0
        aa, bb = aa[selected], bb[selected]
    else:
        aa, bb = aa.ravel(), bb.ravel()
    aa -= aa.mean()
    bb -= bb.mean()
    denom = float(np.linalg.norm(aa) * np.linalg.norm(bb))
    return float(np.dot(aa, bb) / denom) if denom > 1e-8 else 0.0


def _orb_inliers(a: np.ndarray, b: np.ndarray) -> tuple[int, float, float]:
    """RANSAC helps recognize photos/crops of an uploaded cover or illustration."""
    a, b = _shrink(a, 1100), _shrink(b, 1100)
    detector = cv2.ORB_create(nfeatures=900)
    gray_a = cv2.cvtColor(a, cv2.COLOR_BGR2GRAY)
    gray_b = cv2.cvtColor(b, cv2.COLOR_BGR2GRAY)
    points_a, descriptors_a = detector.detectAndCompute(gray_a, None)
    points_b, descriptors_b = detector.detectAndCompute(gray_b, None)
    if descriptors_a is None or descriptors_b is None or len(points_a) < 12 or len(points_b) < 12:
        return (0, 0.0, 0.0)
    matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=False)
    pairs = matcher.knnMatch(descriptors_a, descriptors_b, k=2)
    good = [first for pair in pairs if len(pair) == 2
            for first, second in [pair] if first.distance < 0.72 * second.distance]
    if len(good) < 12:
        return (0, 0.0, 0.0)
    source = np.float32([points_a[m.queryIdx].pt for m in good]).reshape(-1, 1, 2)
    target = np.float32([points_b[m.trainIdx].pt for m in good]).reshape(-1, 1, 2)
    try:
        homography, mask = cv2.findHomography(source, target, cv2.RANSAC, 5.0)
    except cv2.error:
        return (0, 0.0, 0.0)
    if mask is None or homography is None:
        return (0, 0.0, 0.0)
    count = int(mask.sum())
    # Reproject the query and verify that actual visual content agrees, not
    # just frame/text positions (which might look alike on unrelated covers).
    shape = (b.shape[1], b.shape[0])
    warped = cv2.warpPerspective(a, homography, shape)
    overlap = cv2.warpPerspective(np.full(a.shape[:2], 255, dtype=np.uint8),
                                 homography, shape, flags=cv2.INTER_NEAREST)
    correlation = _visual_correlation(warped, b, overlap)
    return (count, count / len(good), correlation)


def compare_images(query: np.ndarray, candidate: np.ndarray) -> int | None:
    """Return a similarity score for a credible visual match; None otherwise.

    Scores are *relative visual similarity*, not statistical probabilities.
    A conservative perceptual-hash/color check handles resizes/JPEGs, while
    ORB homography matching handles some perspective or cropped photos.
    """
    distance = int(np.count_nonzero(_phash(query) != _phash(candidate)))
    colors = float(np.minimum(_colors(query), _colors(candidate)).sum())
    direct_correlation = _visual_correlation(query, candidate)
    if distance <= 5 and colors >= 0.52 and direct_correlation >= 0.72:
        return max(75, min(100, round(100 - distance * 3 - (1 - colors) * 12)))
    if distance <= 10 and colors >= 0.78 and direct_correlation >= 0.82:
        return max(70, min(91, round(94 - distance * 2 - (1 - colors) * 10)))
    inliers, ratio, reprojected_correlation = _orb_inliers(query, candidate)
    if inliers >= 10 and ratio >= 0.50 and reprojected_correlation >= 0.55:
        return min(96, 72 + min(19, inliers // 2) + round(ratio * 5))
    return None
