"""Configure pytask."""

from __future__ import annotations

import shutil
import sys
from typing import Any

import click
from pytask import CliOption
from pytask import hookimpl

from pytask_stata.shared import STATA_COMMANDS


@hookimpl
def pytask_config_schema(schema: Any) -> None:
    """Register typed configuration options for pytask-stata."""
    schema.add_option(
        "plugins.stata.stata",
        default=None,
        type=str,
        help=(
            "Path or name of the Stata executable. By default, pytask-stata searches "
            "for an installed Stata executable on PATH."
        ),
        commands=("*",),
        aliases=("stata",),
        plugin="stata",
    )
    schema.add_option(
        "plugins.stata.stata_keep_log",
        default=False,
        type=bool,
        help="Do not remove the log files produced while running do-files.",
        commands=("build",),
        aliases=("stata_keep_log",),
        plugin="stata",
        cli=CliOption(("--stata-keep-log",), is_flag=True),
    )
    schema.add_option(
        "plugins.stata.stata_check_log_lines",
        default=10,
        type=click.IntRange(min=1),
        help=(
            "Number of lines of the log file to consider when searching for "
            "non-zero exit codes."
        ),
        commands=("build",),
        aliases=("stata_check_log_lines",),
        plugin="stata",
        cli=CliOption(("--stata-check-log-lines",)),
    )


@hookimpl
def pytask_parse_config(config: dict[str, Any]) -> None:
    """Register the Stata marker and resolve the Stata executable."""
    config["markers"]["stata"] = "Tasks which are executed with Stata."
    config["platform"] = sys.platform

    view = config.for_plugin("stata")  # ty: ignore[missing-attribute]
    if not view.get_value("stata"):
        view.set_value(
            "stata",
            next(
                (
                    executable
                    for executable in STATA_COMMANDS
                    if shutil.which(executable)
                ),
                None,
            ),
        )
