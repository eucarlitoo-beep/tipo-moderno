"""Safe handling for user-uploaded files."""

from fastapi import HTTPException, UploadFile

MAX_FILE_BYTES = 8 * 1024 * 1024

_RASTER_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)


def safe_content_type(data: bytes, declared_type: str = "") -> str:
    """Trust only recognizable, passive raster formats for inline previews."""
    for signature, media_type in _RASTER_SIGNATURES:
        if data.startswith(signature):
            return media_type
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"\x1a\x45\xdf\xa3"):
        return "video/webm" if declared_type == "video/webm" else "audio/webm"
    if data.startswith(b"OggS"):
        return "audio/ogg"
    if data.startswith(b"ID3") or (len(data) > 1 and data[0] == 0xFF and (data[1] & 0xE0) == 0xE0):
        return "audio/mpeg"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "audio/wav"
    return "application/octet-stream"


async def read_limited_upload(file: UploadFile) -> bytes:
    """Read at most the upload limit plus one byte before rejecting oversized data."""
    data = await file.read(MAX_FILE_BYTES + 1)
    if len(data) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="Arquivo maior que 8 MB")
    return data
