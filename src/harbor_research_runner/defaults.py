"""Every default value in the runner, in one place.

A key that a job file, model card, record or upstream response may leave out takes its value from
here. Constants are named `<AREA>_<FIELD>`, where AREA is the package that reads them, grouped by
AREA and sorted within each group. A default computed from another value is a function.
"""
