"""TF-IDF + Logistic Regression email category classifier."""
from __future__ import annotations

import inspect
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.pipeline import FeatureUnion, Pipeline


def email_text(email: dict[str, Any]) -> str:
    """Text fed to the model: subject (repeated to up-weight it) plus body."""
    return f"{email['subject']} {email['subject']} {email['body']}"


@dataclass
class EmailClassifier:
    """Thin wrapper around a scikit-learn pipeline with word and char n-grams."""

    C: float = 4.0
    seed: int = 0

    def __post_init__(self) -> None:
        features = FeatureUnion([
            ("word", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True)),
            ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, sublinear_tf=True)),
        ])
        # scikit-learn >= 1.10 renames C to alpha (= 1/C); support both.
        reg = ({"alpha": 1.0 / self.C} if "alpha" in inspect.signature(LogisticRegression).parameters
               else {"C": self.C})
        self.pipeline = Pipeline([
            ("tfidf", features),
            ("lr", LogisticRegression(max_iter=2000, random_state=self.seed, **reg)),
        ])

    @property
    def classes_(self) -> list[str]:
        return list(self.pipeline.named_steps["lr"].classes_)

    def fit(self, emails: Sequence[dict[str, Any]]) -> "EmailClassifier":
        self.pipeline.fit([email_text(e) for e in emails], [e["category"] for e in emails])
        return self

    def predict_proba(self, emails: Sequence[dict[str, Any]]) -> np.ndarray:
        return self.pipeline.predict_proba([email_text(e) for e in emails])

    def predict(self, emails: Sequence[dict[str, Any]]) -> list[tuple[str, float]]:
        """Return ``(label, confidence)`` for each email."""
        proba = self.predict_proba(emails)
        classes = self.classes_
        return [(classes[int(i)], float(p[int(i)])) for p, i in zip(proba, proba.argmax(axis=1))]


def evaluate(y_true: Sequence[str], y_pred: Sequence[str], labels: Sequence[str]) -> dict[str, Any]:
    """Accuracy, macro-F1, per-class report and confusion matrix (rows = true)."""
    return {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, labels=list(labels), average="macro")), 4),
        "labels": list(labels),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=list(labels)).tolist(),
        "per_class": {k: {m: round(float(v), 4) for m, v in d.items()}
                      for k, d in classification_report(y_true, y_pred, labels=list(labels),
                                                        output_dict=True, zero_division=0).items()
                      if k in labels},
        "n": len(y_true),
    }
