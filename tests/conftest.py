import json
from pathlib import Path

import pytest

from churn_capstone.cli import STAGES, run_stage
from churn_capstone.contracts import FeatureRow, LabelRow, read_table


@pytest.fixture(scope="session")
def config():
    return json.loads(Path("configs/demo.json").read_text())


@pytest.fixture(scope="session")
def demo_dir(tmp_path_factory, config):
    """Full pipeline on the fictional fixture, shared by the whole session (read-only)."""
    directory = tmp_path_factory.mktemp("demo")
    for stage in STAGES:
        run_stage(stage, directory, config)
    return directory


@pytest.fixture
def features(demo_dir):
    return read_table(demo_dir / "features.csv", FeatureRow)


@pytest.fixture
def labels(demo_dir):
    return read_table(demo_dir / "labels_clean.csv", LabelRow)
