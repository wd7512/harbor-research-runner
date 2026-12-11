from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

import harbor_research_runner.harness.build as build_module

BUILD_DIR = Path(build_module.__file__).parent / "build"


@pytest.mark.parametrize("declaration", ['const version = "14.1.1"', 'const VERSION = "14.1.1"'])
def test_v1_recipe_reads_the_ripgrep_version_in_either_case(
    tmp_path: Path, declaration: str
) -> None:
    recipe = (BUILD_DIR / "Dockerfile.source").read_text()
    expression = recipe.split("RG_VERSION=$(sed -n '", 1)[1].split("'", 1)[0]
    source = tmp_path / "ripgrep.ts"
    source.write_text(f"{declaration}\n")

    result = subprocess.run(
        ["sed", "-n", expression, str(source)], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "14.1.1"
