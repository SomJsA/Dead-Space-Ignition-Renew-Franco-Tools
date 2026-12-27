import hashlib
from pathlib import Path
import shutil
import tempfile
import unittest
from fractions import Fraction

from franco_data import (
    Catalog, Fingerprint, FrancoError, MOVIE_PREFIX, TITLE_PREFIX,
    check_layout, pack, resolve_inputs, verify,
)
from franco_video import PRESETS, Video, encode_arguments, restore_held_tail, run, static_tail, theora_packets, validate


class DataTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.xbox = self.root / "xbox"
        self.ps3 = self.root / "PS3_GAME" / "USRDIR" / "resource" / "movies"
        self.fixture = {
            "default.xex": b"synthetic title fixture",
            "Resource/Movies/A.bik": b"shared test fixture",
            "Resource/Movies/B.bik": b"Xbox test fixture",
        }
        for name, data in self.fixture.items():
            self.write(self.xbox, name, data)
        self.write(self.ps3, "a.bik", self.fixture["Resource/Movies/A.bik"])
        self.write(self.ps3, "b.bik", b"different PS3 fixture")
        entries = {name: Fingerprint(len(data), hashlib.sha256(data).hexdigest())
                   for name, data in self.fixture.items()}
        self.catalog = Catalog(entries, ("a", "b"), ("fonts/fixture.ttf",))

    def write(self, parent, name, data):
        path = parent / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def test_ps3_can_supply_only_byte_identical_movies(self):
        (self.xbox / "Resource/Movies/A.bik").unlink()
        plan = resolve_inputs(self.catalog, self.xbox, self.root / "PS3_GAME")
        self.assertEqual(plan.ps3_matches, ["a"])
        self.assertEqual(plan.ps3_different, ["b"])
        self.assertEqual(plan.missing + plan.different, [])
        self.assertEqual(plan.files["Resource/Movies/A.bik"], self.ps3 / "a.bik")
        self.assertEqual(plan.files["Resource/Movies/B.bik"], self.xbox / "Resource/Movies/B.bik")
        self.assertEqual(plan.files["default.xex"], self.xbox / "default.xex")

    def test_ps3_only_audit_never_supplies_an_xbox_executable(self):
        plan = resolve_inputs(self.catalog, None, self.ps3)
        self.assertEqual(tuple(plan.files), ("Resource/Movies/A.bik",))

    def test_wrong_xbox_movie_is_reported(self):
        self.write(self.xbox, "Resource/Movies/B.bik", b"wrong revision")
        plan = resolve_inputs(self.catalog, self.xbox, self.ps3)
        self.assertEqual(plan.different, ["Resource/Movies/B.bik"])

    def test_atomic_pack_and_verify(self):
        plan = resolve_inputs(self.catalog, self.xbox, self.ps3)
        files = {TITLE_PREFIX + name: path for name, path in plan.files.items()}
        for name in self.catalog.movies:
            files[MOVIE_PREFIX + name + ".ogv"] = self.write(self.root, name + ".ogv", b"fixture video " + name.encode())
        target = self.root / "Franco.marker"
        report = pack(target, files, self.catalog)
        self.assertEqual(report["verified_data_files"], 5)
        self.assertEqual(report, verify(target, self.catalog, archive_hash=True))
        replacement = self.root / "Second.marker"
        self.assertEqual(report["sha256"], pack(replacement, files, self.catalog)["sha256"])
        with self.assertRaises(FrancoError):
            pack(target, files, self.catalog)
        self.assertEqual(report["sha256"], verify(target, self.catalog, archive_hash=True)["sha256"])

    def test_layout_duplicate_and_unknown_member(self):
        members = [TITLE_PREFIX + name for name in self.fixture]
        members += [MOVIE_PREFIX + name + ".ogv" for name in self.catalog.movies]
        check_layout(members, self.catalog)
        with self.assertRaises(FrancoError):
            check_layout([*members, members[0].upper()], self.catalog)
        with self.assertRaises(FrancoError):
            check_layout([*members, "Saves/profile.dat"], self.catalog)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg tools unavailable")
class MediaTests(unittest.TestCase):
    def test_presets_preserve_the_timeline_and_use_the_expected_dimensions(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "source.mkv"
            run("ffmpeg", ["-v", "error", "-nostdin", "-f", "lavfi", "-i", "testsrc2=s=1600x900:r=24:d=1",
                           "-an", "-c:v", "ffv1", str(source)], "Synthetic video fixture")
            original = Video(1600, 900, Fraction(24, 1), 24)
            expected = {"compact": (400, 224), "360p": (640, 360), "540p": (960, 540),
                        "720p": (1280, 720), "original": (1600, 900)}
            for name, preset in PRESETS.items():
                with self.subTest(preset=name):
                    target = Path(directory) / f"{name}.ogv"
                    run("ffmpeg", encode_arguments(source, target, original, preset), "Theora encoding")
                    validate(target, original, "ffprobe", dimensions=expected[name])
                    with self.assertRaises(FrancoError):
                        validate(target, Video(1600, 900, Fraction(24, 1), 23), "ffprobe")

    def test_compact_preset_fits_portrait_video_and_does_not_enlarge_small_video(self):
        compact = PRESETS["compact"]
        self.assertEqual(compact.dimensions(Video(720, 1280, Fraction(30), 30)), (134, 240))
        self.assertEqual(compact.dimensions(Video(320, 180, Fraction(30), 30)), (320, 180))

    def test_duplicate_theora_packets_keep_their_timeline_slots(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "static.ogv"
            run("ffmpeg", ["-v", "error", "-nostdin", "-f", "lavfi", "-i", "color=c=black:s=320x240:r=24:d=1",
                           "-c:v", "libtheora", "-q:v", "7", str(target)], "Static picture fixture")
            packets = theora_packets(target)
            if packets.frames < 24:
                restore_held_tail(target, packets, 24 - packets.frames)
                packets = theora_packets(target)
            self.assertEqual(packets.frames, 24)
            self.assertLess(packets.coded_frames, packets.frames)
            validate(target, Video(320, 240, Fraction(24, 1), 24), "ffprobe")

    def test_static_tail_requires_identical_source_frames(self):
        with tempfile.TemporaryDirectory() as directory:
            for pattern, still in (("color=c=black:s=320x240:r=24:d=1", True), ("testsrc2=s=320x240:r=24:d=1", False)):
                source = Path(directory) / f"{still}.mkv"
                run("ffmpeg", ["-v", "error", "-nostdin", "-f", "lavfi", "-i", pattern,
                               "-c:v", "ffv1", str(source)], "Synthetic tail")
                self.assertEqual(static_tail(source, 20, 4, "ffmpeg"), still)


if __name__ == "__main__":
    unittest.main()
