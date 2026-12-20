"""File inventory and archive format for the Franco data pack."""

from dataclasses import dataclass, field
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
from tempfile import TemporaryDirectory
from typing import BinaryIO
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

CATALOG_PATH = Path(__file__).resolve().parent / "catalog" / "xbox-58410A7B.json"
TITLE_PREFIX = "x360rs_verified/58410A7B/"
MOVIE_PREFIX = "host_movies_theora/"
MARKER = "Franco.marker"
MANIFEST = "Franco.SHA256"
VERSION = b"HLEIG-FRANCO-DATA-1\n"
HASH_LINE = re.compile(r"([0-9a-fA-F]{64}) \*([^\r\n]+)")
BLOCK = 1024 * 1024
MAX_MANIFEST = 256 * 1024


class FrancoError(ValueError):
    """An unsupported input or invalid data package."""


@dataclass(frozen=True)
class Fingerprint:
    bytes: int
    sha256: str


@dataclass(frozen=True)
class Catalog:
    files: dict[str, Fingerprint]
    movies: tuple[str, ...]
    extras: tuple[str, ...]

    @classmethod
    def load(cls, path: Path = CATALOG_PATH) -> "Catalog":
        raw = json.loads(path.read_text(encoding="utf-8"))
        files = {relative: Fingerprint(**entry) for relative, entry in raw["files"].items()}
        return cls(files, tuple(raw["movie_stems"]), tuple(raw["extras"]))


@dataclass
class InputPlan:
    files: dict[str, Path] = field(default_factory=dict)
    missing: list[str] = field(default_factory=list)
    different: list[str] = field(default_factory=list)
    reused_ps3: list[str] = field(default_factory=list)
    ps3_matches: list[str] = field(default_factory=list)
    ps3_different: list[str] = field(default_factory=list)
    ps3_missing: list[str] = field(default_factory=list)


def digest(source: BinaryIO, destination: BinaryIO | None = None) -> Fingerprint:
    count = 0
    digestor = hashlib.sha256()
    for block in iter(lambda: source.read(BLOCK), b""):
        if destination is not None:
            destination.write(block)
        count += len(block)
        digestor.update(block)
    return Fingerprint(count, digestor.hexdigest())


def matches(path: Path | None, fingerprint: Fingerprint) -> bool:
    if path is None or path.stat().st_size != fingerprint.bytes:
        return False
    with path.open("rb") as source:
        return digest(source) == fingerprint


def relative_name(name: str) -> tuple[str, ...]:
    parts = name.split("/")
    if any(not part or part in (".", "..") or part.endswith((".", " "))
           or any(character in part for character in ("\\", ":", "\x00", "\n", "\r"))
           for part in parts):
        raise FrancoError(f"Invalid path in data layout: {name!r}")
    return tuple(parts)


def find_entry(root: Path, relative: str) -> Path | None:
    current = root
    for name in relative_name(relative):
        if not current.is_dir():
            return None
        # Windows finds differently cased names directly. On a case-sensitive
        # filesystem use the unique matching entry when the canonical name differs.
        exact = current / name
        if exact.exists():
            current = exact
            continue
        candidates = [item for item in current.iterdir() if item.name.casefold() == name.casefold()]
        if len(candidates) > 1:
            raise FrancoError(f"Ambiguous case in input folder: {relative}")
        if not candidates:
            return None
        current = candidates[0]
    if not current.resolve().is_relative_to(root.resolve()):
        raise FrancoError(f"Input path points outside its selected directory: {relative}")
    return current


def find_file(root: Path, relative: str) -> Path | None:
    path = find_entry(root, relative)
    return path if path and path.is_file() else None


def xbox_title(root: Path) -> Path:
    if not root.is_dir():
        raise FrancoError("Select a readable Xbox title directory or the extracted Franco folder.")
    nested = find_entry(root, TITLE_PREFIX.rstrip("/"))
    if nested is not None and nested.is_dir():
        return nested
    return root


def ps3_movies(root: Path) -> Path:
    if not root.is_dir():
        raise FrancoError("Select a PS3 game folder, USRDIR or its existing movies directory.")
    for candidate in ("USRDIR/resource/movies", "PS3_GAME/USRDIR/resource/movies", "resource/movies", "movies"):
        relative = find_entry(root, candidate)
        if relative is not None and relative.is_dir():
            return relative
    if any(p.is_file() and p.suffix.lower() == ".bik" for p in root.iterdir()):
        return root
    raise FrancoError("Could not find the readable PS3 resource/movies directory.")


def resolve_inputs(catalog: Catalog, xbox: Path | None, ps3: Path | None) -> InputPlan:
    result = InputPlan()
    xbox = xbox_title(xbox) if xbox is not None else None
    ps3 = ps3_movies(ps3) if ps3 is not None else None
    for relative, fingerprint in sorted(catalog.files.items()):
        movie = PurePosixPath(relative)
        if ps3 is not None and movie.suffix.lower() == ".bik":
            ps3_path = find_file(ps3, movie.name)
            if matches(ps3_path, fingerprint):
                result.ps3_matches.append(movie.stem.lower())
                result.reused_ps3.append(relative)
                result.files[relative] = ps3_path
                continue
            target = result.ps3_missing if ps3_path is None else result.ps3_different
            target.append(movie.stem.lower())
        if xbox is None:
            continue
        path = find_file(xbox, relative)
        if path is None:
            result.missing.append(relative)
        elif matches(path, fingerprint):
            result.files[relative] = path
        else:
            result.different.append(relative)
    return result


def movie_sources(plan: InputPlan, catalog: Catalog) -> dict[str, Path]:
    available = {PurePosixPath(name).stem.lower(): path for name, path in plan.files.items()
                 if name.lower().endswith(".bik")}
    return {name: available[name] for name in catalog.movies}


def optional_extras(folder: Path | None, catalog: Catalog) -> dict[str, Path]:
    if folder is None:
        return {}
    if not folder.is_dir():
        raise FrancoError("The optional fonts and localization directory does not exist.")
    result = {}
    for name in catalog.extras:
        path = find_file(folder, name)
        if path is not None:
            result[name] = path
    if not result:
        raise FrancoError("The selected directory contains none of the supported optional files.")
    return result


def expected_entries(catalog: Catalog) -> tuple[set[str], set[str]]:
    required = {TITLE_PREFIX + name for name in catalog.files}
    required.update(MOVIE_PREFIX + name + ".ogv" for name in catalog.movies)
    return required, set(catalog.extras)


def check_layout(names, catalog: Catalog) -> None:
    names = tuple(names)
    for name in names:
        relative_name(name)
    if len({name.casefold() for name in names}) != len(names):
        raise FrancoError("The archive contains duplicate paths.")
    required, optional = expected_entries(catalog)
    entries = set(names)
    missing = sorted(required - entries)
    extra = sorted(entries - required - optional)
    if missing:
        raise FrancoError(f"Missing required archive files ({len(missing)}): {', '.join(missing[:4])}")
    if extra:
        raise FrancoError(f"Unexpected archive files ({len(extra)}): {', '.join(extra[:4])}")


def zip_entry(name: str, length: int, stored: bool = False) -> ZipInfo:
    info = ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
    info.compress_type = ZIP_STORED if stored else ZIP_DEFLATED
    info.file_size = length
    info.external_attr = (stat.S_IFREG | 0o644) << 16
    return info


def publish_file(source: Path, output: Path) -> None:
    # Both paths are on the same volume. Link the completed file atomically when
    # the filesystem supports it. In the fallback, reserve the name exclusively.
    try:
        os.link(source, output)
        return
    except FileExistsError:
        raise
    except OSError:
        pass
    with output.open("xb") as destination:
        try:
            with source.open("rb") as incoming:
                shutil.copyfileobj(incoming, destination, BLOCK)
            destination.flush()
        except BaseException:
            destination.close()
            output.unlink(missing_ok=True)
            raise


def pack(output: Path, files: dict[str, Path], catalog: Catalog) -> dict:
    check_layout(files, catalog)
    if output.exists() or output.is_symlink():
        raise FrancoError(f"Choose a new output file: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".franco-pack-", dir=output.parent) as directory:
        staged = Path(directory) / "package.zip"
        manifest = []
        with ZipFile(staged, "w") as archive:
            archive.writestr(zip_entry(MARKER, len(VERSION)), VERSION)
            for name, path in sorted(files.items()):
                media = name.lower().endswith((".bik", ".ogv"))
                entry = zip_entry(name, path.stat().st_size, stored=media)
                with path.open("rb") as source, archive.open(entry, "w") as destination:
                    fingerprint = digest(source, destination)
                known = catalog.files.get(name.removeprefix(TITLE_PREFIX))
                if name.startswith(TITLE_PREFIX) and known != fingerprint:
                    raise FrancoError(f"Xbox input changed while packaging: {name}")
                manifest.append(f"{fingerprint.sha256} *{name}\n")
            content = "".join(manifest).encode("utf-8")
            archive.writestr(zip_entry(MANIFEST, len(content)), content)
        report = verify(staged, catalog, archive_hash=True)
        publish_file(staged, output)
    return report


def verify(package: Path, catalog: Catalog, *, archive_hash: bool = False) -> dict:
    with ZipFile(package) as archive:
        files = [entry for entry in archive.infolist() if not entry.is_dir()]
        for entry in files:
            if stat.S_ISLNK(entry.external_attr >> 16) or entry.flag_bits & 1:
                raise FrancoError(f"Only regular unencrypted ZIP members are supported: {entry.filename}")
        names = tuple(entry.filename for entry in files)
        if names.count(MARKER) != 1 or names.count(MANIFEST) != 1:
            raise FrancoError("The archive needs one Franco.marker and one Franco.SHA256 entry.")
        if (archive.getinfo(MARKER).file_size > 128
                or archive.read(MARKER).strip() != VERSION.strip()):
            raise FrancoError("Unsupported Franco data version.")
        if archive.getinfo(MANIFEST).file_size > MAX_MANIFEST:
            raise FrancoError("The checksum manifest is too large.")
        data_names = tuple(name for name in names if name not in (MARKER, MANIFEST))
        check_layout(data_names, catalog)
        expected = {}
        for line in archive.read(MANIFEST).decode("utf-8-sig").splitlines():
            match = HASH_LINE.fullmatch(line)
            if not match:
                raise FrancoError("Invalid line in the checksum manifest.")
            value, name = match.groups()
            if name in expected:
                raise FrancoError(f"Duplicate checksum for {name}")
            expected[name] = value.lower()
        if expected.keys() != set(data_names):
            raise FrancoError("Checksum manifest coverage differs from the archive.")
        for name in sorted(data_names):
            known = catalog.files[name.removeprefix(TITLE_PREFIX)] if name.startswith(TITLE_PREFIX) else None
            if known is not None and archive.getinfo(name).file_size != known.bytes:
                raise FrancoError(f"Different Xbox title revision: {name}")
            with archive.open(name) as stream:
                actual = digest(stream)
            if actual.sha256 != expected[name]:
                raise FrancoError(f"File checksum failed: {name}")
            if known is not None and known != actual:
                raise FrancoError(f"Different Xbox title revision: {name}")
        report = {
            "version": VERSION.decode().strip(), "files": len(files), "verified_data_files": len(expected),
            "xbox_files": len(catalog.files), "host_videos": len(catalog.movies),
            "bytes": package.stat().st_size, "unpacked_bytes": sum(x.file_size for x in files),
        }
    if archive_hash:
        with package.open("rb") as stream:
            report["sha256"] = digest(stream).sha256
    return report
