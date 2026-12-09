import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from time import perf_counter

import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, precision_recall_fscore_support
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion

from app.analysis.model import dependencies, export_artifact, load_artifact, vectorizer
from app.analysis.preprocess import FEATURE_VERSION, model_text

SEED = 42
NEAR_THRESHOLD = 0.90
LABELS = {"ham": 0, "spam": 1}
MODELS = ("logistic-word", "logistic-word-char", "complement_nb-word")


def read_dataset(data: bytes):
    rows = defaultdict(list)
    original = Counter()
    dropped = Counter()
    for line in data.decode("utf-8-sig").splitlines():
        label, sep, text = line.partition("\t")
        if not line.strip():
            dropped["empty"] += 1
            continue
        if not sep or label not in LABELS:
            raise ValueError("Expected a ham or spam label and a tab-delimited message.")
        original[label] += 1
        safe = model_text(text).strip()
        if not safe or len(safe) > 8000:
            dropped["empty_or_oversize"] += 1
            continue
        rows[safe.casefold()].append((safe, LABELS[label]))
    texts, labels = [], []
    for variants in rows.values():
        if len({label for _, label in variants}) > 1:
            dropped["conflicting"] += len(variants)
            continue
        text, label = variants[0]
        texts.append(text)
        labels.append(label)
        dropped["duplicate"] += len(variants) - 1
    return texts, np.asarray(labels, dtype=int), dict(original), dict(dropped)


def group_near_duplicates(texts):
    signature = [re.sub(r"\d+", " numeric ", text.casefold()) for text in texts]
    vectors = HashingVectorizer(
        analyzer="char_wb",
        ngram_range=(3, 4),
        n_features=2**17,
        binary=True,
        alternate_sign=False,
        norm="l2",
    ).transform(signature)
    parent = list(range(len(texts)))

    def root(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    for begin in range(0, len(texts), 128):
        similarity = (vectors[begin : begin + 128] @ vectors.T).tocoo()
        for row, column in zip(
            similarity.row[similarity.data >= NEAR_THRESHOLD],
            similarity.col[similarity.data >= NEAR_THRESHOLD],
            strict=True,
        ):
            index = begin + int(row)
            if column > index:
                parent[root(int(column))] = root(index)
    return np.asarray([root(i) for i in range(len(texts))])


def split_indexes(labels, groups):
    outer = StratifiedGroupKFold(n_splits=5, shuffle=True, random_state=SEED)
    pool, test = next(outer.split(labels, labels, groups))
    inner = StratifiedGroupKFold(n_splits=4, shuffle=True, random_state=SEED)
    train, validation = next(inner.split(labels[pool], labels[pool], groups[pool]))
    return {"train": pool[train], "validation": pool[validation], "test": test}


def metrics(y, predictions):
    p, r, f, support = precision_recall_fscore_support(
        y, predictions, labels=[0, 1], zero_division=0
    )
    matrix = confusion_matrix(y, predictions, labels=[0, 1]).tolist()
    return {
        "accuracy": float(accuracy_score(y, predictions)),
        "precision": float(p[1]),
        "recall": float(r[1]),
        "f1": float(f[1]),
        "confusion_matrix": matrix,
        "false_positives": matrix[0][1],
        "false_negatives": matrix[1][0],
        "support": {"ham": int(support[0]), "spam": int(support[1])},
        "per_class": {
            label: {"precision": float(p[i]), "recall": float(r[i]), "f1": float(f[i])}
            for label, i in LABELS.items()
        },
    }


def fit_candidate(name, texts, labels):
    algorithm = "complement_nb" if name.startswith("complement_nb") else "logistic"
    names = ("word", "char") if name.endswith("-char") else ("word",)
    features = FeatureUnion([(kind, vectorizer(kind)) for kind in names])
    estimator = (
        ComplementNB(alpha=0.5)
        if algorithm == "complement_nb"
        else LogisticRegression(C=4.0, class_weight="balanced", max_iter=400, random_state=SEED)
    )
    start = perf_counter()
    estimator.fit(features.fit_transform(texts), labels)
    return features, estimator, algorithm, perf_counter() - start


def evaluate_saved(saved, holdout, labels):
    matrix = saved.features.transform(holdout)
    predictions = saved.classifier.predict(matrix)
    result = metrics(labels, predictions)
    latency = []
    no_features = 0
    for text in holdout:
        start = perf_counter()
        try:
            saved.predict(text)
        except ValueError:
            no_features += 1
        latency.append(1000 * (perf_counter() - start))
    result["inference_ms"] = {
        "median": float(np.median(latency)),
        "p95": float(np.percentile(latency, 95)),
        "samples": len(latency),
    }
    result["no_vocabulary_matches"] = no_features
    # Aggregate measured errors without redistributing underlying corpus messages.
    result["error_lengths"] = {
        code: {
            "short_60_or_less": sum(
                len(holdout[i]) <= 60
                for i in range(len(labels))
                if labels[i] == truth and predictions[i] == guess
            ),
            "longer_than_60": sum(
                len(holdout[i]) > 60
                for i in range(len(labels))
                if labels[i] == truth and predictions[i] == guess
            ),
        }
        for code, truth, guess in (("false_positive", 0, 1), ("false_negative", 1, 0))
    }
    return result


def execute(dataset: Path, artifact: Path, *, evaluate_only=False):
    data = dataset.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    texts, labels, raw_counts, removed = read_dataset(data)
    groups = group_near_duplicates(texts)
    # Near-identical groups with inconsistent labels are inappropriate evaluation targets.
    group_labels = defaultdict(set)
    for group, label in zip(groups, labels, strict=True):
        group_labels[int(group)].add(int(label))
    keep = [i for i, group in enumerate(groups) if len(group_labels[int(group)]) == 1]
    removed["near_conflicting"] = len(texts) - len(keep)
    texts, labels, groups = [texts[i] for i in keep], labels[keep], groups[keep]
    split = split_indexes(labels, groups)
    samples = {name: [texts[i] for i in ids] for name, ids in split.items()}
    split_sets = [set(groups[ids]) for ids in split.values()]
    if any(a & b for i, a in enumerate(split_sets) for b in split_sets[i + 1 :]):
        raise RuntimeError("Dataset groups overlap across splits.")
    report = {
        "dataset_sha256": digest,
        "original_counts": raw_counts,
        "removed": removed,
        "records_after_preprocessing": len(texts),
        "groups": len(set(groups)),
        "near_duplicate_threshold": NEAR_THRESHOLD,
        "seed": SEED,
        "pipeline": FEATURE_VERSION,
        "versions": dependencies(),
        "splits": {
            name: {
                "total": len(ids),
                "ham": int(sum(labels[ids] == 0)),
                "spam": int(sum(labels[ids] == 1)),
                "groups": len(set(groups[ids])),
                "index_sha256": hashlib.sha256(",".join(map(str, ids)).encode()).hexdigest(),
            }
            for name, ids in split.items()
        },
    }
    if not evaluate_only:
        candidates = {}
        best_f1 = -1.0
        for name in MODELS:
            vector, classifier, algorithm, elapsed = fit_candidate(
                name, samples["train"], labels[split["train"]]
            )
            validation = metrics(
                labels[split["validation"]],
                classifier.predict(vector.transform(samples["validation"])),
            )
            candidates[name] = {"validation": validation, "train_seconds": elapsed}
            if validation["f1"] > best_f1:
                best = (vector, classifier, algorithm, name)
                best_f1 = validation["f1"]
        vector, classifier, algorithm, name = best
        sha, size = export_artifact(vector, classifier, algorithm, digest, artifact)
        report.update(
            candidates=candidates, selected=name, artifact_sha256=sha, artifact_bytes=size
        )
    saved = load_artifact(artifact)
    if saved.dataset_sha256 != digest:
        raise ValueError("Held-out evaluation requires the training dataset version.")
    report["model_version"] = saved.version
    if not evaluate_only:
        native = classifier.predict(vector.transform(samples["test"]))
        portable = saved.classifier.predict(saved.features.transform(samples["test"]))
        if not np.array_equal(native, portable):
            raise RuntimeError("Portable model inference differs from the selected model.")
    report["test"] = evaluate_saved(saved, samples["test"], labels[split["test"]])
    return report


def main():
    parser = argparse.ArgumentParser(description="Train or evaluate the offline SMS spam model.")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--artifact", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--evaluate-only", action="store_true")
    options = parser.parse_args()
    report = execute(options.dataset, options.artifact, evaluate_only=options.evaluate_only)
    options.report.parent.mkdir(parents=True, exist_ok=True)
    options.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"model_version": report["model_version"], "test": report["test"]}, indent=2))


if __name__ == "__main__":
    main()
