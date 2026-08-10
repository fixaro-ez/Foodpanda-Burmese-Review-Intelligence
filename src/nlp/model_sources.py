"""Shared local-or-Hugging-Face model source selection.

This module intentionally has no torch/transformers imports so backend health
checks can use the exact same selection rules as the inference process without
loading the ML runtime.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


ASPECT_MODEL_ID = "Fixaro/myanmar-absa-aspect-detection"
SENTIMENT_MODEL_ID = "Fixaro/myanmar-absa-sentiment-classification"

ASPECT_MODEL_FOLDER = "stage1_xlm_roberta_base"
SENTIMENT_MODEL_FOLDER = "stage2_xlm_roberta_base"

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODELS_DIR = REPO_ROOT / "models"

_MODEL_FILES = ("model.safetensors", "pytorch_model.bin")
_TOKENIZER_FILES = (
    "tokenizer.json",
    "tokenizer.model",
    "sentencepiece.bpe.model",
)


@dataclass(frozen=True)
class ModelSpec:
    name: str
    folder: str
    hub_id: str


@dataclass(frozen=True)
class ModelSourceStatus:
    ready: bool
    mode: str
    requires_download: bool
    sources: dict[str, str]


MODEL_SPECS = (
    ModelSpec("aspect", ASPECT_MODEL_FOLDER, ASPECT_MODEL_ID),
    ModelSpec("sentiment", SENTIMENT_MODEL_FOLDER, SENTIMENT_MODEL_ID),
)


def local_checkpoint_is_complete(checkpoint_dir: Path) -> bool:
    """Return whether a local Transformers checkpoint has its essentials."""
    return (
        (checkpoint_dir / "config.json").is_file()
        and any((checkpoint_dir / name).is_file() for name in _MODEL_FILES)
        and any((checkpoint_dir / name).is_file() for name in _TOKENIZER_FILES)
    )


def resolve_model_source(
    models_dir: Path | None,
    folder: str,
    hub_id: str,
) -> str:
    """Prefer a complete local checkpoint, otherwise use its Hub model ID."""
    if models_dir is not None:
        local = models_dir / folder
        if local_checkpoint_is_complete(local):
            return str(local)
    return hub_id


def get_model_source_status(
    models_dir: Path | None = DEFAULT_MODELS_DIR,
) -> ModelSourceStatus:
    """Describe the sources the inference pipeline would use for both stages."""
    sources = {
        spec.name: resolve_model_source(
            models_dir, spec.folder, spec.hub_id
        )
        for spec in MODEL_SPECS
    }
    local_count = sum(
        source != spec.hub_id
        for spec, source in zip(MODEL_SPECS, sources.values())
    )
    if local_count == len(MODEL_SPECS):
        mode = "local"
    elif local_count == 0:
        mode = "huggingface"
    else:
        mode = "mixed"

    return ModelSourceStatus(
        ready=all(bool(source) for source in sources.values()),
        mode=mode,
        requires_download=local_count < len(MODEL_SPECS),
        sources=sources,
    )
