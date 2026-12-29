# Vector search needs the downloaded model, so these tests are skipped in CI (see src/vectors.py for the setup).
import os

import pytest

for package in ("numpy", "onnxruntime", "tokenizers"):
    pytest.importorskip(package)
import vectors

pytestmark = pytest.mark.skipif(not os.path.exists(f"{vectors.MODEL_DIR}/model.onnx"), reason="model not downloaded")


def found(search, question, k=15):
    return [row["tag"] for row in search(question, k)]


def test_every_tag_has_a_vector_of_length_one():
    rows, tag_vectors = vectors.load_tags()
    assert tag_vectors.shape == (len(rows), 384)
    assert abs((tag_vectors ** 2).sum(axis=1) - 1).max() < 1e-4


def test_vector_search_finds_a_synonym():
    # SEC calls it "credit loss expense"; keyword search ranks it 74th
    assert found(vectors.search, "How much bad debt expense did Masimo record?")[0] == "ProvisionForDoubtfulAccounts"


def test_hybrid_keeps_what_only_keyword_search_finds():
    question = "What was Boston Scientific's operating income in the quarter ended September 30, 2025?"
    assert "OperatingIncomeLoss" not in found(vectors.search, question)
    assert "OperatingIncomeLoss" in found(vectors.hybrid, question)
