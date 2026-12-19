# Contract v2 miniature fixtures

Three fictional customers from the demo pipeline (`configs/demo.json`, seed 42):
Kaggle-shaped profile attributes plus the synthetic six-month behaviour snapshot.
Risk and segment outputs come from the demo fixture models and match the HTTP
request/response examples. Segment profile counts describe the demo training split.

Use these fixtures to build your module without depending on another owner.
Regenerate with `python scripts/make_examples.py` whenever the contract changes,
and update tests in the same PR. Full-run artifacts belong in ignored `artifacts/`.
