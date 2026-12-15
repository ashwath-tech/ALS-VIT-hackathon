import hashlib
from pathlib import Path
import tempfile
import unittest

from PIL import Image

from continuum import dataset


class DatasetValidationTests(unittest.TestCase):
    def test_video_copies_must_match_image_checksum(self):
        name = "1000026870_NoPain_man_Young.jpg"
        image, video = f"SynPain/Images/{name}", f"SynPain/Videos/{name}"
        files = {path: {"lfs_sha256": "a" * 64} for path in (image, video)}
        self.assertEqual(dataset.duplicate_video_stills(files), {video: image})
        files[video]["lfs_sha256"] = "b" * 64
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            dataset.duplicate_video_stills(files)

    def test_png_content_in_jpg_named_composite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.jpg"
            image = Image.new("RGB", (100, 50))
            image.paste("red", (0, 0, 50, 25))
            image.paste("blue", (50, 25, 100, 50))
            image.save(path, format="PNG")
            row = {}
            dataset.inspect_pair(path, row)
            self.assertEqual(row["image_format"], "PNG")

    def test_video_source_stills_are_the_only_video_directory_files_selected(self):
        self.assertTrue(dataset.is_still(Path("SynPain/Videos/1000026870_NoPain_man_Young.jpg")))
        self.assertFalse(dataset.is_still(Path("SynPain/Videos/1000026870_NoPain_man_Young.mp4")))
        self.assertFalse(dataset.is_still(Path("checkpoints/example.jpg")))

    def test_filename_encoding_checks_both_representations(self):
        row = dataset.pair_record(Path("1111423456_Pain_woman_Old.jpg"))
        self.assertEqual((row["label"], row["gender"], row["age_group"], row["ethnicity"]),
                         (1, "Woman", "Old", "East Asian"))
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            dataset.pair_record(Path("1111423456_NoPain_woman_Old.jpg"))

    def test_official_folds_reject_duplicate_and_missing_ids(self):
        ids = [str(1000000000 + i) for i in range(5)]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "folds.txt"

            def write_folds(members):
                path.write_text("".join(f"fold{i}\n{[value]!r}\n"
                                        for i, value in enumerate(members, 1)))

            write_folds(ids)
            self.assertEqual(dataset.official_folds(path, set(ids))[ids[4]], 5)
            with self.assertRaisesRegex(ValueError, "do not cover"):
                dataset.official_folds(path, set(ids + ["1000000009"]))
            write_folds(ids[:4] + ids[:1])
            with self.assertRaisesRegex(ValueError, "Repeated"):
                dataset.official_folds(path, set(ids))

    def test_checksums_and_pair_crop_contract(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.jpg"
            image = Image.new("RGB", (101, 50), "black")
            image.paste("red", (0, 0, 50, 25))
            image.paste("blue", (51, 25, 101, 50))
            image.save(path)
            original = path.read_bytes()
            info = {"size": len(original), "lfs_sha256": hashlib.sha256(original).hexdigest()}
            self.assertEqual(dataset.verify_file(path, info), info["lfs_sha256"])
            row = {}
            dataset.inspect_pair(path, row)
            self.assertEqual(row["neutral_box"], (0, 0, 50, 50))
            self.assertEqual(row["expressive_box"], (51, 0, 101, 50))
            self.assertNotEqual(row["neutral_pixel_sha256"], row["expressive_pixel_sha256"])
            path.write_bytes(b"!" + original[1:])
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                dataset.verify_file(path, info)
