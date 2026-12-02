import ast
from pathlib import Path

PACKAGE_ROOT = Path(__file__).parents[2] / "src" / "harbor_research_runner"


def _from_defaults(node: ast.expr) -> bool:
    if isinstance(node, ast.Call):
        node = node.func
    return (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Name)
        and node.value.id == "defaults"
    )


def _inline_defaults(source: str) -> list[int]:
    return [
        node.lineno
        for node in ast.walk(ast.parse(source))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "get"
        and len(node.args) >= 2
        and not _from_defaults(node.args[1])
    ]


def test_get_defaults_come_from_the_defaults_module():
    found = [
        f"{path.relative_to(PACKAGE_ROOT)}:{line}"
        for path in sorted(PACKAGE_ROOT.rglob("*.py"))
        if path.name != "defaults.py"
        for line in _inline_defaults(path.read_text(encoding="utf-8"))
    ]

    assert not found, "inline .get defaults (use defaults.py):\n" + "\n".join(found)


def test_the_rule_flags_inline_values_and_allows_defaults_and_fallbacks():
    source = "\n".join(
        [
            "a.get('k', 0)",
            "a.get('k', set())",
            "a.get('k', [])",
            "a.get('k', defaults.JOB_IMAGES)",
            "a.get('k', defaults.job_max_set_asides_per_slot(n))",
            "a.get('arch', arch)",
            "a.get('k')",
        ]
    )

    assert _inline_defaults(source) == [1, 2, 3, 6]
