"""Every default value in the runner, in one place.

A key that a job file, model card, record or upstream response may leave out takes its value from
here. Constants are named `<AREA>_<FIELD>`, where AREA is the package that reads them, grouped by
AREA and sorted within each group. A default computed from another value is a function.
"""

PROXY_ARGUMENTS = ""
PROXY_CACHED_TOKENS = 0
PROXY_CHAT_CREATED = 0
PROXY_CALL_ID = ""
PROXY_CREATED = 0
PROXY_EVENT_TYPE = ""
PROXY_FUNCTION_NAME = "unknown"
PROXY_FUNCTION_STATE = ()
PROXY_INPUT_TOKENS = 0
PROXY_OUTPUT_INDEX = 0
PROXY_OUTPUT_TOKENS = 0
PROXY_TOTAL_TOKENS = 0
PROXY_TOOL_CALL_ID = ""
PROXY_CACHE_READ_TOKENS = 0
PROXY_COMPLETION_CHARS = 0
PROXY_CONTENT_TYPE = "application/json"
PROXY_DROP_MESSAGE_FIELDS = ()
PROXY_DROP_REQUEST_KEYS = ()
PROXY_PROMPT_CHARS = 0
PROXY_SEQ = 0
PROXY_TYPE = ""
STATISTICS_BUCKET_COUNTS = (0, 0)
STATISTICS_FINAL_COUNT = 0
STATISTICS_UNRECORDED_REASON = "unrecorded"
EVIDENCE_ARMS = ()
EVIDENCE_COUNT = 0
EVIDENCE_HOST = ()
EVIDENCE_HOST_PROFILE = ()
EVIDENCE_JOB = ()
EVIDENCE_LIMITS = ()
EVIDENCE_MEMORY_STATS = (None, None)
EVIDENCE_PROMPTING = "direct"
EVIDENCE_REF = "unknown"
EVIDENCE_REQUESTS = ()
EVIDENCE_SAMPLER_INTERVAL_S = 10.0
EVIDENCE_SAMPLES = ()
EVIDENCE_TASKS = ()
EVIDENCE_TASK_SET = ()
EVIDENCE_UNSET_ENVIRONMENT_VALUE = ""
EVIDENCE_VERDICTS = ()


def evidence_max_set_asides_per_slot(repetitions: int) -> int:
HARBOR_PHASE_NETWORK_POLICIES = ()
HARBOR_ENVIRONMENT = ()
HARBOR_TIMEOUT_MULTIPLIER = 1.0
HARNESS_WITHDRAWN_REASON = ""
JOB_HOST_PORTS = "unknown"
JOB_IMAGES = "prebuilt"
JOB_INCLUDE = ()
JOB_PROMPTING = "direct"
RECORDS_SWAPPED_OUT_PAGES = 0
RUN_ENVIRONMENT = ()
RUN_EMPTY_MAPPING = ()
RUN_LISTEN_PORTS = "listen_ports"
RUN_SWAPPED_OUT_PAGES = 0
RUN_TIMEOUT_MULTIPLIER = 1.0


def run_max_set_asides(repetitions: int) -> int:
    return 2 * repetitions
