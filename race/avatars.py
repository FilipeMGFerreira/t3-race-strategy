from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageOps

AVATAR_FORMATS = {"PNG", "JPEG", "WEBP", "GIF"}
AVATAR_LIMIT = 1_500_000


def prepare_avatar(uploaded):
    if uploaded.size > AVATAR_LIMIT:
        raise ValueError("size")
    Image.MAX_IMAGE_PIXELS = 4_000_000
    try:
        uploaded.seek(0)
        probe = Image.open(uploaded)
        image_format = probe.format
        probe.verify()
        uploaded.seek(0)
        image = ImageOps.exif_transpose(Image.open(uploaded))
        image.load()
    except Exception as error:
        raise ValueError("format") from error
    if image_format not in AVATAR_FORMATS:
        raise ValueError("format")
    image.thumbnail((256, 256))
    if image.mode == "P":
        image = image.convert("RGBA")
    elif image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGB")
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return ContentFile(buffer.getvalue(), name="avatar.png")
