"""Native unit tests for generated product."""

import json
import unittest
from pathlib import Path
from src.app import PolyglotProductEngine


class TestGeneratedProduct(unittest.TestCase):
    def test_engine_initializes_from_mold(self):
        mold = json.loads((Path(__file__).resolve().parent.parent / "src" / "mold.json").read_text(encoding="utf-8"))
        eng = PolyglotProductEngine(mold)
        self.assertEqual(eng.version, mold["version"])


if __name__ == "__main__":
    unittest.main()
