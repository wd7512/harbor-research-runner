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
