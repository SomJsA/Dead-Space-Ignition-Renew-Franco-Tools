"""Theora transcodes and stream validation for the existing Godot player."""

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from fractions import Fraction
import json
from pathlib import Path
import struct
import subprocess
from zipfile import ZipFile

from franco_data import Catalog, FrancoError, MOVIE_PREFIX, TITLE_PREFIX, find_file


@dataclass(frozen=True)
class Video:
    width: int
    height: int
    rate: Fraction
    frames: int


@dataclass(frozen=True)
class VideoPreset:
    quality: int
    max_height: int | None = None
    max_width: int | None = None

    def dimensions(self, source: Video) -> tuple[int, int]:
        scale = Fraction(1)
        if self.max_height is not None:
            scale = min(scale, Fraction(self.max_height, source.height))
        if self.max_width is not None:
            scale = min(scale, Fraction(self.max_width, source.width))
        if scale == 1:
            return source.width, source.height
        # Round down to an even pixel count for 4:2:0 without exceeding the selected bounds.
        width = min(source.width, max(2, 2 * int(source.width * scale / 2)))
        height = min(source.height, max(2, 2 * int(source.height * scale / 2)))
        return width, height


PRESETS = {
    "compact": VideoPreset(4, 240, 400),
    "360p": VideoPreset(5, 360),
    "540p": VideoPreset(7, 540),
    "720p": VideoPreset(7, 720),
    "original": VideoPreset(10),
}


@dataclass(frozen=True)
class TheoraPackets:
    rate: Fraction
    frames: int
    coded_frames: int
    data_packets: int
    final_granule: int
    keyframe_shift: int
    eos_position: int
    eos_page: bytes


class TimelineError(FrancoError):
    """An encoder did not retain the full presentation timeline."""


def bink_info(header: bytes) -> Video:
    if len(header) < 36 or not header.startswith((b"BIK", b"KB2")):
        raise FrancoError("Expected a readable Bink video.")
    frames = struct.unpack_from("<I", header, 8)[0]
    width, height, numerator, denominator = struct.unpack_from("<4I", header, 20)
    if not all((frames, width, height, numerator, denominator)):
        raise FrancoError("The Bink video header is incomplete.")
    return Video(width, height, Fraction(numerator, denominator), frames)


def source_info(source: Path) -> Video:
    with source.open("rb") as stream:
        return bink_info(stream.read(36))


def run(tool: str, arguments: list[str], display: str) -> str:
    try:
        result = subprocess.run([tool, *arguments], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", check=False)
    except FileNotFoundError as error:
        raise FrancoError(f"{tool} is required for this command. Check PATH or the explicit tool path.") from error
    if result.returncode or result.stderr.strip():
        detail = result.stderr.strip().splitlines()
        raise FrancoError(f"{display}: {' '.join(detail[-3:]) or f'exit code {result.returncode}'}")
    return result.stdout


def theora_packets(path: Path) -> TheoraPackets:
    """Read the presentation length and packet counts of a single Theora stream."""
    packet_count = packet_length = coded_frames = 0
    serial = None
    sequence = 0
    seen_eos = False
    prefix = bytearray()
    identification = b""
    last_granule = eos_position = -1
    eos_page = b""
    with path.open("rb") as stream:
        while page := stream.read(27):
            if len(page) != 27 or not page.startswith(b"OggS\x00") or seen_eos:
                raise FrancoError(f"Invalid Ogg page in {path.name}.")
            flags = page[5]
            if (bool(flags & 1) != bool(packet_length) or bool(flags & 2) != (sequence == 0)
                    or struct.unpack_from("<I", page, 18)[0] != sequence):
                raise FrancoError(f"Discontinuous Ogg stream in {path.name}.")
            if serial is None:
                serial = page[14:18]
            if page[14:18] != serial:
                raise FrancoError(f"Expected a single Ogg stream in {path.name}.")
            sequence += 1
            lacing = stream.read(page[26])
            if len(lacing) != page[26]:
                raise FrancoError(f"Truncated Ogg segment table in {path.name}.")
            size = sum(lacing)
            body = stream.read(size)
            if len(body) != size:
                raise FrancoError(f"Truncated Ogg page body in {path.name}.")
            offset = 0
            for segment in lacing:
                if packet_count < 3 and len(prefix) < 42:
                    prefix.extend(body[offset:offset + min(segment, 42 - len(prefix))])
                packet_length += segment
                offset += segment
                if segment == 255:
                    continue
                if packet_count < 3:
                    if not prefix.startswith(bytes([0x80 + packet_count]) + b"theora"):
                        raise FrancoError(f"Invalid Theora header in {path.name}.")
                    if packet_count == 0:
                        identification = bytes(prefix)
                    prefix.clear()
                elif packet_length:
                    coded_frames += 1
                packet_count += 1
                packet_length = 0
            seen_eos = bool(flags & 4)
            if packet_count > 3:
                granule = struct.unpack_from("<q", page, 6)[0]
                if granule >= 0:
                    last_granule = granule
            if seen_eos:
                eos_page = page + lacing + body
                eos_position = stream.tell() - len(eos_page)
    if not seen_eos or packet_length or len(identification) < 42 or not coded_frames or last_granule < 0:
        raise FrancoError(f"Incomplete Ogg Theora stream in {path.name}.")
    numerator, denominator = struct.unpack_from(">2I", identification, 22)
    if not numerator or not denominator:
        raise FrancoError(f"Invalid Theora frame rate in {path.name}.")
    shift = ((identification[40] & 3) << 3) | (identification[41] >> 5)
    frame_base = 0 if identification[7:10] >= b"\x03\x02\x01" else 1
    frames = (last_granule >> shift) + (last_granule & ((1 << shift) - 1)) + frame_base
    if packet_count - 3 > frames:
        raise FrancoError(f"Theora packets exceed the declared timeline in {path.name}.")
    return TheoraPackets(
        Fraction(numerator, denominator), frames, coded_frames, packet_count - 3,
        last_granule, shift, eos_position, eos_page,
    )


def validate(path: Path, expected: Video, ffprobe: str, *, dimensions: tuple[int, int] | None = None) -> None:
    output = run(ffprobe, [
        "-v", "error", "-count_frames", "-show_entries",
        "stream=codec_type,codec_name,width,height,nb_read_frames", "-of", "json", str(path),
    ], f"Could not decode {path.name}")
    streams = json.loads(output).get("streams", [])
    if len(streams) != 1 or streams[0].get("codec_type") != "video" or streams[0].get("codec_name") != "theora":
        raise FrancoError(f"Expected a single Theora video stream in {path.name}.")
    video = streams[0]
    try:
        width, measured_height, decoded_frames = (int(video[key]) for key in ("width", "height", "nb_read_frames"))
    except (KeyError, TypeError, ValueError) as error:
        raise FrancoError(f"Could not read all video properties from {path.name}.") from error
    packets = theora_packets(path)
    if packets.frames != expected.frames:
        raise TimelineError(f"{path.name} has {packets.frames} timeline frames, expected {expected.frames}.")
    if not packets.coded_frames <= decoded_frames <= packets.data_packets:
        raise FrancoError(f"{path.name} did not decode all coded video frames.")
    if dimensions is not None and (width, measured_height) != dimensions:
        raise FrancoError(f"Unexpected video size in {path.name}: {width} x {measured_height}.")
    if (width > expected.width or measured_height > expected.height or
            abs(width * expected.height - measured_height * expected.width) > 2 * max(expected.width, expected.height)):
        raise FrancoError(f"Unexpected image dimensions in {path.name}: {width} x {measured_height}.")
    if packets.rate != expected.rate:
        raise FrancoError(f"{path.name} has a different frame rate from the Bink source.")


def encode_arguments(
    source: Path, destination: Path, expected: Video, preset: VideoPreset, *, intra: bool = False,
) -> list[str]:
    args = ["-nostdin", "-hide_banner", "-v", "error", "-xerror", "-n", "-i", str(source),
            "-map", "0:v:0", "-an", "-sn", "-dn"]
    width, height = preset.dimensions(expected)
    if (width, height) != (expected.width, expected.height):
        args.extend(("-vf", f"scale={width}:{height}:flags=lanczos", "-filter_threads", "1"))
    args.extend(("-pix_fmt", "yuv420p", "-c:v", "libtheora", "-q:v", str(preset.quality)))
    if intra:
        args.extend(("-g:v", "1"))
    args.extend(("-fps_mode", "passthrough", "-map_metadata", "-1", "-map_chapters", "-1",
                 "-fflags", "+bitexact", "-f", "ogg", str(destination)))
    return args


def page_checksum(page: bytearray) -> None:
    """Set the non-reflected CRC used by Ogg framing."""
    page[22:26] = b"\0" * 4
    crc = 0
    for value in page:
        crc ^= value << 24
        for _ in range(8):
            crc = ((crc << 1) ^ (0x04C11DB7 if crc & 0x80000000 else 0)) & 0xffffffff
    struct.pack_into("<I", page, 22, crc)


def restore_held_tail(path: Path, packets: TheoraPackets, repeat: int) -> None:
    """Append zero-byte Theora repeats for an independently verified static tail."""
    last = bytearray(packets.eos_page)
    last[5] &= ~4
    page_checksum(last)
    header = bytearray(last[:27])
    header[5] = 4
    struct.pack_into("<q", header, 6, packets.final_granule + repeat)
    struct.pack_into("<I", header, 18, struct.unpack_from("<I", header, 18)[0] + 1)
    header[26] = repeat
    final = header + bytearray(repeat)
    page_checksum(final)
    with path.open("r+b") as stream:
        stream.seek(packets.eos_position)
        stream.write(last)
        stream.write(final)


def static_tail(source: Path, first_frame: int, length: int, ffmpeg: str) -> bool:
    lines = run(ffmpeg, [
        "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-i", str(source), "-map", "0:v:0",
        "-an", "-vf", f"trim=start_frame={first_frame}", "-pix_fmt", "yuv420p",
        "-fps_mode", "passthrough", "-f", "framehash", "-hash", "sha256", "-",
    ], f"Could not check the trailing frames of {source.name}")
    checksums = [line.rsplit(",", 1)[-1].strip() for line in lines.splitlines()
                 if line and not line.startswith("#")]
    return len(checksums) == length and len(set(checksums)) == 1


def encode(source: Path, name: str, target: Path, ffmpeg: str, ffprobe: str, preset: VideoPreset) -> Path:
    expected = source_info(source)
    path = target / (name + ".ogv")
    run(ffmpeg, encode_arguments(source, path, expected, preset), f"Could not encode {name}")
    packets = theora_packets(path)
    repeat = expected.frames - packets.frames
    if repeat > 0:
        shift = packets.keyframe_shift
        delta = packets.final_granule & ((1 << shift) - 1)
        if repeat <= 255 and delta + repeat < (1 << shift) and static_tail(source, packets.frames - 1, repeat + 1, ffmpeg):
            restore_held_tail(path, packets, repeat)
        else:
            path.unlink()
            args = encode_arguments(source, path, expected, preset, intra=True)
            run(ffmpeg, args, f"Could not encode {name} with explicit frames")
    validate(path, expected, ffprobe, dimensions=preset.dimensions(expected))
    return path


def materialize(
    sources: dict[str, Path], *, output: Path, videos: Path | None, ffmpeg: str, ffprobe: str,
    preset: VideoPreset, jobs: int, progress,
) -> dict[str, Path]:
    def get(name: str, source: Path) -> Path:
        if videos is None:
            return encode(source, name, output, ffmpeg, ffprobe, preset)
        path = find_file(videos, name + ".ogv")
        if path is None:
            raise FrancoError(f"Missing input video: {name}.ogv")
        validate(path, source_info(source), ffprobe)
        return path

    if videos is not None and not videos.is_dir():
        raise FrancoError("The selected OGV directory does not exist.")
    result = {}
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        futures = {pool.submit(get, name, source): name for name, source in sorted(sources.items())}
        try:
            for future in as_completed(futures):
                name = futures[future]
                result[MOVIE_PREFIX + name + ".ogv"] = future.result()
                progress(name, len(result), len(futures))
        except BaseException:
            for future in futures:
                future.cancel()
            raise
    return result


def verify_archive(package: Path, catalog: Catalog, directory: Path, ffprobe: str) -> int:
    issues = []
    count = 0
    with ZipFile(package) as archive:
        for name in catalog.files:
            if not name.lower().endswith(".bik"):
                continue
            stem = Path(name).stem.lower()
            with archive.open(TITLE_PREFIX + name) as source:
                expected = bink_info(source.read(36))
            with archive.open(MOVIE_PREFIX + stem + ".ogv") as source:
                # Use one known basename inside an isolated temp directory.
                path = directory / (stem + ".ogv")
                with path.open("wb") as target:
                    for block in iter(lambda: source.read(1024 * 1024), b""):
                        target.write(block)
            try:
                validate(path, expected, ffprobe)
                count += 1
            except FrancoError as error:
                issues.append(str(error))
            finally:
                path.unlink()
    if issues:
        raise FrancoError(f"Validated {count}/{len(catalog.movies)} videos. Issues:\n" + "\n".join(issues))
    return count
