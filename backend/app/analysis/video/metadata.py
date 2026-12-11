from __future__ import annotations

from app.analysis.video.validation import (
    audio_streams,
    parse_float,
    parse_int,
    rotation_degrees,
    video_streams,
)


def extract_metadata(probe: dict, size_bytes: int) -> dict:
    fmt = probe.get("format") if isinstance(probe.get("format"), dict) else {}
    videos = video_streams(probe)
    audios = audio_streams(probe)
    stream = videos[0] if videos else {}
    rate = parse_float(stream.get("avg_frame_rate")) or parse_float(stream.get("r_frame_rate"))
    nb_frames = parse_int(stream.get("nb_frames"))
    duration = parse_float(stream.get("duration")) or parse_float(fmt.get("duration"))
    estimated_frames = None
    if nb_frames is None and duration is not None and rate is not None:
        estimated_frames = int(duration * rate)
    width = parse_int(stream.get("width"))
    height = parse_int(stream.get("height"))
    return {
        "containerFormat": str(fmt.get("format_name") or "unknown"),
        "durationSeconds": duration,
        "width": width,
        "height": height,
        "resolution": f"{width}x{height}" if width and height else None,
        "frameRate": rate,
        "variableFrameRate": bool(
            stream.get("avg_frame_rate")
            and stream.get("r_frame_rate")
            and stream.get("avg_frame_rate") != stream.get("r_frame_rate")
        ),
        "videoCodec": stream.get("codec_name"),
        "videoStreamCount": len(videos),
        "audioStreamCount": len(audios),
        "audioTrackAvailable": bool(audios),
        "audioCodec": audios[0].get("codec_name") if audios else None,
        "rotationDegrees": rotation_degrees(stream),
        "reportedFrameCount": nb_frames,
        "estimatedFrameCount": estimated_frames,
        "frameCountSource": "reported"
        if nb_frames is not None
        else ("estimated" if estimated_frames is not None else "unavailable"),
        "sizeBytes": size_bytes,
        "bitRate": parse_int(fmt.get("bit_rate")) or parse_int(stream.get("bit_rate")),
    }
