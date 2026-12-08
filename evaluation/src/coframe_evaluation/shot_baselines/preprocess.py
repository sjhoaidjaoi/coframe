"""Explicit display geometry and a restricted SDR conversion policy."""

from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Literal

from coframe_contracts.time import round_ratio_half_away
from coframe_evaluation.shot_dataset.toolchain import MediaToolchain, ToolchainError
from shot_baselines.contracts import ImageInfo

from .inputs import FrozenIndex, InputError

LOCAL_FORMATS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm"
LOCAL_INPUT = ("-protocol_whitelist", "file", "-format_whitelist", LOCAL_FORMATS)
UNKNOWN = {"unknown", "unspecified", "N/A"}
SDR_FORMATS = {"yuv420p", "yuv422p", "yuv444p", "yuvj420p", "yuvj422p", "yuvj444p", "nv12"}
SDR_MATRICES = {"bt709": "bt709", "smpte170m": "bt601", "bt470bg": "bt601"}
SDR_TRANSFER = {"bt709", "smpte170m", "iec61966-2-1"}
SDR_PRIMARIES = {"bt709", "smpte170m", "bt470bg"}
RANGES = {"tv": "limited", "pc": "full"}
ROTATIONS: dict[int, Literal[-90, 0, 90, 180]] = {-90: -90, 0: 0, 90: 90, 180: 180}
MATRICES = {
    0: (65536, 0, 0, 0, 65536, 0),
    90: (0, -65536, 0, 65536, 0, 0),
    -90: (0, 65536, 0, -65536, 0, 0),
    180: (-65536, 0, 0, 0, -65536, 0),
}


def unsupported(code: str) -> InputError:
    return InputError(code, "INPUT_UNSUPPORTED")


def _round(value: Fraction) -> int:
    return max(1, round_ratio_half_away(value.numerator, value.denominator))


def _rotation(stream: dict[str, object]) -> Literal[-90, 0, 90, 180]:
    entries = stream.get("side_data_list", [])
    if not isinstance(entries, list):
        raise unsupported("DISPLAY_MATRIX_UNSUPPORTED")
    matrices = []
    for entry in entries:
        if not isinstance(entry, dict):
            raise unsupported("DISPLAY_MATRIX_UNSUPPORTED")
        kind = str(entry.get("side_data_type", "")).lower()
        if any(token in kind for token in ("mastering display", "content light", "dovi", "hdr")):
            raise unsupported("HDR_UNSUPPORTED")
        if "display matrix" in kind:
            matrices.append(entry)
    if not matrices:
        tags = stream.get("tags")
        if isinstance(tags, dict) and tags.get("rotate") not in (None, "0", 0):
            raise unsupported("DISPLAY_MATRIX_UNSUPPORTED")
        return 0
    if len(matrices) != 1:
        raise unsupported("DISPLAY_MATRIX_UNSUPPORTED")
    matrix = matrices[0]
    try:
        raw_angle = Fraction(str(matrix["rotation"]))
        angle = (raw_angle + 90) % 360 - 90
        coefficients = tuple(
            int(item)
            for line in str(matrix["displaymatrix"]).splitlines()
            if ":" in line
            for item in line.split(":", 1)[1].split()
        )
        rotation = ROTATIONS[angle.numerator] if angle.denominator == 1 else None
    except (ValueError, KeyError, ZeroDivisionError) as exc:
        raise unsupported("DISPLAY_MATRIX_UNSUPPORTED") from exc
    if rotation is None or coefficients != (*MATRICES[rotation], 0, 0, 1073741824):
        raise unsupported("DISPLAY_MATRIX_UNSUPPORTED")
    return rotation


@dataclass(frozen=True, slots=True)
class Preprocessing:
    image: ImageInfo
    matrix: str
    range_name: str

    @property
    def geometry_filters(self) -> list[str]:
        return {90: ["transpose=cclock"], -90: ["transpose=clock"], 180: ["hflip", "vflip"], 0: []}[
            self.image.rotation_degrees
        ]

    @property
    def filters(self) -> str:
        image = self.image
        scale = (
            f"scale={image.width}:{image.height}:flags=area+accurate_rnd+bitexact"
            f":in_color_matrix={self.matrix}:in_range={self.range_name}:out_range=full"
        )
        return ",".join(
            [
                "showinfo@source=checksum=0",
                *self.geometry_filters,
                scale,
                "setsar=1",
                "format=bgr24",
                "showinfo@pixels",
            ]
        )


def image_setup(stream: dict[str, object], long_edge: int, *, synthetic: bool) -> Preprocessing:
    try:
        sw = int(str(stream["width"]))
        sh = int(str(stream["height"]))
        sar_text = str(stream.get("sample_aspect_ratio", "1:1"))
        sar = Fraction(sar_text.replace(":", "/")) if sar_text not in UNKNOWN else Fraction(1)
    except (KeyError, ValueError, ZeroDivisionError) as exc:
        raise unsupported("DISPLAY_GEOMETRY_UNSUPPORTED") from exc
    if not (0 < sw <= 8192 and 0 < sh <= 8192 and sw * sh <= 33_554_432 and 0 < sar <= 64):
        raise unsupported("DISPLAY_GEOMETRY_UNSUPPORTED")
    rotation = _rotation(stream)
    pixel_format = str(stream.get("pix_fmt", "unknown"))
    space, colour_range, transfer, primaries = (
        str(stream.get(key, "unknown"))
        for key in ("color_space", "color_range", "color_transfer", "color_primaries")
    )
    if transfer in {"smpte2084", "arib-std-b67"} or space.startswith("bt2020"):
        raise unsupported("HDR_OR_WIDE_GAMUT_UNSUPPORTED")
    if pixel_format not in SDR_FORMATS:
        raise unsupported("PIXEL_FORMAT_UNSUPPORTED")
    if stream.get("field_order") not in (None, "progressive", "unknown"):
        raise unsupported("INTERLACED_VIDEO_UNSUPPORTED")
    if not (
        (space in SDR_MATRICES or (synthetic and space in UNKNOWN))
        and (colour_range in RANGES or (synthetic and colour_range in UNKNOWN))
        and (transfer in SDR_TRANSFER or (synthetic and transfer in UNKNOWN))
        and (primaries in SDR_PRIMARIES or (synthetic and primaries in UNKNOWN))
    ):
        raise unsupported("COLOUR_NORMALIZATION_UNPROVEN")
    matrix = SDR_MATRICES.get(space, "bt601")
    range_name = RANGES.get(colour_range, "full" if pixel_format.startswith("yuvj") else "limited")
    display_width, display_height = sw * sar, Fraction(sh)
    coded_width, coded_height = sw, sh
    if rotation in (-90, 90):
        display_width, display_height = display_height, display_width
        coded_width, coded_height = coded_height, coded_width
    factor = min(
        Fraction(1),
        long_edge / max(display_width, display_height),
        coded_width / display_width,
        coded_height / display_height,
    )
    return Preprocessing(
        ImageInfo(
            source_width=sw,
            source_height=sh,
            display_width=_round(display_width),
            display_height=_round(display_height),
            width=_round(display_width * factor),
            height=_round(display_height * factor),
            sar_num=sar.numerator,
            sar_den=sar.denominator,
            rotation_degrees=rotation,
            source_pixel_format=pixel_format,
            source_colour_space="unknown" if space in UNKNOWN else space,
            source_colour_range="unknown" if colour_range in UNKNOWN else colour_range,
            source_colour_transfer="unknown" if transfer in UNKNOWN else transfer,
            source_colour_primaries="unknown" if primaries in UNKNOWN else primaries,
            normalization=f"{matrix}/{range_name}->bgr-full; area+accurate_rnd+bitexact",
        ),
        matrix,
        range_name,
    )


def probe_stream(
    toolchain: MediaToolchain, path: Path, index: FrozenIndex, timeout_seconds: int
) -> dict[str, object]:
    try:
        result = toolchain.probe_json(
            path,
            [*LOCAL_INPUT, "-select_streams", str(index.summary.stream_index), "-show_streams"],
            timeout_seconds=timeout_seconds,
        )
    except (ToolchainError, ValueError, OSError) as exc:
        raise InputError("MEDIA_PROBE_FAILED") from exc
    streams = result.get("streams")
    if not isinstance(streams, list) or len(streams) != 1 or not isinstance(streams[0], dict):
        raise InputError("SELECTED_VIDEO_STREAM_MISSING")
    stream: dict[str, object] = streams[0]
    disposition = stream.get("disposition", {})
    if (
        stream.get("index") != index.summary.stream_index
        or stream.get("codec_type") != "video"
        or (isinstance(disposition, dict) and disposition.get("attached_pic"))
    ):
        raise InputError("SELECTED_VIDEO_STREAM_MISMATCH")
    if stream.get("nb_frames") in ("0", 0):
        raise InputError("NO_DECODED_FRAMES")
    try:
        time_base = Fraction(str(stream.get("time_base")))
    except (ValueError, ZeroDivisionError) as exc:
        raise InputError("STREAM_TIME_BASE_INVALID") from exc
    if time_base != Fraction(index.summary.time_base_num, index.summary.time_base_den):
        raise InputError("STREAM_TIME_BASE_MISMATCH")
    return stream
