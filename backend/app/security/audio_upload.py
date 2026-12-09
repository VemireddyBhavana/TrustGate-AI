import re
from pathlib import Path

from anyio import fail_after, to_thread
from fastapi import Request
from starlette.requests import ClientDisconnect

from app.analysis.audio.media import WAV_FILE_TYPES, AudioFailure
from app.schemas.audio import AnalysisOptions

BOUNDARY = re.compile(rb"[A-Za-z0-9'()+_,./:=?-]{1,70}")
DISPOSITION = re.compile(
    rb'form-data;[ \t]*name="(file|consent|languageHint)"'
    rb'(?:;[ \t]*filename="([A-Za-z0-9 _.-]{1,120})")?',
    re.I,
)


def invalid_upload():
    return AudioFailure(422, "audio_upload_invalid", "Submit one audio file and a consent choice.")


class AudioParts:
    """Stream one file to a server-named path and keep only small form fields in memory."""

    def __init__(self, stream, file_limit):
        self.stream = stream
        self.file_limit = file_limit
        self.fields = {}
        self.seen = set()
        self.file_size = 0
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
        raw = self.headers.get(b"content-disposition", b"")
        spec = DISPOSITION.fullmatch(raw)
        if spec is None:
            raise invalid_upload()
        field, filename = spec.groups()
        if field in self.seen or field not in {b"file", b"consent", b"languageHint"}:
            raise invalid_upload()
        self.seen.add(field)
        self.field = field
        if field == b"file":
            if not filename or filename.startswith(b".") or b".." in filename:
                raise invalid_upload()
            media = self.headers.get(b"content-type", b"").decode("ascii", errors="ignore").lower()
            if not filename.lower().endswith(b".wav") or media not in WAV_FILE_TYPES:
                raise AudioFailure(415, "audio_unsupported", "Choose a 16-bit PCM WAV file.")
        elif filename is not None:
            raise invalid_upload()

    def part_data(self, data, start, end):
        if self.field == b"file":
            self.file_size += end - start
            if self.file_size > self.file_limit:
                raise AudioFailure(413, "audio_too_large", "The recording exceeds the file limit.")
            self.stream.write(memoryview(data)[start:end])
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


async def receive_audio(request: Request, target: Path, file_limit: int) -> AnalysisOptions:
    # Keep the existing API importable without the optional audio extra.
    try:
        from python_multipart import MultipartParser
        from python_multipart.exceptions import MultipartParseError
        from python_multipart.multipart import parse_options_header
    except ImportError:
        raise AudioFailure(
            503, "audio_unavailable", "Local audio upload support is missing."
        ) from None

    raw_content_type = request.headers.get("content-type", "")
    if len(raw_content_type) > 256:
        raise invalid_upload()
    media, parameters = parse_options_header(raw_content_type)
    boundary = parameters.get(b"boundary", b"")
    if media != b"multipart/form-data" or BOUNDARY.fullmatch(boundary) is None:
        raise AudioFailure(415, "audio_unsupported", "Use a multipart WAV upload.")
    limit = file_limit + 8192
    declared = request.headers.get("content-length")
    if declared is not None:
        if not declared.isascii() or not declared.isdecimal() or len(declared) > 11:
            raise invalid_upload()
        if int(declared) > limit:
            raise AudioFailure(413, "audio_too_large", "The recording exceeds the file limit.")
    with target.open("xb") as stream:
        parts = AudioParts(stream, file_limit)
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
                        raise AudioFailure(
                            413, "audio_too_large", "The recording exceeds the file limit."
                        )
                    if chunk:
                        await to_thread.run_sync(parser.write, chunk)
                parser.finalize()
        except (MultipartParseError, ClientDisconnect):
            raise invalid_upload() from None
        except TimeoutError:
            raise AudioFailure(408, "audio_upload_timeout", "The upload timed out.") from None
    if not parts.complete or not parts.file_size:
        raise invalid_upload()
    if parts.fields.get(b"consent") != b"true":
        raise AudioFailure(
            422, "audio_consent_required", "Confirm permission to analyze the audio."
        )
    hint = parts.fields.get(b"languageHint", b"auto")
    if hint not in {b"auto", b"en", b"hi", b"te"}:
        raise invalid_upload()
    return AnalysisOptions(language_hint=hint.decode("ascii"))
