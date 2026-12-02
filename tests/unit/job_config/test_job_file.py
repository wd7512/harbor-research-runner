import hashlib
from pathlib import Path

import pytest

from harbor_research_runner.harbor_adapter.commands import job_config, oracle_job_config
from harbor_research_runner.job_config.job_file import JobFileError, load_job, planned_slots


def write_job(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "job.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def valid_job() -> str:
    return """name: study
model: opencodego/mimo-v2.6-pro
repetitions: 2
concurrency: 1
task_order: as_listed
tasks:
  dataset: example/data
  include: [one, two]
  exclude: []
machine_check: checks/machine.json
arms:
  - {label: old, harness: opencode, commit: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa}
proxy: {host: 127.0.0.1, port: 8766, container_host: host.docker.internal}
limits: {}
"""


@pytest.mark.parametrize(
    "text",
    [
        valid_job().replace("limits: {}", "limits: {}\nunknown: true"),
        valid_job().replace("  dataset: example/data", "  dataset: example/data\n  extra: true"),
        valid_job().replace("label: old", "label: old, extra: true"),
        valid_job().replace("host: 127.0.0.1", "host: 127.0.0.1, extra: true"),
    ],
    ids=["top-level", "tasks", "arm", "proxy"],
)
def test_rejects_unknown_job_keys(tmp_path: Path, text: str) -> None:
    with pytest.raises(JobFileError, match="unknown"):
        load_job(write_job(tmp_path, text))


def test_job_file_preserves_memory_multiplier_overrides(tmp_path: Path) -> None:
    text = valid_job().replace(
        "limits: {}", "limits: {memory_warn_multiplier: 1.25, memory_kill_multiplier: 4}"
    )

    assert load_job(write_job(tmp_path, text)).limit_overrides == {
        "memory_warn_multiplier": 1.25,
        "memory_kill_multiplier": 4,
    }


def test_rejects_obsolete_swap_limit_with_replacement_name(tmp_path: Path) -> None:
    text = valid_job().replace("limits: {}", "limits: {max_swap_used_mb: 10}")

    with pytest.raises(JobFileError, match="max_swapped_out_pages"):
        load_job(write_job(tmp_path, text))


def test_rejects_obsolete_zero_billed_window_limit_with_replacement_name(tmp_path: Path) -> None:
    text = valid_job().replace("limits: {}", "limits: {zero_billed_window_s: 900}")

    with pytest.raises(
        JobFileError,
        match="limits.zero_billed_window_s was replaced by halt_after_consecutive_failed_requests",
    ):
        load_job(write_job(tmp_path, text))


def test_job_accepts_upstream_failure_streak_limit(tmp_path: Path) -> None:
    text = valid_job().replace("limits: {}", "limits: {halt_after_consecutive_failed_requests: 7}")

    assert load_job(write_job(tmp_path, text)).limit_overrides == {
        "halt_after_consecutive_failed_requests": 7
    }


def test_job_accepts_memory_reserve_limit(tmp_path: Path) -> None:
    text = valid_job().replace("limits: {}", "limits: {memory_reserve_mb: 2048}")

    job = load_job(write_job(tmp_path, text))

    assert job.limit_overrides["memory_reserve_mb"] == 2048


def test_job_rejects_retired_spare_memory_limit_with_reservation_guidance(tmp_path: Path) -> None:
    text = valid_job().replace("limits: {}", "limits: {min_spare_memory_mb: 2048}")

    with pytest.raises(JobFileError, match="reservation"):
        load_job(write_job(tmp_path, text))


def test_job_accepts_native_image_build_mode(tmp_path: Path) -> None:
    job = load_job(
        write_job(
            tmp_path,
            valid_job().replace(
                "  dataset: example/data", "  dataset: example/data\n  images: build"
            ),
        )
    )
    assert job.tasks.images == "build"


def test_job_accepts_no_host_ports_declaration(tmp_path: Path) -> None:
    text = valid_job().replace(
        "  dataset: example/data", "  dataset: example/data\n  host_ports: none"
    )

    assert load_job(write_job(tmp_path, text)).tasks.host_ports == "none"


def test_job_defaults_host_ports_to_unknown(tmp_path: Path) -> None:
    assert load_job(write_job(tmp_path, valid_job())).tasks.host_ports == "unknown"


def test_job_rejects_unknown_host_ports_declaration(tmp_path: Path) -> None:
    text = valid_job().replace(
        "  dataset: example/data", "  dataset: example/data\n  host_ports: some"
    )

    with pytest.raises(JobFileError, match="unknown.*none"):
        load_job(write_job(tmp_path, text))


def test_job_rejects_unknown_image_mode(tmp_path: Path) -> None:
    with pytest.raises(JobFileError, match="images"):
        load_job(
            write_job(
                tmp_path,
                valid_job().replace(
                    "  dataset: example/data", "  dataset: example/data\n  images: emulated"
                ),
            )
        )


@pytest.mark.parametrize("field", ["repetitions", "concurrency"])
@pytest.mark.parametrize("value", [0, -1, True, 1.5, "2"])
def test_rejects_invalid_positive_integer(tmp_path: Path, field: str, value: object) -> None:
    replacement = repr(value) if isinstance(value, str) else str(value)
    text = valid_job().replace(
        f"{field}: 2" if field == "repetitions" else f"{field}: 1",
        f"{field}: {replacement}",
    )
    with pytest.raises(JobFileError, match=field):
        load_job(write_job(tmp_path, text))


@pytest.mark.parametrize(
    "tasks",
    [
        "  include: []\n  exclude: []",
        "  dataset: d\n  path: p",
        "  dataset: d\n  git: {url: https://e, commit: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa}",
    ],
)
def test_requires_exactly_one_task_source(tmp_path: Path, tasks: str) -> None:
    with pytest.raises(JobFileError, match="exactly one"):
        original = "  dataset: example/data\n  include: [one, two]\n  exclude: []"
        load_job(write_job(tmp_path, valid_job().replace(original, tasks)))


@pytest.mark.parametrize("commit", ["A" * 40, "a" * 39, "g" * 40])
def test_rejects_invalid_arm_commit(tmp_path: Path, commit: str) -> None:
    text = valid_job().replace("a" * 40, commit)
    with pytest.raises(JobFileError, match="commit"):
        load_job(write_job(tmp_path, text))


def test_rejects_invalid_or_duplicate_arm_labels(tmp_path: Path) -> None:
    invalid = valid_job().replace("label: old", "label: Bad")
    with pytest.raises(JobFileError, match="label"):
        load_job(write_job(tmp_path, invalid))
    duplicated = valid_job().replace(
        "arms:\n  -", "arms:\n  - {label: old, harness: opencode, commit: " + "b" * 40 + "}\n  -"
    )
    with pytest.raises(JobFileError, match="unique"):
        load_job(write_job(tmp_path, duplicated))


def test_requires_at_least_one_arm(tmp_path: Path) -> None:
    with pytest.raises(JobFileError, match="at least one arm"):
        load_job(
            write_job(
                tmp_path,
                valid_job().replace(
                    "arms:\n  - {label: old, harness: opencode, commit: " + "a" * 40 + "}",
                    "arms: []",
                ),
            )
        )


def test_rejects_unknown_task_order(tmp_path: Path) -> None:
    with pytest.raises(JobFileError, match="task_order"):
        load_job(write_job(tmp_path, valid_job().replace("as_listed", "random")))


def test_rejects_non_string_task_order(tmp_path: Path) -> None:
    with pytest.raises(JobFileError, match="task_order"):
        load_job(write_job(tmp_path, valid_job().replace("as_listed", "[]")))


def test_resolves_machine_check_relative_to_job_file(tmp_path: Path) -> None:
    job_path = write_job(tmp_path, valid_job())
    assert load_job(job_path).machine_check == (tmp_path / "checks/machine.json").resolve()


def test_instruction_variants_load_with_relative_path_and_hashes(tmp_path: Path) -> None:
    variants = tmp_path / "variants.json"
    raw = b'{"task": {"original_sha256": "' + b"a" * 64 + b'", "text": "variant"}}'
    variants.write_bytes(raw)
    job_path = write_job(
        tmp_path,
        valid_job().replace(
            "commit: " + "a" * 40, "commit: " + "a" * 40 + ", instruction_variants: variants.json"
        ),
    )

    arm = load_job(job_path).arms[0]

    assert arm.instruction_variants == {"a" * 64: "variant"}
    assert arm.instruction_variants_sha256 == hashlib.sha256(raw).hexdigest()


@pytest.mark.parametrize(
    "content",
    [
        b"not json",
        b"[]",
        b'{"task": {"original_sha256": "' + b"a" * 64 + b'"}}',
        b'{"task": {"text": "x"}}',
        b'{"task": {"original_sha256": "' + b"a" * 64 + b'", "text": "x", "extra": 1}}',
        b'{"task": {"original_sha256": "' + b"A" * 64 + b'", "text": "x"}}',
        b'{"task": {"original_sha256": "' + b"a" * 63 + b'", "text": "x"}}',
        b'{"task": {"original_sha256": "' + b"a" * 64 + b'", "text": ""}}',
        b'{"a": {"original_sha256": "'
        + b"a" * 64
        + b'", "text": "x"}, "b": {"original_sha256": "'
        + b"a" * 64
        + b'", "text": "y"}}',
    ],
    ids=[
        "invalid-json",
        "not-object",
        "missing-text",
        "missing-sha",
        "extra-key",
        "uppercase-sha",
        "short-sha",
        "empty-text",
        "duplicate-sha",
    ],
)
def test_invalid_instruction_variants_raise_job_file_error(tmp_path: Path, content: bytes) -> None:
    (tmp_path / "variants.json").write_bytes(content)
    job_path = write_job(
        tmp_path,
        valid_job().replace(
            "commit: " + "a" * 40, "commit: " + "a" * 40 + ", instruction_variants: variants.json"
        ),
    )

    with pytest.raises(JobFileError):
        load_job(job_path)


def test_unreadable_instruction_variants_raise_job_file_error(tmp_path: Path) -> None:
    job_path = write_job(
        tmp_path,
        valid_job().replace(
            "commit: " + "a" * 40,
            "commit: " + "a" * 40 + ", instruction_variants: absent.json",
        ),
    )

    with pytest.raises(JobFileError, match="could not read instruction variants file"):
        load_job(job_path)


def test_resolves_relative_task_path_for_harbor_configs(tmp_path: Path) -> None:
    study = tmp_path / "a"
    tasks = tmp_path / "tasks"
    study.mkdir()
    (tasks / "example-task").mkdir(parents=True)
    job_path = study / "job.yaml"
    job_path.write_text(
        valid_job().replace("  dataset: example/data", "  path: ../tasks"), encoding="utf-8"
    )

    job = load_job(job_path)

    expected = str(tasks.resolve())
    assert job.tasks.path == expected
    assert job_config(job, ["example-task"], [], 1.0)["datasets"] == [
        {"path": expected, "task_names": ["example-task"]}
    ]
    assert oracle_job_config(job, ["example-task"], "oracle", "check")["datasets"] == [
        {"path": expected, "task_names": ["example-task"]}
    ]


def test_fake_arm_keeps_the_opaque_fake_mapping(tmp_path: Path) -> None:
    text = valid_job().replace(
        "  - {label: old, harness: opencode, commit: " + "a" * 40 + "}",
        "  - {label: fake, harness: fake, commit: "
        + "a" * 40
        + ", fake: {requests: 3, solve: false}}",
    )

    job = load_job(write_job(tmp_path, text))

    assert job.arms[0].harness == "fake"
    assert job.arms[0].fake == {"requests": 3, "solve": False}


def test_fake_block_is_opaque_to_the_job_parser(tmp_path: Path) -> None:
    text = valid_job().replace(
        "  - {label: old, harness: opencode, commit: " + "a" * 40 + "}",
        "  - {label: fake, harness: fake, commit: " + "a" * 40 + ", fake: {unknown_behavior: 1}}",
    )

    assert load_job(write_job(tmp_path, text)).arms[0].fake == {"unknown_behavior": 1}


def test_ordinary_arm_has_no_fake_block(tmp_path: Path) -> None:
    assert load_job(write_job(tmp_path, valid_job())).arms[0].fake is None


def test_arm_prompting_defaults_to_direct(tmp_path: Path) -> None:
    assert load_job(write_job(tmp_path, valid_job())).arms[0].prompting == "direct"


def test_opencode_arm_accepts_plan_first_prompting(tmp_path: Path) -> None:
    text = valid_job().replace(
        "label: old, harness: opencode, commit: " + "a" * 40,
        "label: old, harness: opencode, commit: " + "a" * 40 + ", prompting: plan-first",
    )

    assert load_job(write_job(tmp_path, text)).arms[0].prompting == "plan-first"


def test_opencode_arm_accepts_plan_continue_prompting(tmp_path: Path) -> None:
    text = valid_job().replace(
        "label: old, harness: opencode, commit: " + "a" * 40,
        "label: old, harness: opencode, commit: " + "a" * 40 + ", prompting: plan-continue",
    )

    assert load_job(write_job(tmp_path, text)).arms[0].prompting == "plan-continue"


def test_non_opencode_arm_rejects_plan_first_prompting(tmp_path: Path) -> None:
    text = valid_job().replace(
        "label: old, harness: opencode, commit: " + "a" * 40,
        "label: fake, harness: fake, commit: " + "a" * 40 + ", prompting: plan-first",
    )

    with pytest.raises(JobFileError, match="only allowed for the opencode harness"):
        load_job(write_job(tmp_path, text))


def test_non_opencode_arm_rejects_plan_continue_prompting(tmp_path: Path) -> None:
    text = valid_job().replace(
        "label: old, harness: opencode, commit: " + "a" * 40,
        "label: fake, harness: fake, commit: " + "a" * 40 + ", prompting: plan-continue",
    )

    with pytest.raises(JobFileError, match="only allowed for the opencode harness"):
        load_job(write_job(tmp_path, text))


def test_arm_rejects_unknown_prompting_value(tmp_path: Path) -> None:
    text = valid_job().replace(
        "label: old, harness: opencode, commit: " + "a" * 40,
        "label: old, harness: opencode, commit: " + "a" * 40 + ", prompting: staged",
    )

    with pytest.raises(JobFileError, match="prompting must be direct, plan-first or plan-continue"):
        load_job(write_job(tmp_path, text))


def test_fake_block_on_a_real_harness_is_rejected(tmp_path: Path) -> None:
    text = valid_job().replace(
        "  - {label: old, harness: opencode, commit: " + "a" * 40 + "}",
        "  - {label: old, harness: opencode, commit: " + "a" * 40 + ", fake: {requests: 3}}",
    )

    with pytest.raises(JobFileError, match="fake"):
        load_job(write_job(tmp_path, text))


def test_fake_block_must_be_a_mapping(tmp_path: Path) -> None:
    text = valid_job().replace(
        "  - {label: old, harness: opencode, commit: " + "a" * 40 + "}",
        "  - {label: fake, harness: fake, commit: " + "a" * 40 + ", fake: [1]}",
    )

    with pytest.raises(JobFileError, match="fake"):
        load_job(write_job(tmp_path, text))


def test_planned_slots_are_task_major(tmp_path: Path) -> None:
    arm = "  - {label: old, harness: opencode, commit: " + "a" * 40 + "}"
    second_arm = "  - {label: new, harness: opencode, commit: " + "b" * 40 + "}"
    job = load_job(
        write_job(tmp_path, valid_job().replace(f"arms:\n{arm}", f"arms:\n{arm}\n{second_arm}"))
    )
    assert planned_slots(job, ["task-a", "task-b"]) == [
        ("task-a", "old"),
        ("task-a", "new"),
        ("task-b", "old"),
        ("task-b", "new"),
    ]


@pytest.mark.parametrize("section", ["tasks", "machine_check"])
def test_requires_job_sections(tmp_path: Path, section: str) -> None:
    text = valid_job()
    if section == "tasks":
        text = text.replace(
            "tasks:\n  dataset: example/data\n  include: [one, two]\n  exclude: []\n", ""
        )
    else:
        text = text.replace("machine_check: checks/machine.json\n", "")
    with pytest.raises(JobFileError, match=section):
        load_job(write_job(tmp_path, text))


def test_job_variant_defaults_to_none(tmp_path: Path) -> None:
    assert load_job(write_job(tmp_path, valid_job())).variant is None


def test_job_accepts_a_variant_name(tmp_path: Path) -> None:
    text = valid_job().replace("limits: {}", "limits: {}\nvariant: high")

    assert load_job(write_job(tmp_path, text)).variant == "high"


@pytest.mark.parametrize("value", ['""', "3", "[high]", "null"])
def test_job_rejects_a_variant_that_is_not_a_nonempty_string(tmp_path: Path, value: str) -> None:
    text = valid_job().replace("limits: {}", f"limits: {{}}\nvariant: {value}")

    with pytest.raises(JobFileError, match="variant"):
        load_job(write_job(tmp_path, text))


GIT_SOURCE = "  git: {url: https://e.test/t.git, commit: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"


def test_git_task_source_accepts_a_task_folder_path(tmp_path: Path) -> None:
    text = valid_job().replace("  dataset: example/data", GIT_SOURCE + ", path: tasks/sub}")

    assert load_job(write_job(tmp_path, text)).tasks.git_path == "tasks/sub"


def test_git_task_source_defaults_to_the_repository_root(tmp_path: Path) -> None:
    text = valid_job().replace("  dataset: example/data", GIT_SOURCE + "}")

    assert load_job(write_job(tmp_path, text)).tasks.git_path is None


@pytest.mark.parametrize("path", ["/tasks", "tasks/", "../tasks", "tasks/../x", "", "a//b"])
def test_git_task_source_rejects_a_path_outside_or_malformed(tmp_path: Path, path: str) -> None:
    text = valid_job().replace("  dataset: example/data", GIT_SOURCE + f", path: '{path}'}}")

    with pytest.raises(JobFileError, match="tasks.git.path"):
        load_job(write_job(tmp_path, text))


def test_task_network_defaults_to_declared(tmp_path: Path) -> None:
    assert load_job(write_job(tmp_path, valid_job())).tasks.network == "declared"


def test_task_network_accepts_public(tmp_path: Path) -> None:
    text = valid_job().replace(
        "  dataset: example/data", "  dataset: example/data\n  network: public"
    )

    assert load_job(write_job(tmp_path, text)).tasks.network == "public"


@pytest.mark.parametrize("value", ["open", "3", "null"])
def test_task_network_rejects_other_values(tmp_path: Path, value: str) -> None:
    text = valid_job().replace(
        "  dataset: example/data", f"  dataset: example/data\n  network: {value}"
    )

    with pytest.raises(JobFileError, match="tasks.network"):
        load_job(write_job(tmp_path, text))
