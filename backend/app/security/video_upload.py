from __future__ import annotations

import hashlib
import re
from pathlib import Path

from anyio import fail_after, to_thread
from fastapi import Request
from starlette.requests import ClientDisconnect

BOUNDARY = re.compile(rb"[A-Za-z0-9'()+_,./:=?-]{1,70}")
DISPOSITION = re.compile(
    rb'form-data;[ \t]*name="(file|consent)"(?:;[ \t]*filename="([A-Za-z0-9 _().+-]{1,120})")?',
    re.I,
)
FILENAME = re.compile(r"[A-Za-z0-9 _().+-]{1,120}\Z")


class VideoUploadFailure(ValueError):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code


def invalid_upload():
    return VideoUploadFailure(
        422, "video_upload_invalid", "Submit one video file and confirm consent."
    )


class VideoParts:
    def __init__(self, stream, file_limit):
        self.stream = stream
        self.file_limit = file_limit
        self.fields = {}
        self.seen = set()
        self.file_size = 0
        self.filename = None
        self.content_type = None
        self.content_digest = hashlib.sha256()
        self.complete = False
        self.part_begin()

    def part_begin(self):
        self.header_name = bytearray()
        self.header_value = bytearray()
        self.headers = {}
        self.field_body = bytearray()
        self.field = None
        self.header_bytes = 0

    def header_chunk(self, buffer, data, start, end):
        self.header_bytes += end - start
        if self.header_bytes > 2048:
            raise invalid_upload()
        buffer.extend(data[start:end])

    def header_field(self, data, start, end):
        self.header_chunk(self.header_name, data, start, end)

    def header_value_part(self, data, start, end):
        self.header_chunk(self.header_value, data, start, end)

    def header_end(self):
        key, value = bytes(self.header_name).lower(), bytes(self.header_value)
        if key in self.headers or key not in {b"content-disposition", b"content-type"}:
            raise invalid_upload()
        self.headers[key] = value
        self.header_name.clear()
        self.header_value.clear()

    def headers_finished(self):
        spec = DISPOSITION.fullmatch(self.headers.get(b"content-disposition", b""))
        if spec is None:
            raise invalid_upload()
        field, filename = spec.groups()
        if field in self.seen or field not in {b"file", b"consent"}:
            raise invalid_upload()
        self.seen.add(field)
        self.field = field
        if field == b"file":
            if not filename or filename.startswith(b".") or b".." in filename:
                raise invalid_upload()
            self.filename = filename.decode("ascii")
            media = self.headers.get(b"content-type", b"").decode("ascii", errors="ignore")
            self.content_type = media.partition(";")[0].strip().lower()
        elif filename is not None:
            raise invalid_upload()

    def part_data(self, data, start, end):
        if self.field == b"file":
            self.file_size += end - start
            if self.file_size > self.file_limit:
                raise VideoUploadFailure(
                    413, "video_too_large", "The video exceeds the 25 MB upload limit."
                )
            payload = memoryview(data)[start:end]
            self.content_digest.update(payload)
            self.stream.write(payload)
        else:
            if len(self.field_body) + end - start > 32:
                raise invalid_upload()
            self.field_body.extend(data[start:end])

    def part_end(self):
        if self.field is None:
            raise invalid_upload()
        if self.field != b"file":
            self.fields[self.field] = bytes(self.field_body)

    def end(self):
        self.complete = True


async def receive_video(
    request: Request, target: Path, file_limit: int
) -> tuple[str, str, int, str]:
    try:
        from python_multipart import MultipartParser
        from python_multipart.exceptions import MultipartParseError
        from python_multipart.multipart import parse_options_header
    except ImportError:
        raise VideoUploadFailure(
            503, "video_unavailable", "Local video upload support is missing."
        ) from None

    raw_content_type = request.headers.get("content-type", "")
    if len(raw_content_type) > 256:
        raise invalid_upload()
    media, parameters = parse_options_header(raw_content_type)
    boundary = parameters.get(b"boundary", b"")
    if media != b"multipart/form-data" or BOUNDARY.fullmatch(boundary) is None:
        raise VideoUploadFailure(415, "video_unsupported", "Use a multipart video upload.")
    limit = file_limit + 8192
    declared = request.headers.get("content-length")
    if declared is not None:
        if not declared.isascii() or not declared.isdecimal() or len(declared) > 11:
            raise invalid_upload()
        if int(declared) > limit:
            raise VideoUploadFailure(
                413, "video_too_large", "The video exceeds the 25 MB upload limit."
            )
    with target.open("xb") as stream:
        parts = VideoParts(stream, file_limit)
        parser = MultipartParser(
            boundary,
            {
                "on_part_begin": parts.part_begin,
                "on_header_field": parts.header_field,
                "on_header_value": parts.header_value_part,
                "on_header_end": parts.header_end,
                "on_headers_finished": parts.headers_finished,
                "on_part_data": parts.part_data,
                "on_part_end": parts.part_end,
                "on_end": parts.end,
            },
        )
        size = 0
        try:
            with fail_after(20):
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > limit:
                        raise VideoUploadFailure(
                            413, "video_too_large", "The video exceeds the 25 MB upload limit."
                        )
                    if chunk:
                        await to_thread.run_sync(parser.write, chunk)
                parser.finalize()
        except (MultipartParseError, ClientDisconnect):
            raise invalid_upload() from None
        except TimeoutError:
            raise VideoUploadFailure(408, "video_upload_timeout", "The upload timed out.") from None
    if not parts.complete or not parts.file_size or parts.seen != {b"file", b"consent"}:
        raise invalid_upload()
    if parts.fields.get(b"consent") != b"true":
        raise VideoUploadFailure(
            422, "video_consent_required", "Confirm permission to analyze this video."
        )
    if not parts.filename or FILENAME.fullmatch(parts.filename) is None:
        raise invalid_upload()
    return (
        parts.filename,
        parts.content_type or "",
        parts.file_size,
        parts.content_digest.hexdigest(),
    )
