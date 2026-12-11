# Changelog

Entries are built from the fragments in `changes/` at release time (`uv run towncrier build`).

<!-- towncrier release notes start -->

## 0.1.11 (2026-12-11)

### Added

- Add the model card `opencodego/muse-ember-1.1-free` (Muse Ember 1.1, free on OpenCode Go). It offers no reasoning-effort variants, so requests carry no `reasoning_effort` and the model reasons at its provider default, `max`; the route passes a setting through when one is sent.
- Add the model card `openrouter/meta/muse-ember-1.1:free` (Muse Ember 1.1, free on OpenRouter).

### Fixed

- OpenCode now reads the instruction on standard input from `/tmp/hrr/instruction.txt`, written before each `opencode run`, instead of taking it as a command-line argument. As an argument the instruction appeared in OpenCode's process command line. An agent stopping processes by name could then kill its own harness: in one trial it sent SIGTERM to every process mentioning `server.py`, which the instruction named. This changes how every OpenCode release receives its prompt (1.0.x now gets a leading rather than a trailing newline), so runs before and after this change are not strictly comparable. ([#299](https://github.com/wd7512/harbor-research-runner/issues/299))
- OpenRouter's daily free-model cap (`Rate limit exceeded: free-models-per-day`) now counts as an exhausted quota, which halts the run, instead of a short rate limit that was retried and could be scored as failed trials.
- The OpenCode config no longer pins `temperature` 0.6 and `top_p` 0.95. Only OpenCode 1.x forwarded those values, so 1.x arms sampled at 0.6/0.95 while 2.x arms used the provider's defaults. Model cards can now declare `sampling` (`temperature`, `top_p`; `{}` for provider defaults), which the proxy applies to every request whatever the harness sends. They can also declare `limits` (`context`, `output`), which replace the fixed 1,048,576/384,000 told to OpenCode. `hrr run` logs and records a `launch_warning` run event before the canary when a card declares no `sampling` or `limits`, or offers variants that neither the job nor the card selects. Runs on cards without `sampling` now send no sampling values from OpenCode 1.x, so their 1.x arms are not comparable with earlier runs.

### Internal

- Set the package version to 0.1.11.


## 0.1.10 (2026-12-05)

### Fixed

- `hrr run --resume` no longer launches no-network trials that cannot reach the model proxy. The proxy's Unix socket folder was a new temporary folder in every session, but a resume reuses the Harbor config saved by the first session, so its trials mounted a deleted folder: every connection was reset, no request reached the proxy, and the trials were judged valid failures. The folder is now `/tmp/hrr-proxy-<run session id>`, the same in every session of a run, and a resume refuses a run whose saved Harbor config names another folder (runs started before this fix); start such a run again. ([#293](https://github.com/wd7512/harbor-research-runner/issues/293))

### Internal

- Set the package version to 0.1.10.


## 0.1.9 (2026-12-04)

### Fixed

- OpenCode 1.0.x harness images carry what 1.0.x otherwise downloads at startup (its pinned default plugins, and ripgrep), and the harness install copies them where OpenCode would put them, so 1.0.x runs in `no-network` tasks. Rebuild 1.0.x harness images to get it. ([#288](https://github.com/wd7512/harbor-research-runner/issues/288))

### Internal

- Set the package version to 0.1.9.


## 0.1.8 (2026-12-02)

### Fixed

- OpenCode 1.0.x (`legacy-v1.0`) no longer stops at an interactive permission prompt. Its config now also allows `doom_loop` and `external_directory`, which 1.0.x defaults to `ask`; an agent that touched a path outside the task folder, or repeated a tool call, waited for an answer until its agent timeout and scored a fail. Later eras already allow every permission.

### Documentation

- The release how-to now tags with the `v` prefix every release tag uses.

### Internal

- Set the package version to 0.1.8.


## 0.1.7 (2026-12-02)

### Added

- Job files accept `tasks.git.path`, the folder in a git task repository that holds the tasks (for example `tasks` in Harbor Index). `include` keeps plain task names; Harbor clones `<path>/<name>`, and the machine check records the path in its task source.
- On a host-network Docker engine (no bridge, for example rootless Docker on a Slurm cluster), hrr now enforces a task's declared network itself instead of failing: a container that any policy marks `no-network` gets no network, and the agent's container reaches only the model proxy, through a pinned `alpine/socat` relay and a Unix socket. Public containers keep the host network; allowlist tasks are refused with a clear error. Separate verifier environments now get the host-network setup too (before, they fell back to Docker's default network and could not start).

### Fixed

- The `arms_pinned` launch check no longer fails when the machine check records a task whose architecture is unknown (`arch: null`); it needs only the host architecture for that task.
- The machine check no longer aborts on one task that cannot be scored. A prebuilt task whose environment never started has no local image, so its architecture is recorded as unknown (with a warning) instead of failing the check. A task whose oracle trial fails in the verifier phase (for example a separate verifier environment that cannot start) is now excluded with its error, prefixed `verifier:`, like a task whose environment setup fails; the other tasks' results are kept. An oracle that fails during the agent phase, or a task that ran but whose image cannot be inspected, still fails the check.

### Documentation

- Expand the Slurm how-to with launch pitfalls found in practice: reusing a machine check across runs on the same host (and how `hrr run` re-validates it), the exact three-field `HRR_REGISTRY_AUTH` format, keeping the harness image in `HRR_IMAGE_CACHE` for `tasks.images: prebuilt`, and that `instruction_variants` arms must cover the `say-hello` canary instruction.

### Internal

- Every default value now lives in `defaults.py`. Any `.get(key, default)` must take its default from there; `tests/integration/test_defaults.py` fails on any other default and names the file and line.
- Set the package version to 0.1.7.


## 0.1.6 (2026-12-01)

### Added

- Job files accept an optional top-level `variant` that selects one of the model card's declared variants for every arm, is checked by the `model_card` launch check and is recorded in `run-metadata.json`. ([#258](https://github.com/wd7512/harbor-research-runner/issues/258))
- The machine check records each task's listening TCP ports (`listen_ports`), probed in its oracle containers. On a host-network engine, a job above concurrency 1 is refused unless every task it runs has `listen_ports: []`. ([#261](https://github.com/wd7512/harbor-research-runner/issues/261))

### Fixed

- Stop writing each arm's `instruction_variants` replacement text into `run-metadata.json`; only the variants file hash is recorded, so plan text containing benchmark fixture credentials no longer makes the evidence secret scan exit 4. ([#256](https://github.com/wd7512/harbor-research-runner/issues/256))
- OpenCode 1.0.100 and later 1.0.x releases are classified `legacy-v1.0`: they need the object-form `permission` and lack `run --variant`. For `legacy-v1.0` the selected variant is folded into the model options instead of passed as a flag. ([#260](https://github.com/wd7512/harbor-research-runner/issues/260))

### Internal

- Regression tests pin that an upstream quota error is excluded from final scoring: a trial whose last request was refused for quota is invalid, and a quota-halted run resumes to a valid replacement trial for the same task and arm. ([#259](https://github.com/wd7512/harbor-research-runner/issues/259))
- Remove the unreleased opencodego/hungerg-free and opencodego/hy4-flash-free model cards.
- Set the package version to 0.1.6.
- Two tests no longer depend on the host: the run-folder read-only test holds under any umask, and the rootless runc wrapper test waits for the fake daemon instead of racing it on a loaded node.
- Integration tests choose proxy ports from a block reserved for each test worker instead of the kernel's ephemeral range, so a port cannot be taken between reservation and bind when many workers run at once.


## 0.1.5 (2026-11-24)

### Added

- Add configurable per-task memory warning and hard-cap multipliers, with warning telemetry, scaled admission and kernel enforcement, and evidence recording. Defaults preserve the existing 1× cap. ([#249](https://github.com/wd7512/harbor-research-runner/issues/249))
- Model cards for the free OpenCode Go models `opencodego/hungerg-free` and `opencodego/hy4-flash-free`.

### Internal

- Set the package version to 0.1.5.


## 0.1.4 (2026-11-24)

### Added

- OpenCode arms can replace task instructions with reviewed variants selected by the original instruction hash. Evidence records the variants file hash and the instruction hash sent to each trial.

### Internal

- Set the package version to 0.1.4.


## 0.1.3 (2026-11-23)

### Added

- OpenCode arms can continue the plan stage's session with the build agent, preserving its exploration context. Job files and evidence records accept the new `plan-continue` prompting value.

### Internal

- Set the package version to 0.1.3.


## 0.1.2 (2026-11-23)

### Added

- `run-study.sbatch` can run `hrr check-machine` inside the configured Slurm allocation before a study. The Slurm guide documents checking the resulting included task set. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- Add Slurm scripts: a one-job host probe that reports the Docker API, network reach, memory cap and bind-mount support of a compute node, and a study script that runs or resumes a study across allocations with `--stop-launching-at`. See `docs/how-to/how-to-run-on-a-slurm-cluster.md`. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- Slurm study jobs can authenticate to registries and load or save task images in a persistent tar cache.
  Configure `HRR_REGISTRY_AUTH` and `HRR_IMAGE_CACHE` to avoid repeated anonymous pulls across allocations. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- OpenCode arms can plan first and then build from the saved plan, with the build stage receiving only plan text. Run metadata and trial evidence record each arm's prompting mode while older runs default to `direct`. ([#221](https://github.com/wd7512/harbor-research-runner/issues/221))
- Jobs can declare `tasks.host_ports: none` when no included task listens on a fixed port, allowing concurrency on host-network engines. The default `unknown` declaration keeps the existing concurrency restriction. ([#228](https://github.com/wd7512/harbor-research-runner/issues/228))

### Fixed

- Preserve the HRR exit status when the Slurm launcher stops its container engine and removes its job-local files. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- Ensure the Slurm Docker engine scripts install and probe the Docker Compose CLI plugin when the selected engine does not provide it. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- Rootless Docker now tries `overlay2` first and falls back to `vfs` when automatic startup fails. The Slurm probe and study summary report the selected storage driver. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- The Slurm host reachability probe now starts its HTTP helper without Python 3.7's `--directory` option and records helper readiness separately from container reachability. It also checks the node IP and documents the usual `10.0.2.2` host-network address. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- Configure the model proxy before launching OpenCode plan mode so the plan-first arm can resolve the selected model. ([#221](https://github.com/wd7512/harbor-research-runner/issues/221))
- Refuse run and machine-check launch when host networking would let concurrent task containers collide on host ports. ([#224](https://github.com/wd7512/harbor-research-runner/issues/224))
- The Slurm rootless Docker engine wraps `runc` to restore umask `022` for processes started with `docker exec`. ([#226](https://github.com/wd7512/harbor-research-runner/issues/226))
- OpenCode v2 runs disable web search, whose consent form failed headless runs and discarded completed plan-first plans. ([#231](https://github.com/wd7512/harbor-research-runner/issues/231))

### Internal

- The run loop's proxy health deadline is injectable, and the memory-watch integration test keeps the shortened service waits the other run-loop tests use, so a slow machine fails fast with a clear timeout instead of exceeding the test budget. ([#207](https://github.com/wd7512/harbor-research-runner/issues/207))
- Set the package version to 0.1.2, and rename three fragments whose types (`added`, `internal`) towncrier does not configure, so the changelog includes them.


## 0.1.1 (2026-11-20)

**Upgrade notes.** A job file that sets `limits.zero_billed_window_s` or `limits.min_spare_memory_mb` is now refused; remove the key. The new halt limit is `halt_after_consecutive_failed_requests` (default 10). On a host where Docker runs in a VM, the VM must leave at least `host_reserve_mb` (default 12288 MiB) of host RAM free, or launch is refused: on a 32 GB Mac, size the Docker VM to 16 GB or less and rerun `hrr check-machine`. Evidence from 0.1.0 records `tool_commit: none`; verify those bundles with the 0.1.0 tool that produced them.

### Added

- Child processes now use the installed runner's Python interpreter and Harbor executable, so runs work when `harbor-research-runner` is installed as a uv tool. ([#192](https://github.com/wd7512/harbor-research-runner/issues/192))
- Add an end-to-end CI shard that runs the lifecycle with `hrr` installed as a uv tool from outside the checkout. ([#196](https://github.com/wd7512/harbor-research-runner/issues/196))

### Fixed

- Model cards can now remove declared top-level keys from translated upstream request bodies, and the proxy logs each removal. The Luna card drops `temperature` and `top_p` for its Responses API requests. ([#211](https://github.com/wd7512/harbor-research-runner/issues/211))
- Evidence bundles exclude request usage with unknown prompt tokens from cost estimates. Request counts and the recorded token totals remain available in trial rows. ([#190](https://github.com/wd7512/harbor-research-runner/issues/190))
- Git installs now record their pinned commit and requested revision in run provenance. Evidence verification flags unknown tool commits, and reports label them plainly. ([#193](https://github.com/wd7512/harbor-research-runner/issues/193))
- Replace the idle billing window halt with a configurable consecutive upstream failure streak. Preserve loading of older limits records while refusing the retired job limit key. ([#194](https://github.com/wd7512/harbor-research-runner/issues/194))
- A kernel OOM with an in-window memory peak below half the task limit is now invalidated as a host fault. Unknown peaks retain the existing OOM verdict and receive an `oom_peak_unknown` label. ([#195](https://github.com/wd7512/harbor-research-runner/issues/195))
- Trial admission now reserves declared task memory against Docker MemTotal and releases the reservation when Harbor ends the trial. Host breach checks no longer use live available memory, and the retired spare-memory job limit is rejected with reservation guidance. ([#195](https://github.com/wd7512/harbor-research-runner/issues/195))
- A new `host_headroom` launch check requires host RAM minus Docker memory to meet `host_reserve_mb` (default 12288), so a Docker VM sized close to host RAM is refused before launch; `memory_fits` now needs only the largest task plus `memory_reserve_mb` to fit, since admission does the per-trial accounting. ([#195](https://github.com/wd7512/harbor-research-runner/issues/195))
- Evidence verification no longer refuses a bundle when only the Docker OOM-events file is damaged over a trial: memory peaks are checked against memory-watch damage alone, the same rule the builder uses.

### Internal

- Integration tests inject shorter service polling, restart cooldown and teardown grace values while retaining their behavioral assertions. ([#205](https://github.com/wd7512/harbor-research-runner/issues/205))
- Ignore root `evidence/` and `checks/` folders, so evidence bundles and machine checks written by a run started inside a checkout cannot be committed by accident.
- Set the package version to 0.1.1, and make the version tests read the installed package version instead of a literal.


## 0.1.0 (2026-11-15)

### Added

- Add the shared JSONL reader and writer with explicit reporting for torn and damaged lines. Add typed proxy ledger rows with parsing, status classification, sequence gap detection, and trial filtering. ([#10](https://github.com/wd7512/harbor-research-runner/issues/10))
- Add strict records and parsers for run metadata, run events, resource samples, machine checks, trial evidence, limits, and proxy control messages. Persist machine checks with atomic writes, and publish run metadata once by linking the temporary file into place so an existing record is never replaced. ([#11](https://github.com/wd7512/harbor-research-runner/issues/11))
- Add validated job file parsing and task-major slot planning. Add packaged model cards converted to the runner schema and a loader for packaged or extra cards. ([#12](https://github.com/wd7512/harbor-research-runner/issues/12))
- Add the trial validity verdict with canonical proxy-ledger row validation, physical bad-line attribution and the per-trial labels and measurement reasons. ([#13](https://github.com/wd7512/harbor-research-runner/issues/13))
- Add the run halt rules: quota exhaustion, proxy-invalid streaks, the zero-billed window, dead proxy or sampler, sustained host breach and inactivity, evaluated in the contract's order. ([#14](https://github.com/wd7512/harbor-research-runner/issues/14))
- Add pure statistics functions for trial views, pass rates, paired comparisons, costs, and completeness.
  Use the model card's per-million input, cache-read, and output rates to estimate cost. ([#15](https://github.com/wd7512/harbor-research-runner/issues/15))
- Add a thread-safe proxy ledger writer that resumes sequence numbers from parseable rows, separates a torn tail before appending, and assigns timestamps as it writes. A background sync thread periodically fsyncs and makes close rows durable without holding the write lock. ([#21](https://github.com/wd7512/harbor-research-runner/issues/21))
- Add the chat relay core: forward nonterminal raw upstream stream bytes immediately, observe every event through the terminator, and record request start and end rows with final usage, character counts and byte-rooted monotonic timing. Every relayed response owns its upstream connection and releases it when the response or its chunk iterator is closed. ([#22](https://github.com/wd7512/harbor-research-runner/issues/22))
- Classify every relayed request with one upstream status, port the 429 quota rules, and cut first-chunk, inter-chunk-gap and total-latency stalls while preserving upstream error bodies and Retry-After. ([#23](https://github.com/wd7512/harbor-research-runner/issues/23))
- Add the proxy trial registry: replay open and closed trial identities from the ledger, refuse closed or unopened trials, and expose a fresh `LedgerWriter.history()` snapshot so a restarted proxy keeps its decisions. Registry calls now fail when the ledger is unavailable, and replay rejects history that does not begin at sequence 1. ([#24](https://github.com/wd7512/harbor-research-runner/issues/24))
- Add in-memory, thread-safe rolling-window pacing shared across requests, with prompt-token estimates and restart cool-down support. Actual token counts replace pending estimates in FIFO order. ([#25](https://github.com/wd7512/harbor-research-runner/issues/25))
- Model requests now rotate across model-card keys and endpoints, and retry eligible upstream failures on the next route before any response reaches the harness. The proxy records absorbed failovers in the request end row. ([#26](https://github.com/wd7512/harbor-research-runner/issues/26))
- Add chat and Responses API adapter translations, including preservation of `store` and prompt character counts for tool history. ([#27](https://github.com/wd7512/harbor-research-runner/issues/27))
- The model proxy can retain each trial's raw request and response bodies in deterministic gzip-compressed JSONL files. Body storage failures are logged and do not interrupt requests. ([#28](https://github.com/wd7512/harbor-research-runner/issues/28))
- Add a standalone model proxy process with control and trial routes, adapter-based relaying, restart-aware ledger startup, graceful shutdown, pacing, and request body persistence. Unsupported API pairs return 400 without a ledger row, and unknown paths return 404. ([#29](https://github.com/wd7512/harbor-research-runner/issues/29))
- Add a fail-closed harness commit manifest that verifies architecture-specific local image digests. Manifest updates preserve existing entries and write atomically. ([#30](https://github.com/wd7512/harbor-research-runner/issues/30))
- Extract the harness files from a pinned image on the host into a digest-keyed cache under the caller's workdir, refusing an image whose `opencode` binary is missing or empty; `cleanup` never removes an extracted tree or any part of it. Docker create, copy and remove calls use the fixed 600-second timeout. ([#31](https://github.com/wd7512/harbor-research-runner/issues/31))
- Add `harness/opencode_eras.py`: plain functions that classify an OpenCode version, probe advertised flags, render the era's config files, and build the run command. The config pins sampling, restores the 1.x variant map and 2.x variant list with default folding, uses the trial-scoped proxy URL verbatim, and writes no `x-trial-id` header. ([#32](https://github.com/wd7512/harbor-research-runner/issues/32))
- Add `harness/agents.py`: `PinnedHarness` verifies the arm against the commit manifest, installs the pinned binary from the shared host cache, probes it, writes `harness-facts.json`, renders the era's config files, and stops the in-container agent tree on cancellation; `OpenCodeAgent` binds it to Harbor's OpenCode. Agent settings round trip the embedded model card and variant, are accepted by Harbor's preflight and construction, and run config, skills and the agent command with OpenCode's fixed `OPENCODE_FAKE_VCS` and XDG environment. ([#33](https://github.com/wd7512/harbor-research-runner/issues/33))
- Add the free `FakeHarnessAgent` and its standard-library `fake_script.py`, plus the bundled `canary/say-hello` Harbor task both harnesses can pass. The job parser accepts an opaque `fake` mapping only for the fake arm, and `PinnedHarness` now loads its manifest when installation starts rather than at construction. ([#34](https://github.com/wd7512/harbor-research-runner/issues/34))
- Add `harness.build`: it resolves an OpenCode commit's source layout from the archive, preferring the proven v1 marker in mixed trees, builds the pinned image for the Docker server's architecture, proves the image digest, architecture, commit label and version, and records the result in the commit manifest. Rebuilds preserve an existing commit's withdrawal state, and semantic-version prerelease and build suffixes are recorded; both proven source recipes ship as package data. ([#35](https://github.com/wd7512/harbor-research-runner/issues/35))
- Model cards can now declare request shaping to remove selected chat message fields and clamp output token limits. The proxy applies these settings before pacing while preserving the harness request in the body store. ([#37](https://github.com/wd7512/harbor-research-runner/issues/37))
- Add Harbor job-folder readers for trial facts and details, task budgets, and task digests, with redacted Harbor 0.23.0 fixtures. ([#40](https://github.com/wd7512/harbor-research-runner/issues/40))
- Build Harbor job configuration for registry datasets, local dataset paths and pinned git task paths, and construct the run and resume command lines. A generated job config is written once: matching content is left byte-identical and differing content is refused. ([#41](https://github.com/wd7512/harbor-research-runner/issues/41))
- Set-aside trial folders now move inside the run directory and recover a missing event after a crash. Helpers count set-asides per task and arm and return their earlier reasons. ([#42](https://github.com/wd7512/harbor-research-runner/issues/42))
- Add the Harbor plugin for proxy trial lifecycle control, spare-memory launch gating, launch pacing, and slowest-first task ordering. Share task timeout parsing with Harbor-folder budget extraction and pass the job's task order to Harbor. ([#43](https://github.com/wd7512/harbor-research-runner/issues/43))
- Add end-to-end contract coverage for the Harbor resume, trial lifecycle, proxy refusal, and viewer behaviors used by the runner. ([#44](https://github.com/wd7512/harbor-research-runner/issues/44))
- Add a kernel-enforced host lock with non-blocking acquisition and verify that competing processes cannot hold a job lease simultaneously. Document host ownership and refusal behavior. ([#45](https://github.com/wd7512/harbor-research-runner/issues/45))
- Add Docker residue inventory and cleanup with host-lock enforcement, Harbor-compatible trial name scoping, and run-event diagnostics for refusal messages. ([#45](https://github.com/wd7512/harbor-research-runner/issues/45))
- Add host resource measurements for memory, swap, disk, load, and running Harbor containers, with host identity metadata. Add a JSONL sampler process that records samples until SIGTERM and preserves the last known metrics when a measurement fails. ([#46](https://github.com/wd7512/harbor-research-runner/issues/46))
- Add the ported process-group spawn and stop helpers, covering a vanished group, grandchildren, children that ignore SIGTERM, and the transient and persistent `killpg` permission-error races. ([#47](https://github.com/wd7512/harbor-research-runner/issues/47))
- Run launch checks across model keys, pinned harnesses, Docker hygiene, host ownership and resources, and machine-check compatibility before starting paid work. ([#50](https://github.com/wd7512/harbor-research-runner/issues/50))
- Add a canary job configuration for the bundled `say-hello` task and require each arm to pass it through the pinned upstream model before the main run. ([#51](https://github.com/wd7512/harbor-research-runner/issues/51))
- Add `hrr check-machine` to run oracle and no-op checks and write a host-specific machine check record. Store the effective agent and verifier budgets from Harbor's resolved task folders. ([#52](https://github.com/wd7512/harbor-research-runner/issues/52))
- Add a shared tool identity record that reports the installed package version and Git commit state, and document the provenance recorded for each run. Run sessions now create and reopen run folders, persist launch events and metadata, and manage the sampler and model proxy services. ([#53](https://github.com/wd7512/harbor-research-runner/issues/53))
- The run watcher records each finished trial verdict once and evaluates instrument-based halt rules while Harbor is running. It stops Harbor's process group and records a halt event when a halt condition is met. ([#54](https://github.com/wd7512/harbor-research-runner/issues/54))
- Add canary validation, resumable Harbor passes, slot completion checks, halt handling, and immutable finished run folders. Custom Harbor job names now select their matching config files. ([#55](https://github.com/wd7512/harbor-research-runner/issues/55))
- The fake harness can start a detached heartbeat process inside the task container, supporting lifecycle checks that distinguish it from the harness tree. End-to-end teardown now kills every process group tied to its runs directory, including resource samplers, and asserts none remain. ([#56](https://github.com/wd7512/harbor-research-runner/issues/56))
- Add end-to-end coverage for upstream failures, deadline refusals, quota and proxy halts, canary refusal, and launch checks. Extend the fake harness with detached requests and continued requests after scripted errors to exercise the deadline and tolerated-error cases. ([#57](https://github.com/wd7512/harbor-research-runner/issues/57))
- Task identity now follows Harbor's task id from trial configuration across trial facts, task TOMLs, budgets, digests, and machine-check rows. Local task metadata names no longer affect Harbor task filtering or runner identity. ([#58](https://github.com/wd7512/harbor-research-runner/issues/58))
- Build evidence trial rows from Harbor folders, recorded verdicts, run metadata, and proxy ledger usage. Compact fixtures cover clean, set-aside, unmeasured, unfinished, and canary trials. ([#60](https://github.com/wd7512/harbor-research-runner/issues/60))
- Add deterministic evidence bundle generation with manifest verification and secret scanning before publication.
  Bundles include merged proxy requests, compressed resource samples, trial rows, run metadata and events, plus the generated report. ([#61](https://github.com/wd7512/harbor-research-runner/issues/61))
- Port the evidence bundle secret scan: collect the model card's key environment values and refuse outputs that contain a key value or provider key pattern, including in gzip headers and members, with credential-bearing filenames masked (including values spanning path separators) and unreadable gzip reported as blocking. ([#62](https://github.com/wd7512/harbor-research-runner/issues/62))
- Evidence reports now summarize run completeness, rates, paired results, usage and outcome labels from the shared statistics APIs. Machine-check exclusions are named in the report. ([#63](https://github.com/wd7512/harbor-research-runner/issues/63))
- Add replay coverage for the committed OLD beam evidence using the current trial statistics and upstream validity rules. Null request end times remain visible and use zero duration without estimating a replacement. ([#64](https://github.com/wd7512/harbor-research-runner/issues/64))
- Centralize spare-memory parsing in `docker_host.resources` and use the same available-memory reader for the Harbor launch gate and host measurements. Invalid memory reports now fail with field-specific errors. ([#65](https://github.com/wd7512/harbor-research-runner/issues/65))
- Add a read-only results explorer for discovering evidence bundles, summarizing trial outcomes, comparing arms, and serving the JSON API. ([#70](https://github.com/wd7512/harbor-research-runner/issues/70))
- Added a self-contained, offline results explorer page for evidence bundles, summaries, comparisons, trials and request details. Comparison and over-time APIs now expose per-task differences and aligned per-arm buckets. ([#71](https://github.com/wd7512/harbor-research-runner/issues/71))
- Wire the six documented `hrr` commands to their runner steps and preserve each run's folder and exit code for evidence building. Completed and incomplete runs can now be packaged automatically, with run logs written to `runner.log`. ([#72](https://github.com/wd7512/harbor-research-runner/issues/72))
- The proxy and resource sampler now drain when the runner's lifeline closes, so they exit after an abrupt runner death. Launch and resume checks also refuse to start while the configured proxy port is occupied. ([#74](https://github.com/wd7512/harbor-research-runner/issues/74))
- Run Harbor through a lifeline guard so it stops when the runner dies. Resume and Docker cleanup now detect processes that still name the run folder. ([#81](https://github.com/wd7512/harbor-research-runner/issues/81))
- Add an always-on per-trial memory watcher that records container memory and kills containers above their task limit when the host has no kernel memory cap. Evidence records memory peaks and limits, and OOM verdicts identify whether the kernel or watchdog acted. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- Runs can stop launching trials at a timezone-aware deadline and halt resumably after active trials finish. The run how-to documents continuing a study across scheduler jobs. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- Host profiles now record bridge networking while keeping old bridge-host fingerprints valid, and Harbor job configs can use host networking and native task image builds when configured. Machine checks warn about excluded prebuilt images with a different architecture, and run launch checks refuse unreachable proxy hostnames on hosts without a bridge. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- Record Docker host capabilities in machine checks and run metadata, and use the profile for host matching across resumes.
  Host reports now include memory-limit and rootless status. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- Evidence reports and manifests now include the tool commit alongside the package version. Resume history includes the event's recorded commit as well.
- Record Docker container OOM events throughout each run and label affected trials as valid `oom_killed` outcomes. Include the event stream in evidence bundles and halt runs if the watcher exits.
- The machine check records each task container's memory limit, and run launch checks now refuse concurrency plans that exceed Docker memory after the configured reserve.
- `hrr build-harness` accepts `--arch amd64` or `--arch arm64` to build for the task images' architecture. When omitted, it uses the Docker host architecture.
- Add `hrr verify-evidence` to check evidence bundle invariants independently. Evidence builds now run the checker after writing and return exit code 5 when the written bundle is inconsistent.
- Add the `opencodego/gpt-6-luna` model card (Responses API; per million tokens: input $0.10, cached input $0.01, output $0.50).

### Fixed

- Model card filenames encode colons as `__colon__` so packaged and extra cards load on portable filesystems. The card's `id` remains the requested model identifier. ([#12](https://github.com/wd7512/harbor-research-runner/issues/12))
- Restore the optional model card `default_variant`, carrying OLD's declared default for each packaged card (Beam's `max` in particular), and reject malformed variant ladders at load. ([#12](https://github.com/wd7512/harbor-research-runner/issues/12))
- The proxy now measures stall gaps while the upstream pump waits, applies request latency limits to header reads, and safely classifies malformed Retry-After values. ([#23](https://github.com/wd7512/harbor-research-runner/issues/23))
- Attribute Harbor exceptions to the phase active when the exception occurred, even when Harbor later runs the verifier. Record the exception timestamp in trial facts and use the same phase calculation for verdict labels and agent exit details. ([#40](https://github.com/wd7512/harbor-research-runner/issues/40))
- Fixed run startup wiring so host metadata, machine checks, and host lock refusals are recorded correctly. Docker cleanup now logs planned, skipped, and removed resource names. ([#56](https://github.com/wd7512/harbor-research-runner/issues/56))
- CLI path arguments now become absolute when parsed, including relative defaults, so Harbor subprocesses resolve them consistently from their working directories. The machine-check e2e fixture uses the local task folder name recorded by the runner, and the detached-heartbeat test matches Python's `-c` argument without mistaking worktree paths for it. ([#75](https://github.com/wd7512/harbor-research-runner/issues/75))
- Raised the listen backlog to 128 for the model proxy, results explorer and fake upstream server to handle bursts of concurrent connections. Moved the source tree import-rule scan to the integration tier while sharing its checker with the unit tests. ([#78](https://github.com/wd7512/harbor-research-runner/issues/78))
- Machine checks now record and exclude tasks that fail during environment setup, while preserving the existing errors for incomplete trials that fail later. When no task is included after setup failures, the check reports each setup error. ([#102](https://github.com/wd7512/harbor-research-runner/issues/102))
- Launch and resume checks now recompute selected local task hashes with Harbor's task packager and refuse when task content has changed since the machine check. The refusal names affected tasks and asks for a new machine check. ([#109](https://github.com/wd7512/harbor-research-runner/issues/109))
- Pacing corrections now update the reservation owned by each request, so out-of-order completions cannot shift actual token usage between requests. The relay carries the reservation through completion and ledger failure handling. ([#109](https://github.com/wd7512/harbor-research-runner/issues/109))
- A finished trial with an open ledger row but no close row is now marked unmeasured. This prevents a missing proxy close from counting toward run completion.
- A run now keeps a write-once copy of its machine check as `machine-check.json` in the run folder, from the same bytes whose SHA-256 is in `run-metadata.json`, so `hrr build-evidence` finds it.
- A run that finishes after a halt on Linux Docker Engine no longer crashes on files a container wrote as another user; they are left as found and named in the run log.
- Classify upstream 401, 402 and 403 responses as `upstream_auth`, count them against trial validity and allow failover. Document the status in the proxy ledger contract.
- Evidence rows for set-aside trials now include memory samples recorded while the trial ran in Harbor's job folder.
- Explorer comparisons now use only the selected arm from each selected evidence bundle. The comparison table and paired result use the same selected observations.
- Harbor failures that leave planned trials unlaunched now halt runs resumably instead of finishing them. The halt records the Harbor exit code, and the pass loop and resume path share the same remaining-trials check.
- Harness image builds and version checks use the host network when Docker has no bridge network. Bridge-enabled hosts keep the existing Docker commands.
- Host swap limits now detect pages swapped out during each sampling interval, so stale occupied swap no longer blocks launch or invalidates work. The resource and limits readers retain compatibility with older records.
- Machine checks record each task image's architecture, and launch checks verify arm images for every task architecture used by the run and the canary. Older machine checks continue to fall back to the Docker host architecture.
- Model cards can declare upstream headers and a per-run session header. OpenCode Go now receives a stable session ID and its required User-Agent, while OpenRouter receives its identifying headers.
- Model cards for OpenCode Go and OpenRouter list one key variable each (`OPENCODE_GO_API_KEY`, `OPENROUTER_API_KEY`); the second name was an alias in the old tool, but here every listed name is a required failover key, so runs refused unless both were set.
- Non-streaming proxy responses now wait for the complete upstream body before choosing the harness status. Stalls and transport failures return retryable errors whose status matches the proxy ledger.
- On a host without a bridge network, the overlay now also sets `build.network: host` when `tasks.images: build`, so BuildKit's `RUN` steps no longer fail with `network bridge not found`.
- Pending deferred trials are always set aside, even when their slot has reached its set-aside cap. They do not consume the cap, so ordinary invalid trials remain subject to it.
- Pin development tools v0.2.1 so the layout check detects source files whose mirrored tests are missing. The placeholder CLI is explicitly exempt until its command implementation lands.
- Proxy startup replays the valid rows after torn or unparseable ledger lines and logs their locations. Trial verdicts remain responsible for marking affected records unmeasured.
- Refuse to resume runs that stopped before their first main Harbor pass, preserving the run folder for inspection and directing the operator to start a new run.
- Reset the upstream invalid streak window after each resume, so failures from an earlier pass do not halt the resumed run. Historical verdicts remain in the event log for judging and evidence.
- Resolve relative local task paths against the job file when parsing it. Generated Harbor configs and resumed runs now keep the absolute task location.
- Resume events now record the active runner's version and commit while preserving the launch metadata unchanged.
- Runs now refuse to start when the machine check and task filters resolve to no tasks.
- Slowest-first task ordering now reads Git task timeouts from Harbor's downloaded task folder. Local task paths keep their existing resolution behavior.
- Streamed chat requests routed to a Responses API now record cached input tokens from the normalized usage callback. This keeps cached token totals available to evidence and cost estimates.
- The 2.x arm passed `--model` before `run`, which OpenCode 2.2.7 rejects.
- The canary now asks Harbor for its task by folder name, the name Harbor filters local tasks by, so a run no longer aborts at the canary.
- The memory watchdog now matches `docker stats` rows by full ID, short ID or name. Without a container argument, Docker puts the full ID in `Container`, so on kernel-capped hosts the watcher recorded and enforced nothing.
- The memory watcher retries transient Docker listing and stats failures. It exits after 30 consecutive failed samples so a persistent Docker outage still halts the run.
- The proxy now checks trial admission and records `request_start` under the same lock after pacing, so a request waiting when its trial closes is refused before reaching upstream.
- The results explorer no longer does a reverse DNS lookup of its bind address at startup, which stalled about 35 s on hosts with slow reverse DNS; it now shares one loopback server base with the model proxy.
- The trial pane now prints a Harbor view command for the entered run folder and identifies the job and trial to open.
- Trials blocked at the launch deadline are recorded and reported as deferred. Deferred set-asides do not consume a slot's invalid set-aside budget.
- After telemetry writers stop, torn final lines can mark overlapping trials unmeasured through a recorded amendment. [#171](https://github.com/wd7512/harbor-research-runner/issues/171)
- Evidence bundles skip and count unjudged trial folders in unfinished runs, and refuse finished runs with unjudged trials. Malformed proxy-ledger accounting rows are excluded from trial totals and merged requests.
- Host disk-space checks now measure the filesystem holding the run directory for both launch checks and ongoing sampling. The sampler requires an explicit disk path, derived from its run-local output file.
- Malformed Docker OOM-event and memory-watch rows now make overlapping trials unmeasured, and evidence verification re-derives the damage and malformed-row counts. Memory peaks are null when malformed memory-watch data overlaps the trial window.
- Missing telemetry files are omitted from evidence bundles and reported as invariant problems after Harbor starts. Trials judged after a missing Docker OOM or memory-watch file are marked unmeasured with `telemetry_missing`.
- Record the halt reason before interrupting Harbor, and preserve Harbor's exit code before normal service cleanup. Add lifecycle coverage for clean set-aside-cap passes.
- Reject malformed Responses replies, count failed terminal events as unsuccessful, and account for multiline SSE data. Flush the final event remainder so unterminated final separators do not hide completion or usage.
- The canary task's memory budget is 1024 MB, up from 512 MB. With the watchdog able to see `docker exec` processes (#154), the OpenCode agent's canary on arm64 measured 491-726 MB of PSS (406-546 MB anonymous), so 512 MB killed a healthy canary.
- The fake harness reuses one script folder per script content instead of creating a new temporary folder on every trial, and tests keep the harness cache in their own temporary folder instead of the user's `~/.cache`.
- The memory watcher now records over-limit samples and process details even when a container kill fails, and does not retry or duplicate breach rows. Trial verdicts attribute successful and failed watchdog kills from both main and canary jobs.
- The mutation pass creates `mutants/src` before mutmut starts, so a fresh checkout imports the mutated package instead of failing the first test run ([#146](https://github.com/wd7512/harbor-research-runner/issues/146)).
- The mutation wrapper treats CPU and wall-time budget breaches as unverified and runs tests without syncing or reinstalling the project, with mutated sources first on `PYTHONPATH`. Mutmut now lives in a separate dependency group so standard installs avoid its platform-specific dependency.
- The proc memory reader now sums processes in the container's PID namespace, including processes started with `docker exec`. It keeps the PSS to RSS fallback when an individual process cannot provide `smaps_rollup`.
- The results explorer verifies each evidence bundle against its manifest before loading it and refuses bundles with missing or altered files. Required event and request files no longer fall back to empty data.
- Trials still open at a run halt are invalidated and rerun when their verdict would otherwise be valid. These operator-triggered reruns do not count toward the per-slot set-aside cap.
- Trials with a Harbor result but no proxy open row, or with no usable agent/verifier time window, are now marked unmeasured. The evidence guide and architecture contract describe both conditions.
- Trials with malformed or widely spaced host resource samples in their agent-to-verifier window are marked unmeasured, while observed host breaches still invalidate them. Evidence reports the malformed sample count and verifies it against the compressed source stream.
- Unknown upstream prompt or completion token counts remain null in the proxy ledger. Trials with incomplete successful-request usage are marked unmeasured, and evidence documents totals as sums of known values.
- `hrr check-machine` now cleans Docker residue from its own Harbor compose projects and fails with named leftovers if any remain. It leaves resources from other projects untouched.

### Documentation

- Add eight how-to guides for running studies, reading evidence, task maintenance, testing, harnesses, and model cards. Link the guides from the README documentation section. ([#73](https://github.com/wd7512/harbor-research-runner/issues/73))
- The scheduler how-to now resumes a halted run once per allocation with a fresh stop time, instead of retrying a past deadline.
- Update the README to describe the implemented 0.1.0 workflow and pilot status. Document the five Docker end-to-end CI shards required for a release.
- The halt-and-resume drill now accepts `no_open_row` for a trial killed before it reached the proxy, as well as `close_not_recorded` ([#176](https://github.com/wd7512/harbor-research-runner/issues/176)).
- The new-host check accepts an agent-made check of `hrr explore` and `harbor view`, by recorded trial fields, in place of a person viewing the run host ([#176](https://github.com/wd7512/harbor-research-runner/issues/176)).

### Internal

- Add a unit test that parses the package source and checks imports against the architecture boundaries. In-memory self-checks verify that the rule catches forbidden step and helper imports. ([#16](https://github.com/wd7512/harbor-research-runner/issues/16))
- Add a scripted threaded fake upstream for chat completions and responses requests, with configurable success, error, delay, truncation, and disconnect behaviors. Integration tests cover each script entry and captured request data. ([#20](https://github.com/wd7512/harbor-research-runner/issues/20))
- Add an end-to-end check that runs the documented how-to commands from a study folder. Clarify that task selection uses Harbor task IDs. ([#76](https://github.com/wd7512/harbor-research-runner/issues/76))
- Keep CI checks in the delegated gate and make process discovery use unlimited-width `ps` output on Linux and macOS. Reorganize tests so the repository layout checks match their source modules while preserving coverage. ([#77](https://github.com/wd7512/harbor-research-runner/issues/77))
- Run the Docker end-to-end tier in a separate Ubuntu CI job. The e2e fixtures detect container-to-host networking and use the Docker bridge gateway when `host.docker.internal` is unavailable. ([#79](https://github.com/wd7512/harbor-research-runner/issues/79))
- Add a release preparation guide and a unit check that keeps the project version aligned with its lockfile entry. ([#80](https://github.com/wd7512/harbor-research-runner/issues/80))
- Documented a four-stage host acceptance checklist covering harness builds, machine checks, a free-model pilot, and halt/resume recovery. Linked the new guide from the README. ([#82](https://github.com/wd7512/harbor-research-runner/issues/82))
- Route harness image builds, extraction, and image inspection through the `docker_host` seam. The Docker argv and existing runner injection points are preserved. ([#90](https://github.com/wd7512/harbor-research-runner/issues/90))
- Shorten the proxy SIGTERM stream test's upstream stream from about 4 s to about 1 s so it no longer runs at the edge of its 5 s budget under load. ([#96](https://github.com/wd7512/harbor-research-runner/issues/96))
- Failed e2e reports now include the recent run events, runner log, and proxy ledger for each run folder created by the test. The tails are collected by a unit-tested helper. ([#127](https://github.com/wd7512/harbor-research-runner/issues/127))
- Make the Harbor guard lifecycle test establish child activity before closing the lifeline. This removes its assumption that the child is scheduled during the SIGTERM grace period. ([#127](https://github.com/wd7512/harbor-research-runner/issues/127))
- Give the request latency integration test a two-second header delivery margin before its scripted stream gap. This removes a scheduling race between the proxy's header timeout and the fake upstream's delayed body. ([#127](https://github.com/wd7512/harbor-research-runner/issues/127))
- The service lifecycle integration test now uses a local fake Docker executable, so its first resource sample does not depend on Docker daemon latency. It verifies the sampler reaches Docker while still checking that both services stop. ([#127](https://github.com/wd7512/harbor-research-runner/issues/127))
- CI now splits end-to-end tests across four shards and skips them for documentation-only pull requests. A repository check ensures every e2e test file remains assigned to exactly one shard.
- Repository checks (`uv run check`) run in CI, from tools release v0.2.0.
- The delegate gate command now runs through `sh -c`. The delegate tool splits the command with `shlex` and runs it without a shell, so the previous `&&` reached `gate` as an argument and every lane gate failed with `unrecognized arguments`.
- The e2e harness's `kill_runner` now waits, bounded at 20 s, until no process names the run folder. Previously `clean-docker` could race a service watcher that was correctly exiting after its lifeline closed.
- The integration proxy fixture waits up to 10 s for the proxy to answer its health check, since a slow CI runner took over 2 s to start it.
- The sampler integration tests put a stub `docker` first on `PATH`, so a slow Docker daemon on the test host no longer fails them.
- The session integration test waits up to 4 s, not 2 s, for the sampler's first sample, which needs a full Docker measurement and timed out on a busy Ubuntu runner.
- Unit tests now reject socket binds, matching the existing socket-connect guard. Run launch-check unit tests use a fake port binder so they do not depend on whether the host proxy port is occupied.
- Add evidence-bundle tests for request merging, telemetry reporting, trial memory windows, and retry ordering. Record the equivalent, message-text, and unit-test limits found while triaging the full-pass survivors. ([#146](https://github.com/wd7512/harbor-research-runner/issues/146))
- Add a rerunnable mutmut pass for the agreed validity, launch, evidence and record modules, with baseline, exit-code and source-inspection guards. Results are written to `.agent/mutation-results.json` for review.
- Add public run-loop and evidence-verification mutation coverage, and record every surviving mutant's disposition ([#146](https://github.com/wd7512/harbor-research-runner/issues/146)).
- Add real Harbor contract coverage for task resolution, Git downloads and digests, empty filters, failure layouts, and interruption behavior.
- Changelog entries link to their issue or pull request on this repository instead of naming a plan step. Fragments with no issue use the `+slug` form and render without a reference.
- Documented equivalent and message-text mutation survivors and added launch-check tests that kill observable behavior mutants.
- Kill evidence-verifier mutation survivors through public `verify` tests, and list the remaining survivors in the mutation guide ([#146](https://github.com/wd7512/harbor-research-runner/issues/146)).
- Kill trial-validity and JSONL mutation survivors through `judge_trial` tests, and list the equivalent and simplification-candidate survivors in the mutation guide ([#146](https://github.com/wd7512/harbor-research-runner/issues/146)).
- Test the run loop's resume and main-pass behaviour that mutation testing showed was unchecked ([#182](https://github.com/wd7512/harbor-research-runner/issues/182)).
- Tests redirect `HOME` to a temporary folder instead of monkeypatching the harness module, following the testing rules.

