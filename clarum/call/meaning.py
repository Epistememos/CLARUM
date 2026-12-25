"""Whether two questions mean the same, in a few milliseconds on the processor: a small sentence model (23 MB) and two word checks.

What it runs on comes with faster-whisper. Until it is loaded, or without it, only the same words count as the same question.
"""
from __future__ import annotations

import re
import threading
from functools import lru_cache

import numpy as np

MODEL = "Xenova/all-MiniLM-L6-v2"
SAME, MAYBE, MAYBE_URGENT = 0.8, 0.35, 0.7  # from here on the same; between the two, worth asking the language model
OPPOSITES = [("above", "below"), ("over", "under"), ("before", "after"), ("more", "less"), ("first", "last"), ("minimum", "maximum"),
             ("with", "without"), ("avant", "après"), ("plus", "moins"), ("dessus", "dessous"), ("avec", "sans")]

_model = None
_loading = threading.Lock()


def load() -> None:
    """Downloads the model the first time. Raises when it cannot be had."""
    global _model
    with _loading:
        if _model is not None:
            return
        import onnxruntime
        from huggingface_hub import hf_hub_download
        from tokenizers import Tokenizer

        def file(name: str) -> str:
            try:
                return hf_hub_download(MODEL, name, local_files_only=True)
            except Exception:
                return hf_hub_download(MODEL, name)

        tokenizer = Tokenizer.from_file(file("tokenizer.json"))
        tokenizer.no_padding()
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2  # Whisper may need the processor
        _model = tokenizer, onnxruntime.InferenceSession(file("onnx/model_quantized.onnx"), options, providers=["CPUExecutionProvider"])


@lru_cache(maxsize=2000)
def _vector(text: str) -> np.ndarray:
    tokenizer, session = _model
    ids = np.array([tokenizer.encode(text).ids], "int64")
    given = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
    v = session.run(None, given)[0][0].mean(axis=0)
    return v / np.linalg.norm(v)


def words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower())


def _opposed(a: set[str], b: set[str]) -> bool:
    """Other numbers, or the other side of a limit: nearly the same sentence, but another question."""
    na, nb = ({w for w in s if w.isdigit()} for s in (a, b))
    if na and nb and na != nb:
        return True
    only_a, only_b = a - b, b - a
    return any((x in only_a and y in only_b) or (y in only_a and x in only_b) for x, y in OPPOSITES)


def closeness(a: str, b: str) -> float:
    """1 for the same words, 0 for opposed ones, in between how near the meanings are."""
    wa, wb = set(words(a)), set(words(b))
    if wa == wb:
        return 1.0
    if _model is None or _opposed(wa, wb):
        return 0.0
    return float(_vector(a) @ _vector(b))
