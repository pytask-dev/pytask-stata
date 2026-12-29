"""Configure pytask."""

from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass

import click
from pytask import CliOption
from pytask import Config
from pytask import ConfigSchema
from pytask import Option
from pytask import StashKey
from pytask import hookimpl

from pytask_stata.shared import STATA_COMMANDS


@dataclass(frozen=True)
class StataState:
    """Derived runtime state for pytask-stata."""

    executable: str | None
    platform: str = sys.platform


STATA_STATE = StashKey[StataState]()


def get_stata_state(config: Config) -> StataState:
    """Return the derived runtime state stored for pytask-stata."""
    state = config.stash.get(STATA_STATE, None)
    if isinstance(state, StataState):
        return state
    msg = "Stata runtime state has not been initialized."
    raise RuntimeError(msg)


def _find_stata_executable() -> str | None:
    return next(
        (executable for executable in STATA_COMMANDS if shutil.which(executable)),
        None,
    )


EXECUTABLE = Option[str | None](
    "plugins.stata.executable",
    default=None,
    type=str,
    help=(
        "Path or name of the Stata executable. By default, pytask-stata searches "
        "for an installed Stata executable on PATH."
    ),
    aliases=("stata",),
)
KEEP_LOG = Option[bool](
    "plugins.stata.keep_log",
    default=False,
    type=bool,
    help="Do not remove the log files produced while running do-files.",
    commands=("build",),
    aliases=("stata_keep_log",),
    cli=CliOption(("--stata-keep-log",), is_flag=True),
)
CHECK_LOG_LINES = Option[int](
    "plugins.stata.check_log_lines",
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
def pytask_config_schema(schema: ConfigSchema) -> None:
    """Register typed configuration options for pytask-stata."""
    schema.register(EXECUTABLE, KEEP_LOG, CHECK_LOG_LINES)


@hookimpl
def pytask_parse_config(config: Config) -> None:
    """Register the Stata marker and derive the effective executable."""
    config["markers"]["stata"] = "Tasks which are executed with Stata."
    configured = config[EXECUTABLE]
    executable = configured or _find_stata_executable()
    config.stash[STATA_STATE] = StataState(executable=executable, platform=sys.platform)
