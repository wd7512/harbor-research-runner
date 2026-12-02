import ast
from pathlib import Path

from harbor_research_runner import defaults


def test_defaults_imports_nothing():
    tree = ast.parse(Path(defaults.__file__).read_text(encoding="utf-8"))

    assert not [node for node in ast.walk(tree) if isinstance(node, ast.Import | ast.ImportFrom)]


def test_set_aside_cap_defaults_to_twice_the_repetitions():
    assert defaults.job_max_set_asides_per_slot(3) == 6


def test_empty_container_defaults_are_fresh_on_every_call():
    first = defaults.task_environment()
    first["memory_mb"] = 1

    assert defaults.task_environment() == {}
    assert defaults.metadata_tasks() is not defaults.metadata_tasks()
