"""Embedded, calibrated reference imagery. Never part of CAD identity."""
import base64
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path


@dataclass(frozen=True)
class ReferenceImage:
    png_base64: str
    width_mm: float
    radial_center_mm: float = 0
    chord_center_mm: float = 0
    rotation_deg: float = 0
    opacity: float = .5
    visible: bool = True

    def __post_init__(self):
        from .model import finite
        for key, lo, hi in (("width_mm", .01, 20000), ("radial_center_mm", -20000, 20000),
                            ("chord_center_mm", -20000, 20000), ("rotation_deg", -360, 360), ("opacity", 0, 1)):
            finite(getattr(self, key), key, lo, hi)
        if type(self.visible) is not bool:
            raise ValueError("Reference visibility must be boolean.")
        if not isinstance(self.png_base64, str) or len(self.png_base64) > 6*1024*1024:
            raise ValueError("Embedded reference exceeds 6 MiB.")
        decode_reference(self.png_base64)


def decode_reference(encoded):
    from PIL import Image
    try:
        raw = base64.b64decode(encoded, validate=True)
        with Image.open(BytesIO(raw)) as source:
            if source.format != "PNG" or max(source.size) > 2048 or min(source.size) < 1:
                raise ValueError("Embedded references must be PNG images no larger than 2048 pixels per side.")
            source.load()
            return source.convert("RGBA")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise ValueError(f"Invalid embedded reference image: {exc}") from exc


def import_reference(path, width_mm, radial_center_mm=0):
    from PIL import Image, ImageOps
    path = Path(path)
    with path.open("rb") as stream:
        raw = stream.read(16*1024*1024+1)
    if len(raw) > 16*1024*1024:
        raise ValueError("Reference source exceeds 16 MiB.")
    try:
        with Image.open(BytesIO(raw)) as source:
            if source.width*source.height > 24_000_000:
                raise ValueError("Reference source exceeds 24 megapixels.")
            if source.format not in ("PNG", "JPEG", "WEBP"):
                raise ValueError("Import a PNG, JPEG or WebP reference.")
            source = ImageOps.exif_transpose(source).convert("RGBA")
            source.thumbnail((2048, 2048))
            output = BytesIO()
            source.info.clear()
            source.save(output, format="PNG")
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError(f"Could not read reference: {exc}") from exc
    return ReferenceImage(base64.b64encode(output.getvalue()).decode("ascii"), width_mm, radial_center_mm)


def overlay_bitmap(reference, pixels_per_mm):
    """Return a display bitmap with bounded memory, physical aspect and opacity."""
    from PIL import Image
    source = decode_reference(reference.png_base64)
    width = reference.width_mm*pixels_per_mm
    height = width*source.height/source.width
    if max(width, height) > 4096:
        raise ValueError("Reference is too large at this view scale; reduce its calibrated width.")
    source = source.resize((max(1, round(width)), max(1, round(height))), Image.Resampling.LANCZOS)
    source.putalpha(source.getchannel("A").point(lambda alpha: round(alpha*reference.opacity)))
    return source.rotate(reference.rotation_deg, Image.Resampling.BICUBIC, expand=True)
