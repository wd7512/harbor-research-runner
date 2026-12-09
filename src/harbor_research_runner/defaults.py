"""Every default value in the runner, in one place.

A key that a job file, task, record, Docker listing or upstream response may leave out takes its
value from here. Constants are named `<AREA>_<FIELD>`, where AREA is what the value belongs to:
the package that reads it, or `METADATA` for the run metadata file and `JOB` for the job file,
which several packages read. An empty dict or list default is a function returning a fresh one,
so no caller shares or changes another's default. A default computed from another value is also a
function.
"""

DOCKER_CONTAINER_ID = ""
DOCKER_CONTAINER_NAME = ""
DOCKER_LABELS = ""
DOCKER_LISTENING_PORTS = frozenset()
DOCKER_PARENT_PID = 0

EVIDENCE_COUNT = 0
EVIDENCE_REF = "unknown"
EVIDENCE_REQUESTS = ()
EVIDENCE_SAMPLER_INTERVAL_S = 10.0
EVIDENCE_SAMPLES = ()
EVIDENCE_UNSET_ENVIRONMENT_VALUE = ""
EVIDENCE_VERDICTS = ()

EXPLORER_RUNS = ()
EXPLORER_UNSET_PARAMETER = (None,)
EXPLORER_VIEW = ("final",)

HARBOR_PHASE_NETWORK_POLICIES = ()
HARBOR_TIMEOUT_MULTIPLIER = 1.0
HARNESS_CONTEXT_LIMIT = 1_048_576
HARNESS_OUTPUT_LIMIT = 384_000

HARNESS_WITHDRAWN_REASON = ""

JOB_HOST_PORTS = "unknown"
JOB_IMAGES = "prebuilt"
JOB_PROMPTING = "direct"

METADATA_REPETITIONS = 1

PROXY_ARGUMENTS = ""
PROXY_CACHE_READ_TOKENS = 0
PROXY_CACHED_TOKENS = 0
PROXY_CALL_ID = ""
PROXY_CHAT_CREATED = 0
PROXY_COMPLETION_CHARS = 0
PROXY_CONTENT_TYPE = "application/json"
PROXY_CREATED = 0
PROXY_DROP_MESSAGE_FIELDS = ()
PROXY_DROP_REQUEST_KEYS = ()
PROXY_EVENT_TYPE = ""
PROXY_FUNCTION_NAME = "unknown"
PROXY_INPUT_TOKENS = 0
PROXY_OUTPUT_INDEX = 0
PROXY_OUTPUT_TOKENS = 0
PROXY_PROMPT_CHARS = 0
PROXY_SEQ = 0
PROXY_TOOL_CALL_ID = ""
PROXY_TOTAL_TOKENS = 0
PROXY_TYPE = ""

RECORDS_MEMORY_STATS = (None, None)
RECORDS_SWAPPED_OUT_PAGES = 0

STATISTICS_BUCKET_COUNTS = (0, 0)
STATISTICS_FINAL_COUNT = 0
STATISTICS_UNRECORDED_REASON = "unrecorded"


def job_max_set_asides_per_slot(repetitions: int) -> int:
    return 2 * repetitions


def job_task_names() -> list:
    return []


def metadata_arms() -> list:
    return []


def metadata_host() -> dict:
    return {}


def metadata_host_profile() -> dict:
    return {}


def metadata_job() -> dict:
    return {}


def metadata_limits() -> dict:
    return {}


def metadata_model_card() -> dict:
    return {}


def metadata_task_set() -> dict:
    return {}


def metadata_tasks() -> list:
    return []


def proxy_function_state() -> dict:
    return {}


def run_recorded_task() -> dict:
    return {}


def task_environment() -> dict:
    return {}


def validity_docker_actor() -> dict:
    return {}


def validity_docker_attributes() -> dict:
    return {}
