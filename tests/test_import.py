"""Offline import tests with temporary, explicitly artificial Hub records."""

from contextlib import redirect_stdout
from hashlib import sha1, sha256
from io import StringIO
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from continuum import dataset


class LocalImportTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.source = Path(temp.name) / "manual"
        self.raw = Path(temp.name) / "pinned"
        self.output = StringIO()
        self.enterContext(redirect_stdout(self.output))

    def fixture(self, name, revision=dataset.REVISION):
        data = f"test fixture {name}".encode()
        path = self.source / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        if name in dataset.METADATA:
            etag = sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False).hexdigest()
        else:
            etag = sha256(data).hexdigest()
        record = self.source / ".cache/huggingface/download" / f"{name}.metadata"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(f"{revision}\n{etag}\n1234.5678\n")
        return path

    def test_partial_import_resumes_without_network_or_video_files(self):
        name = "SynPain/Videos/1000026870_NoPain_man_Young.jpg"
        path = self.fixture(name)
        self.fixture(name.replace(".jpg", ".mp4"))
        with patch("continuum.dataset.HfApi", side_effect=AssertionError("network access")):
            dataset.import_local(self.source, self.raw)
            self.assertTrue((self.raw / name).samefile(path))
            self.assertFalse((self.raw / name.replace(".jpg", ".mp4")).exists())
            self.fixture(dataset.README)
            dataset.import_local(self.source, self.raw)
        self.assertIn("reused 1", self.output.getvalue())
        self.assertFalse((self.raw / "inventory.json").exists())
        imported = json.loads((self.raw / "imported.json").read_text())
        self.assertEqual(set(imported["files"]), {dataset.README, name})

    def test_wrong_revision_and_corruption_rejected_before_publishing(self):
        name = "SynPain/Images/1000012790_NoPain_man_Young.jpg"
        self.fixture(name, revision="other")
        with self.assertRaisesRegex(ValueError, "revision"):
            dataset.import_local(self.source, self.raw)
        self.fixture(name).write_bytes(b"bad image")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            dataset.import_local(self.source, self.raw)
        self.assertFalse((self.raw / name).exists())

    def test_copy_fallback_and_complete_inventory_still_need_validation(self):
        counts = {"SynPain/Images": 39, "SynPain/Videos": 1}
        for name in dataset.METADATA:
            self.fixture(name)
        for index, (label, gender, age, ethnicity) in enumerate(
            product(range(2), range(2), range(2), range(5))
        ):
            identity = f"1{label}{gender}{age}{ethnicity}{index:05d}"
            tokens = [identity, ("NoPain", "Pain")[label], ("Man", "Woman")[gender],
                      ("Young", "Old")[age]]
            folder = "SynPain/Videos/" if index == 0 else "SynPain/Images/"
            self.fixture(folder + "_".join(tokens) + ".jpg")
        with patch.object(dataset, "COUNTS", counts), patch.object(
            dataset, "LABEL_COUNTS", {"NoPain": 20, "Pain": 20}
        ), patch.object(Path, "hardlink_to", side_effect=OSError("cross-device")):
            dataset.import_local(self.source, self.raw)
            self.assertIn("copied 43", self.output.getvalue())
            inventory = json.loads((self.raw / "inventory.json").read_text())
            self.assertEqual(len(dataset.verify_inventory(inventory)), 40)
            self.assertFalse((self.raw / "imported.json").exists())
            self.assertFalse((self.raw / "manifest.csv").exists())
            # A separate manual folder can supply the trusted inventory in lieu of Hub records.
            alternate = self.source.parent / "alternate"
            alternate.mkdir()
            dataset.write_json(alternate / "inventory.json", inventory)
            (alternate / dataset.README).write_bytes((self.source / dataset.README).read_bytes())
            dataset.import_local(alternate, self.source.parent / "second")
            self.assertTrue((self.source.parent / "second" / dataset.README).is_file())
