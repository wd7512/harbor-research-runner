Every default value now lives in `defaults.py`. Any `.get(key, default)` must take its default from there; `tests/integration/test_defaults.py` fails on any other default and names the file and line.
