import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import scipy
import sklearn
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion

from app.analysis.preprocess import FEATURE_VERSION, model_text

ARTIFACT_FORMAT = 1
MAX_ARTIFACT_BYTES = 12_000_000
FEATURES = {
    "word": {"analyzer": "word", "ngram_range": (1, 2), "max_features": 15_000},
    "char": {"analyzer": "char_wb", "ngram_range": (3, 5), "max_features": 30_000},
}


def dependencies() -> dict[str, str]:
    return {
        "scikit-learn": sklearn.__version__,
        "numpy": np.__version__,
        "scipy": scipy.__version__,
    }


def vectorizer(name: str, **kwargs) -> TfidfVectorizer:
    return TfidfVectorizer(**FEATURES[name], sublinear_tf=True, **kwargs)


@dataclass(frozen=True)
class SpamModel:
    features: FeatureUnion
    classifier: LogisticRegression | ComplementNB
    version: str
    dataset_sha256: str
    algorithm: str

    def predict(self, text: str) -> tuple[str, float]:
        matrix = self.features.transform([model_text(text)])
        if matrix.nnz == 0:
            raise ValueError("The model vocabulary did not match the message.")
        label = int(self.classifier.predict(matrix)[0])
        return ("spam" if label else "ham", float(self.classifier.predict_proba(matrix)[0, 1]))


def export_artifact(feature_union, classifier, algorithm, dataset_sha, path):
    vocabularies = []
    for name, transformer in feature_union.transformer_list:
        vocabulary = [""] * len(transformer.vocabulary_)
        for term, index in transformer.vocabulary_.items():
            vocabulary[index] = term
        vocabularies.append({"name": name, "terms": vocabulary, "idf": transformer.idf_.tolist()})
    if algorithm == "logistic":
        parameters = {
            "coef": classifier.coef_.tolist(),
            "intercept": classifier.intercept_.tolist(),
        }
    else:
        parameters = {
            "feature_log_prob": classifier.feature_log_prob_.tolist(),
            "class_log_prior": classifier.class_log_prior_.tolist(),
        }
    doc = {
        "format": ARTIFACT_FORMAT,
        "pipeline": FEATURE_VERSION,
        "versions": dependencies(),
        "dataset_sha256": dataset_sha,
        "algorithm": algorithm,
        "vectorizers": vocabularies,
        "parameters": parameters,
    }
    data = json.dumps(doc, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()
    if len(data) > MAX_ARTIFACT_BYTES:
        raise ValueError("The model exceeds the artifact size limit.")
    digest = hashlib.sha256(data).hexdigest()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)
    path.with_suffix(".sha256").write_text(digest + "\n", encoding="ascii")
    return digest, len(data)


def array(value, shape):
    result = np.asarray(value, dtype=float)
    if result.shape != shape or not np.isfinite(result).all():
        raise ValueError("Invalid model parameter shape.")
    return result


def load_artifact(path: Path) -> SpamModel:
    with path.open("rb") as file:
        raw = file.read(MAX_ARTIFACT_BYTES + 1)
    if len(raw) > MAX_ARTIFACT_BYTES:
        raise ValueError("The model exceeds the artifact size limit.")
    with path.with_suffix(".sha256").open(encoding="ascii") as file:
        expected = file.read(80).strip()
    digest = hashlib.sha256(raw).hexdigest()
    if digest != expected:
        raise ValueError("The model checksum does not match.")
    payload = json.loads(raw)
    if (
        payload["format"] != ARTIFACT_FORMAT
        or payload["pipeline"] != FEATURE_VERSION
        or payload["versions"] != dependencies()
        or not re.fullmatch(r"[a-f0-9]{64}", payload["dataset_sha256"])
    ):
        raise ValueError("The model pipeline or dependency versions do not match.")
    vectors = payload["vectorizers"]
    names = [row["name"] for row in vectors]
    if names not in (["word"], ["word", "char"]):
        raise ValueError("Unrecognized vectorizer selection.")
    transformers = []
    total = 0
    for name, record in zip(names, vectors, strict=True):
        terms = record["terms"]
        if (
            not isinstance(terms, list)
            or not 0 < len(terms) <= FEATURES[name]["max_features"]
            or any(not isinstance(term, str) or not 0 < len(term) <= 256 for term in terms)
            or len(set(terms)) != len(terms)
        ):
            raise ValueError("Invalid model vocabulary.")
        tfidf = vectorizer(name, vocabulary={term: index for index, term in enumerate(terms)})
        tfidf.idf_ = array(record["idf"], (len(terms),))
        transformers.append((name, tfidf))
        total += len(terms)
    params = payload["parameters"]
    algorithm = payload["algorithm"]
    if algorithm == "logistic":
        classifier = LogisticRegression()
        classifier.coef_ = array(params["coef"], (1, total))
        classifier.intercept_ = array(params["intercept"], (1,))
    elif algorithm == "complement_nb":
        classifier = ComplementNB()
        classifier.feature_log_prob_ = array(params["feature_log_prob"], (2, total))
        classifier.class_log_prior_ = array(params["class_log_prior"], (2,))
    else:
        raise ValueError("Unrecognized classifier.")
    classifier.n_features_in_ = total
    classifier.classes_ = np.array([0, 1])
    return SpamModel(
        FeatureUnion(transformers),
        classifier,
        f"sms-spam-{digest[:12]}",
        payload["dataset_sha256"],
        algorithm,
    )
