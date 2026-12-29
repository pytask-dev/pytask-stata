"""Configure pytask."""

from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass

import click
from pytask import CliOption
from pytask import ConfigSchema
from pytask import LegacyConfigDict
from pytask import OptionKey
from pytask import hookimpl

from pytask_stata.shared import STATA_COMMANDS

EXECUTABLE: OptionKey[str | None] = OptionKey("executable", namespace="stata")
KEEP_LOG: OptionKey[bool] = OptionKey("keep_log", namespace="stata")
CHECK_LOG_LINES: OptionKey[int] = OptionKey("check_log_lines", namespace="stata")


@dataclass(frozen=True)
class StataState:
    """Derived runtime state for pytask-stata."""

    executable: str | None
    platform: str = sys.platform


def get_stata_state(config: LegacyConfigDict) -> StataState:
    """Return the derived runtime state stored for pytask-stata."""
    state = config.for_plugin("stata").get_state(None)
    if isinstance(state, StataState):
        return state
    msg = "Stata runtime state has not been initialized."
    raise RuntimeError(msg)


def _find_stata_executable() -> str | None:
    return next(
        (executable for executable in STATA_COMMANDS if shutil.which(executable)),
        None,
    )


@hookimpl
def pytask_config_schema(schema: ConfigSchema) -> None:
    """Register typed configuration options for pytask-stata."""
    plugin_schema = schema.for_plugin("stata")
    plugin_schema.add_option(
        "executable",
        default=None,
        type=str,
        help=(
            "Path or name of the Stata executable. By default, pytask-stata searches "
            "for an installed Stata executable on PATH."
        ),
        aliases=("stata",),
    )
    plugin_schema.add_option(
        "keep_log",
        default=False,
        type=bool,
        help="Do not remove the log files produced while running do-files.",
        commands=("build",),
        aliases=("stata_keep_log",),
        cli=CliOption(("--stata-keep-log",), is_flag=True),
    )
    plugin_schema.add_option(
        "check_log_lines",
        default=10,
        type=click.IntRange(min=1),
        help=(
            "Number of lines of the log file to consider when searching for "
            "non-zero exit codes."
        ),
        commands=("build",),
        aliases=("stata_check_log_lines",),
        cli=CliOption(("--stata-check-log-lines",)),
    )


@hookimpl
def pytask_parse_config(config: LegacyConfigDict) -> None:
    """Register the Stata marker and derive the effective executable."""
    config["markers"]["stata"] = "Tasks which are executed with Stata."
    view = config.for_plugin("stata")
    configured = view.get_value(EXECUTABLE)
    executable = configured or _find_stata_executable()
    view.set_state(StataState(executable=executable, platform=sys.platform))
