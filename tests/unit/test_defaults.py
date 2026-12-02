import ast
from pathlib import Path

from harbor_research_runner import defaults


def test_defaults_imports_nothing():
    tree = ast.parse(Path(defaults.__file__).read_text(encoding="utf-8"))

    assert not [node for node in ast.walk(tree) if isinstance(node, ast.Import | ast.ImportFrom)]
