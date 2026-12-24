from collections import Counter

from triage.classifier import EmailClassifier, evaluate
from triage.data_gen import CATEGORIES, generate_emails


def test_dataset_is_seeded_and_balanced():
    a, b = generate_emails(seed=7), generate_emails(seed=7)
    assert a == b
    assert len(a) == 480
    assert Counter(e["category"] for e in a) == {c: 80 for c in CATEGORIES}
    assert generate_emails(seed=8) != a


def test_split_is_stratified_and_disjoint():
    emails = generate_emails(seed=42)
    test = [e for e in emails if e["split"] == "test"]
    assert Counter(e["category"] for e in test) == {c: 24 for c in CATEGORIES}
    assert len({e["id"] for e in emails}) == len(emails)


def test_only_fictional_domains():
    for e in generate_emails(seed=42):
        assert e["from_email"].endswith(".example")


def test_classifier_beats_baseline_on_test_split():
    emails = generate_emails(seed=42)
    train = [e for e in emails if e["split"] == "train"]
    test = [e for e in emails if e["split"] == "test"]
    model = EmailClassifier().fit(train)
    preds = [p for p, _ in model.predict(test)]
    m = evaluate([e["category"] for e in test], preds, CATEGORIES)
    assert m["accuracy"] > 0.85 and m["macro_f1"] > 0.85
    assert sum(map(sum, m["confusion_matrix"])) == len(test)
    # confidences are proper probabilities
    assert all(0 < c <= 1 for _, c in model.predict(test))
