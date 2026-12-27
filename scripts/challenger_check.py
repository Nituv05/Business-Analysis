"""Champion/challenger gate: should a newly trained model replace the served one?

Usage:
    python scripts/challenger_check.py --champion deploy/artifacts \
        --challenger artifacts/project --batch artifacts/project/batches/batch_01_stable

Both models score the same labelled customers (a recent labelled batch that
neither model was selected on). The challenger is promoted only if every gate
in churn_capstone.lifecycle.GATES passes; the decision is written as JSON next
to the challenger so it can be reviewed before scripts/build_deploy_bundle.py.
"""
import argparse
import json
from pathlib import Path

from churn_capstone.contracts import FeatureRow, LabelRow, read_table
from churn_capstone.lifecycle import challenger_check, load_classifier


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--champion", default="deploy/artifacts")
    parser.add_argument("--challenger", default="artifacts/project")
    parser.add_argument("--batch", default="artifacts/project/batches/batch_01_stable")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    batch = Path(args.batch)
    features = read_table(batch / "features.csv", FeatureRow)
    labels = read_table(batch / "labels.csv", LabelRow)
    result = challenger_check(load_classifier(args.champion), load_classifier(args.challenger), features, labels)
    out = Path(args.out or Path(args.challenger) / "challenger_check.json")
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    for name, gate in result["gates"].items():
        print(f"{name:20s} {gate['value']:+.4f}  {'pass' if gate['passed'] else 'FAIL'}")
    print(f"decision: {result['decision']}  ({result['champion']} vs {result['challenger']})")


if __name__ == "__main__":
    main()
