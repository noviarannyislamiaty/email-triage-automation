import copy
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from triage.data_gen import write_dataset  # noqa: E402
from triage.workflow import load_workflow, run_workflow  # noqa: E402


@pytest.fixture(scope="session")
def spec():
    return load_workflow(ROOT / "workflows" / "triage_workflow.yaml")


@pytest.fixture(scope="session")
def run_ctx(tmp_path_factory, spec):
    """Full workflow run on a freshly generated dataset in a temp dir."""
    base = tmp_path_factory.mktemp("proj")
    write_dataset(base / "data" / "emails.json", seed=42)
    return run_workflow(copy.deepcopy(spec), base_dir=base, output_dir=base / "outputs")
