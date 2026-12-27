"""Pipeline stages; all paths are relative to the current working directory.

`churn demo` runs every stage on a fictional Kaggle-shaped fixture (CI, no data
needed). `churn run --config configs/project.json` runs the same stages on the
real Kaggle extract in data/raw/. Stages can also run one at a time.
"""
import argparse
import json
from pathlib import Path

import pandas as pd

from . import analysis, classification, data, features, monitoring, ood, preprocessing, segmentation
from .bundles import save_bundle
from .contracts import CONTRACT_VERSION, FeatureRow, LabelRow, SplitRow, read_table
from .integration import load_runtime, predict, write_json
from .synthetic_v3 import generate_bank_tables

STAGES = ("data", "behavior", "features", "split", "eda", "classifier", "segmentation",
          "predict", "monitor")
TABLES = ("product_holding", "customer_snapshot", "transaction_month", "digital_month",
          "service_case")


def _model_version(kind, config, data_version):
    return f"{kind}-{config['mode']}-{data_version.split('-')[1]}-{config[f'{kind}_tag']}"


def _data_version(directory):
    return json.loads((directory / "manifest.json").read_text(encoding="utf-8"))["data_version"]


def run_stage(stage, directory, config):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    if config.get("contract_version") != CONTRACT_VERSION or config.get("mode") not in ("demo", "real"):
        raise ValueError("Config must name contract_version 2.0 and mode demo or real")
    if stage == "data":
        if config["mode"] == "demo":
            raw_path = directory / "raw_fixture.csv"
            data.generate_demo_raw(config["seed"], config["n_customers"]).to_csv(raw_path, index=False)
        else:
            raw_path = Path(config["raw_path"])
        preprocessing.preprocess_kaggle_churn(
            raw_path, directory, {"preprocessing_version": preprocessing.PREPROCESSING_VERSION})
        return
    if stage == "behavior":
        customers = pd.read_csv(directory / "customers_clean.csv", dtype={"customer_id": "string"})
        tables = generate_bank_tables(customers, seed=config["behavior_seed"])
        (directory / "behavior").mkdir(exist_ok=True)
        for name, frame in tables.items():
            frame.to_csv(directory / "behavior" / f"{name}.csv", index=False)
        return
    if stage == "features":
        customers = pd.read_csv(directory / "customers_clean.csv", dtype={"customer_id": "string"})
        tables = {name: pd.read_csv(directory / "behavior" / f"{name}.csv",
                                    dtype={"customer_id": "string"}) for name in TABLES}
        frame = features.build_features(customers.drop(columns="source_type"), tables)
        frame.to_csv(directory / "features.csv", index=False)
        return
    labels = read_table(directory / "labels_clean.csv", LabelRow)
    if stage == "split":
        features.make_split(labels, config["split_seed"]).to_csv(directory / "split.csv", index=False)
        return
    frame = read_table(directory / "features.csv", FeatureRow)
    split = read_table(directory / "split.csv", SplitRow)
    train, valid = features.subset(frame, split, "train"), features.subset(frame, split, "validation")
    data_version = _data_version(directory)
    if stage == "eda":
        write_json(directory / "eda_summary.json", analysis.summarize(frame, labels))
        return
    if stage == "classifier":
        spec = config.get("classifier_model", {"kind": "logistic_regression"})
        feature_set = spec.get("feature_set", "profile_behaviour")
        columns = classification.FEATURE_SETS[feature_set]
        model = classification.train_model(train, labels, spec["kind"], spec.get("params"), columns,
                                           seed=config["seed"],
                                           derived=feature_set in classification.DERIVED_FEATURE_SETS)
        y_valid = classification._aligned_labels(valid, labels)
        scores = classification.score(model, valid, columns)
        threshold = classification.choose_threshold(y_valid, scores)
        metrics = classification.evaluate(y_valid, scores, threshold)
        version = _model_version("classifier", config, data_version)
        save_bundle(directory, "classifier", model, model_version=version, mode=config["mode"],
                    feature_columns=columns, data_version=data_version,
                    threshold=threshold, metrics={f"val_{k}": v for k, v in metrics.items()})
        monitoring.freeze_reference(directory, train, version)
        ood.save_ood_profile(directory, ood.fit_ood_profile(train, version))
        write_json(directory / "classifier_metrics.json", {
            "split": "validation", "model_version": version, "metrics": metrics,
            "note": "Validation only. The test split is reserved for the final locked evaluation.",
        })
        return
    if stage == "segmentation":
        model, segment_map, columns, metrics = segmentation.train_segmenter(
            train, seed=config["segmentation_seed"])
        version = _model_version("segmenter", config, data_version)
        save_bundle(directory, "segmenter", model, model_version=version, mode=config["mode"],
                    feature_columns=columns, data_version=data_version, segment_map=segment_map,
                    metrics=metrics)
        assigner = segmentation.SklearnSegmenter(model, columns, segment_map, version)
        assignments = assigner.assign_segments(train)
        segmentation.describe_segments(assignments).to_csv(directory / "segment_profiles.csv", index=False)
        segmentation.segment_summary(train, assignments, labels).to_csv(
            directory / "segment_summary.csv", index=False)
        return
    runtime = load_runtime(directory)
    if stage == "predict":
        results = predict(frame, runtime["classifier"], runtime["segmenter"], runtime["profiles"])
        results.to_csv(directory / "predictions.csv", index=False)
        write_json(directory / "prediction_metadata.json", {
            "mode": runtime["mode"], "contract_version": CONTRACT_VERSION,
            "model_versions": runtime["versions"], "threshold": runtime["threshold"],
        })
        return
    if stage == "monitor":
        test = features.subset(frame, split, "test")
        monitoring.make_batches(directory, test, labels.loc[labels.customer_id.isin(test.customer_id)])
        monitoring.run_monitoring(directory, runtime, config.get("monitoring"),
                                  with_evidently=config.get("evidently", True))
        return
    raise ValueError(f"Unknown stage: {stage}")


def main():
    parser = argparse.ArgumentParser(description="Bank churn pipeline (contract 2.0)")
    parser.add_argument("stage", choices=("demo", "run", "preprocess", "segment-v2") + STAGES)
    parser.add_argument("--output", default=None)
    parser.add_argument("--config", default=None)
    args = parser.parse_args()
    default_config = "configs/demo.json" if args.stage in ("demo",) + STAGES else "configs/project.json"
    try:
        config = json.loads(Path(args.config or default_config).read_text(encoding="utf-8"))
        if args.stage == "preprocess":
            result = preprocessing.preprocess_kaggle_churn(
                Path(config["raw_path"]), Path(config["output_dir"]), config)
            print(f"[preprocess] passed: {result.rows_output} customers; version={result.version_id}")
            return
        if args.stage == "segment-v2":
            from . import segmentation_v2

            result = segmentation_v2.run_segmentation_v2(config)
            print(f"[segment-v2] passed: method={result.selected_method}; "
                  f"clusters={result.selected_clusters}; report={result.report_path}")
            return
        output = args.output or config["output_dir"]
        for stage in STAGES if args.stage in ("demo", "run") else [args.stage]:
            run_stage(stage, output, config)
            print(f"[{config['mode']}] {stage}: passed")
    except (ValueError, OSError, KeyError) as error:
        parser.exit(1, f"Pipeline failed: {error}\n")


if __name__ == "__main__":
    main()
