"""Détection visuelle des visages (sans identification biométrique)."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError


class FaceDetectionError(ValueError):
    """L'image n'a pas pu être interprétée ou le classificateur est indisponible."""


def detect_faces(image_bytes: bytes) -> tuple[Image.Image, int, list[tuple[int, int, int, int]]]:
    """Détecte les visages avec Haar Cascade et renvoie l'image annotée en mémoire."""
    if not image_bytes:
        raise FaceDetectionError("L'image reçue est vide.")
    try:
        with Image.open(BytesIO(image_bytes)) as source:
            rgb_image = source.convert("RGB")
    except (UnidentifiedImageError, OSError) as exc:
        raise FaceDetectionError("Le fichier transmis n'est pas une image valide.") from exc

    rgb = np.asarray(rgb_image)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    cascade_path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
    classifier = cv2.CascadeClassifier(str(cascade_path))
    if classifier.empty():
        raise FaceDetectionError("Le classificateur Haar Cascade n'a pas pu être chargé.")

    rectangles = classifier.detectMultiScale(
        gray, scaleFactor=1.1, minNeighbors=5, minSize=(30, 30)
    )
    boxes = [(int(x), int(y), int(width), int(height)) for x, y, width, height in rectangles]
    annotated = rgb.copy()
    for x, y, width, height in boxes:
        cv2.rectangle(annotated, (x, y), (x + width, y + height), (17, 184, 166), 3)
    return Image.fromarray(annotated), len(boxes), boxes
