import hashlib
from pathlib import Path

import numpy as np
import pytest

from app.analysis.model import export_artifact, load_artifact
from app.analysis.scanner import Scanner
from app.analysis.training import fit_candidate, group_near_duplicates, read_dataset, split_indexes
from app.schemas.messages import MessageInput


def test_dataset_normalization_missing_duplicates_and_conflicts():
    raw = b"ham\tSee you later\nham\t See  you later \nspam\tCall this number\n"
    raw += b"ham\tCall this number\nspam\t\n"
    messages, labels, raw_counts, removed = read_dataset(raw)
    assert messages == ["See you later"] and labels.tolist() == [0]
    assert raw_counts == {"ham": 3, "spam": 2}
    assert removed == {"empty_or_oversize": 1, "duplicate": 1, "conflicting": 2}
    with pytest.raises(ValueError):
        read_dataset(b"incorrect\tmessage")


def test_template_groups_and_reproducible_disjoint_splits():
    groups = group_near_duplicates(
        [
            "Please call to confirm appointment 3210",
            "Please call to confirm appointment 7390",
            "We went hiking yesterday",
        ]
    )
    assert groups[0] == groups[1] != groups[2]
    labels = np.tile([0, 1], 40)
    groups = np.repeat(np.arange(40), 2)
    split = split_indexes(labels, groups)
    second = split_indexes(labels, groups)
    assert all(np.array_equal(split[name], second[name]) for name in split)
    sets = [set(groups[indices]) for indices in split.values()]
    assert len(set.union(*sets)) == sum(map(len, sets)) == 40


@pytest.mark.parametrize("variant", ["logistic-word-char", "complement_nb-word"])
def test_trained_model_export_matches_predictions_and_rejects_corruption(
    tmp_path, variant, monkeypatch
):
    # This is a small synthetic pipeline test. Production evaluation uses the UCI holdout.
    samples = [
        "meet me at lunch",
        "see you later today",
        "we can go for dinner",
        "claim a free prize now",
        "click to claim your prize",
        "free voucher click now",
    ]
    tfidf, estimator, algorithm, _ = fit_candidate(variant, samples, np.array([0, 0, 0, 1, 1, 1]))
    artifact = tmp_path / "model.json"
    digest, size = export_artifact(
        tfidf, estimator, algorithm, hashlib.sha256(b"test fixture").hexdigest(), artifact
    )
    assert (
        digest == hashlib.sha256(artifact.read_bytes()).hexdigest()
        and size == artifact.stat().st_size
    )
    loaded = load_artifact(artifact)
    original = estimator.predict(tfidf.transform(samples)).tolist()
    assert [int(loaded.predict(text)[0] == "spam") for text in samples] == original
    scanner = Scanner(artifact)
    assert (
        scanner.analyze(
            MessageInput(source="sms", text="Click to claim your free prize now")
        ).modelEvidence.status
        == "available"
    )
    assert (
        scanner.analyze(MessageInput(source="sms", text="तुरंत पैसे भेजो")).modelEvidence.status
        == "not_evaluated"
    )

    def fail(*args):
        raise RuntimeError("internal inference failure")

    monkeypatch.setattr(type(loaded), "predict", fail)
    assert (
        scanner.analyze(
            MessageInput(source="sms", text="Click now to claim your prize")
        ).modelEvidence.status
        == "unavailable"
    )
    artifact.write_bytes(artifact.read_bytes() + b"\n")
    assert Scanner(artifact).availability()["status"] == "unavailable"
    assert Scanner(Path("missing-model.json")).availability()["status"] == "unavailable"
