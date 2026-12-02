import ast
from pathlib import Path

from harbor_research_runner import defaults


def test_defaults_imports_nothing():
    tree = ast.parse(Path(defaults.__file__).read_text(encoding="utf-8"))

    assert not [node for node in ast.walk(tree) if isinstance(node, ast.Import | ast.ImportFrom)]


def test_evidence_set_aside_cap_defaults_to_twice_repetitions():
    assert defaults.evidence_max_set_asides_per_slot(3) == 6
def test_run_max_set_asides_scales_with_repetitions():
    assert defaults.run_max_set_asides(3) == 6
