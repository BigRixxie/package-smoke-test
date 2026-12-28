class ConfigError(Exception):
    """The configuration or the command line is wrong. Nothing was tested."""


class CheckFailed(Exception):
    """The package did not pass a check. The message says what to do about it."""
