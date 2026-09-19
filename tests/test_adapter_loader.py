"""Adapter loading regressions; stdlib only, no Docker or network."""
import importlib.util
import io
import tarfile
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "orchestrator/adapters/loader.py"
spec = importlib.util.spec_from_file_location("adapter_loader_test", MODULE_PATH)
loader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(loader)
CODE = b"NAME = 'test'\ndef postprocess(tool, data, user): return data\n"


class AdapterLoaderTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)

    def archive(self, entries):
        path = self.root / "adapter.tar.gz"
        with tarfile.open(path, "w:gz") as tar:
            for name, content, kind in entries:
                info = tarfile.TarInfo(name)
                info.type = kind
                if kind == tarfile.REGTYPE:
                    info.size = len(content)
                    tar.addfile(info, io.BytesIO(content))
                else:
                    info.linkname = "../outside"
                    tar.addfile(info)
        return str(path)

    def test_valid_nested_adapter(self):
        path = self.archive([("package/adapter.py", CODE, tarfile.REGTYPE)])
        adapter = loader.load_adapter(path)
        self.addCleanup(adapter._directory.cleanup)
        self.assertEqual(adapter.name, "test")
        self.assertEqual(adapter.postprocess("tool", {"ok": True}, {}), {"ok": True})

    def test_rejects_unsafe_members(self):
        for name, kind in [
            ("../escaped", tarfile.REGTYPE),
            (str(self.root / "escaped"), tarfile.REGTYPE),
            ("../windows\\escaped", tarfile.REGTYPE),
            ("link", tarfile.SYMTYPE),
            ("hard", tarfile.LNKTYPE),
            ("pipe", tarfile.FIFOTYPE),
        ]:
            with self.subTest(name=name):
                path = self.archive([(name, b"x", kind), ("adapter.py", CODE, tarfile.REGTYPE)])
                with self.assertRaises(ValueError):
                    loader.load_adapter(path)
                self.assertFalse((self.root / "escaped").exists())

    def test_rejects_missing_or_ambiguous_entrypoint(self):
        for entries in [
            [("readme.txt", b"x", tarfile.REGTYPE)],
            [("a/adapter.py", CODE, tarfile.REGTYPE), ("b/adapter.py", CODE, tarfile.REGTYPE)],
        ]:
            with self.assertRaises(ValueError):
                loader.load_adapter(self.archive(entries))

    def test_requires_callable_postprocess(self):
        path = self.archive([("adapter.py", b"postprocess = 42", tarfile.REGTYPE)])
        with self.assertRaisesRegex(ValueError, "postprocess"):
            loader.load_adapter(path)


if __name__ == "__main__":
    unittest.main()
