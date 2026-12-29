# Vector search for metric tags: a small model turns text into 384 numbers, and texts with similar meanings get
# similar numbers. So "capital expenditures" can match "payments to acquire property" without sharing a word.
# Runs on this computer: no API. Setup: pip install -r requirements-search.txt, then put model.onnx and
# tokenizer.json from huggingface.co/BAAI/bge-small-en-v1.5 (MIT license) into models/bge-small-en-v1.5/.
import hashlib
import os

import numpy as np

import metrics

MODEL_DIR = "models/bge-small-en-v1.5"
CACHE = "models/metric_vectors.npz"      # tag vectors, built once; rebuilt by itself when the tag texts change
PREFIX = "Represent this sentence for searching relevant passages: "      # this model wants it before a question

_model = None
_tags = None

def embed(texts):
    """One row of 384 numbers per text, scaled to length 1."""
    global _model
    if _model is None:
        import onnxruntime
        from tokenizers import Padding, Tokenizer, Truncation
        tokenizer = Tokenizer.from_file(f"{MODEL_DIR}/tokenizer.json")
        tokenizer.truncation = Truncation(512)      # the model reads at most 512 tokens
        tokenizer.padding = Padding()               # same length inside one batch
        session = onnxruntime.InferenceSession(f"{MODEL_DIR}/model.onnx", providers=["CPUExecutionProvider"])
        _model = tokenizer.compile(), session
    tokenizer, session = _model
    parts = []
    for i in range(0, len(texts), 32):
        batch = tokenizer.encode_batch(texts[i:i + 32])
        ids = np.array([e.ids for e in batch], dtype=np.int64)
        mask = np.array([e.attention_mask for e in batch], dtype=np.int64)
        out = session.run(None, {"input_ids": ids, "attention_mask": mask, "token_type_ids": np.zeros_like(ids)})[0]
        parts.append(out[:, 0])               # the first token's vector stands for the whole text (this model's rule)
    vectors = np.concatenate(parts)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def load_tags():
    """The tag rows and their vectors, in the same order."""
    global _tags
    if _tags is None:
        rows = metrics.load_index()
        # the name is needed too: StockholdersEquity has the label "Equity, Attributable to Parent"
        texts = [f"{metrics.split_name(r['tag'])}. {r['label']}. {r['doc']}" for r in rows]
        key = hashlib.sha256("\n".join(texts).encode()).hexdigest()
        saved = np.load(CACHE) if os.path.exists(CACHE) else None
        if saved is not None and str(saved["key"]) == key:
            vectors = saved["vectors"]
        else:
            vectors = embed(texts)
            np.savez(CACHE, key=key, vectors=vectors)
        _tags = rows, vectors
    return _tags


def search(question, k=10):
    """The k tags whose meaning is closest to the question, best first."""
    rows, vectors = load_tags()
    scores = vectors @ embed([PREFIX + question])[0]      # length 1, so this product = cosine similarity
    return [rows[i] for i in np.argsort(-scores, kind="stable")[:k]]


def hybrid(question, k=10):
    """Vector and keyword results taking turns: each finds tags the other misses."""
    return metrics.alternate(search(question, k), metrics.search(question, k), k)
