from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path


SRC_DIR = Path(__file__).resolve().parents[2] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from nlp.model_sources import (
    ASPECT_MODEL_FOLDER,
    ASPECT_MODEL_ID,
    SENTIMENT_MODEL_FOLDER,
    SENTIMENT_MODEL_ID,
    get_model_source_status,
    resolve_model_source,
)


def _write_complete_checkpoint(directory: Path) -> None:
    directory.mkdir(parents=True)
    for filename in ("config.json", "model.safetensors", "tokenizer.json"):
        (directory / filename).touch()


class ModelSourceTests(unittest.TestCase):
    def test_fresh_clone_uses_both_hugging_face_fallbacks(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            models_dir = Path(temp_dir) / "models"
            status = get_model_source_status(models_dir)

        self.assertTrue(status.ready)
        self.assertEqual(status.mode, "huggingface")
        self.assertTrue(status.requires_download)
        self.assertEqual(status.sources["aspect"], ASPECT_MODEL_ID)
        self.assertEqual(status.sources["sentiment"], SENTIMENT_MODEL_ID)

    def test_complete_local_checkpoints_are_preferred(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            models_dir = Path(temp_dir) / "models"
            _write_complete_checkpoint(models_dir / ASPECT_MODEL_FOLDER)
            _write_complete_checkpoint(models_dir / SENTIMENT_MODEL_FOLDER)
            status = get_model_source_status(models_dir)

        self.assertTrue(status.ready)
        self.assertEqual(status.mode, "local")
        self.assertFalse(status.requires_download)

    def test_incomplete_local_checkpoint_falls_back_to_hub(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            models_dir = Path(temp_dir) / "models"
            incomplete = models_dir / ASPECT_MODEL_FOLDER
            incomplete.mkdir(parents=True)
            (incomplete / "config.json").touch()

            source = resolve_model_source(
                models_dir, ASPECT_MODEL_FOLDER, ASPECT_MODEL_ID
            )

        self.assertEqual(source, ASPECT_MODEL_ID)


if __name__ == "__main__":
    unittest.main()
