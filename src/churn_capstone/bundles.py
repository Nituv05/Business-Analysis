"""Leader-owned model persistence: joblib artifact plus a verified JSON manifest.

joblib/pickle can execute code when loaded, so the loader only opens artifacts
whose SHA-256 matches the manifest written by this pipeline. Never load bundles
downloaded from people or places outside the team repository workflow.
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import sklearn

from .contracts import CONTRACT_VERSION, FEATURE_COLUMNS, BundleManifest


def _sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _minor(version: str) -> str:
    return ".".join(version.split(".")[:2])


def save_bundle(directory, kind, model, *, model_version, mode, feature_columns, data_version,
                threshold=None, segment_map=None, metrics=None) -> dict:
    """Write `<kind>.joblib` and `<kind>.json`; return the manifest dict."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    unknown = sorted(set(feature_columns) - set(FEATURE_COLUMNS))
    if unknown:
        raise ValueError(f"Unknown feature columns: {unknown}")
    artifact = directory / f"{kind}.joblib"
    joblib.dump(model, artifact)
    estimator = getattr(model, "steps", [[None, model]])[-1][1]
    manifest = BundleManifest(
        contract_version=CONTRACT_VERSION, kind=kind, model_version=model_version, mode=mode,
        estimator=type(estimator).__name__, feature_columns=list(feature_columns),
        artifact=artifact.name, sha256=_sha256(artifact), sklearn_version=sklearn.__version__,
        data_version=data_version, trained_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        threshold=threshold, segment_map=segment_map, metrics=metrics or {},
    ).model_dump()
    (directory / f"{kind}.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def load_bundle(directory, kind):
    """Validate manifest, checksum and library version, then load the model."""
    directory = Path(directory)
    raw = json.loads((directory / f"{kind}.json").read_text(encoding="utf-8"))
    if raw.get("contract_version") != CONTRACT_VERSION:
        raise ValueError(f"{kind}: incompatible contract version {raw.get('contract_version')}")
    manifest = BundleManifest.model_validate(raw)
    if manifest.kind != kind:
        raise ValueError(f"{kind}: manifest describes a {manifest.kind}")
    unknown = sorted(set(manifest.feature_columns) - set(FEATURE_COLUMNS))
    if unknown:
        raise ValueError(f"{kind}: unknown feature columns {unknown}")
    artifact = directory / manifest.artifact
    if _sha256(artifact) != manifest.sha256:
        raise ValueError(f"{kind}: artifact checksum does not match manifest")
    if _minor(manifest.sklearn_version) != _minor(sklearn.__version__):
        raise ValueError(f"{kind}: trained with scikit-learn {manifest.sklearn_version}, "
                         f"runtime has {sklearn.__version__}")
    return joblib.load(artifact), manifest.model_dump()
