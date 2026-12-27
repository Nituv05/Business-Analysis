"""Leader-owned joins and artifact loading. Never depend on output row order."""
import json
from pathlib import Path

from .bundles import load_bundle
from .classification import SklearnClassifier
from .ood import check_ood, load_ood_profile, route
from .contracts import FeatureRow, RiskRow, SegmentProfile, SegmentRow, read_table, same_customers, validate_table
from .segmentation import SklearnSegmenter


def write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def predict(features, classifier, segmenter, profiles):
    validate_table(features, FeatureRow)
    validate_table(profiles, SegmentProfile)
    risks = validate_table(classifier.predict_risk(features.copy()), RiskRow)
    segments = validate_table(segmenter.assign_segments(features.copy()), SegmentRow)
    same_customers(features, risks)
    same_customers(features, segments)
    if not set(segments.segment_id).issubset(set(profiles.segment_id)):
        raise ValueError("Unknown segment ID: no segment profile available")
    merged = features[["customer_id"]].merge(risks, on="customer_id", validate="one_to_one")
    merged = merged.merge(segments, on="customer_id", validate="one_to_one")
    same_customers(features, merged)
    return merged


def load_runtime(directory):
    """Load both verified bundles and segment profiles; fail loudly on any mismatch."""
    directory = Path(directory)
    model, classifier_manifest = load_bundle(directory, "classifier")
    classifier = SklearnClassifier(model, classifier_manifest["feature_columns"],
                                   classifier_manifest["model_version"])
    model, segmenter_manifest = load_bundle(directory, "segmenter")
    if not segmenter_manifest.get("segment_map"):
        raise ValueError("segmenter: manifest needs a segment_map")
    segmenter = SklearnSegmenter(model, segmenter_manifest["feature_columns"],
                                 segmenter_manifest["segment_map"], segmenter_manifest["model_version"])
    profiles = read_table(directory / "segment_profiles.csv", SegmentProfile)
    if set(segmenter_manifest["segment_map"].values()) - set(profiles.segment_id):
        raise ValueError("segmenter: every mapped segment needs a profile")
    if classifier_manifest["mode"] != segmenter_manifest["mode"]:
        raise ValueError("Classifier and segmenter come from different modes (demo vs real)")
    return {
        "classifier": classifier, "segmenter": segmenter, "profiles": profiles,
        "mode": classifier_manifest["mode"],
        "threshold": classifier_manifest["threshold"],
        "versions": {"classifier": classifier_manifest["model_version"],
                     "segmenter": segmenter_manifest["model_version"]},
        "manifests": {"classifier": classifier_manifest, "segmenter": segmenter_manifest},
        "ood_profile": load_ood_profile(directory, classifier_manifest["model_version"]),
    }


def score_with_policy(features, runtime):
    """Score, segment, check OOD and route each customer (API, dashboard and monitoring)."""
    output = predict(features, runtime["classifier"], runtime["segmenter"], runtime["profiles"])
    checks = check_ood(features, runtime["ood_profile"])
    output = output.merge(checks, on="customer_id", validate="one_to_one")
    output["at_risk"] = output.risk_score >= runtime["threshold"]
    output["route"] = [route(r, o) for r, o in zip(output.at_risk, output.ood)]
    return output
