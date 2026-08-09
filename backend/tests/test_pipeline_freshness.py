from __future__ import annotations

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace


SRC_DIR = Path(__file__).resolve().parents[2] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from burmese_absa import clean_feedbacks as cleaning
from nlp import run_absa_pipeline as absa


class _Collection:
    def __init__(self, docs):
        self.docs = docs

    def find(self, *_args, **_kwargs):
        return [dict(doc) for doc in self.docs]


class _Database:
    def __init__(self, collections):
        self.collections = {
            name: _Collection(docs) for name, docs in collections.items()
        }

    def __getitem__(self, name):
        return self.collections[name]


class CleaningFreshnessTests(unittest.TestCase):
    def test_new_and_changed_source_documents_are_pending(self):
        raw = {
            "_id": "review-1",
            "raw_text": "Fast delivery",
            "entity_name": "Example Branch",
            "source_type": "foodpanda",
            "feedback_date": "2026-08-01",
            "rating": 5,
            "vendor_code": "abcd",
        }
        fingerprint = cleaning.source_fingerprint(
            raw, cleaning.FEEDBACK_SOURCE_FIELDS
        )
        db = _Database(
            {
                cleaning.FEEDBACKS_COLLECTION: [raw],
                cleaning.CLEANED_FEEDBACKS_COLLECTION: [
                    {"_id": "review-1", "source_fingerprint": fingerprint}
                ],
            }
        )

        self.assertEqual(
            cleaning.get_unprocessed_ids(
                cleaning.FEEDBACKS_COLLECTION,
                cleaning.CLEANED_FEEDBACKS_COLLECTION,
                db,
            ),
            set(),
        )

        raw["rating"] = 4
        self.assertEqual(
            cleaning.get_unprocessed_ids(
                cleaning.FEEDBACKS_COLLECTION,
                cleaning.CLEANED_FEEDBACKS_COLLECTION,
                db,
            ),
            {"review-1"},
        )


class AbsaFreshnessTests(unittest.TestCase):
    def test_retrained_model_contract_and_stage2_pair_format(self):
        aspect_model = SimpleNamespace(
            config=SimpleNamespace(num_labels=5)
        )
        sentiment_model = SimpleNamespace(
            config=SimpleNamespace(num_labels=3)
        )

        absa._validate_model_contract(aspect_model, sentiment_model)
        self.assertEqual(
            absa._sentiment_aspect_text("staff_and_service"),
            "staff and service",
        )

    def test_model_contract_rejects_legacy_six_label_checkpoint(self):
        legacy_model = SimpleNamespace(
            config=SimpleNamespace(num_labels=6)
        )

        with self.assertRaisesRegex(RuntimeError, "model has 6 outputs"):
            absa._validate_model_contract(legacy_model)

    def test_source_or_threshold_change_invalidates_absa_output(self):
        cleaned = {
            "_id": "review-1",
            "platform": "foodpanda",
            "cleaning_status": "clean",
            "cleaned_text": "Fast delivery",
            "source_fingerprint": "source-v1",
            "vendor_code": "abcd",
        }
        processing_fingerprint = absa._processing_fingerprint(
            cleaned, pipeline="feedbacks", threshold=0.5
        )
        db = _Database(
            {
                absa.CLEANED_FEEDBACKS: [cleaned],
                absa.OUTPUT_FEEDBACKS: [
                    {
                        "_id": "review-1",
                        "processing_fingerprint": processing_fingerprint,
                    }
                ],
            }
        )

        self.assertEqual(absa.get_pending_feedback_ids(db, 0.5), set())
        self.assertEqual(absa.get_pending_feedback_ids(db, 0.6), {"review-1"})

        cleaned["source_fingerprint"] = "source-v2"
        self.assertEqual(absa.get_pending_feedback_ids(db, 0.5), {"review-1"})


if __name__ == "__main__":
    unittest.main()
