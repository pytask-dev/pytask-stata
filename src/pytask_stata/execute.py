"""Execute tasks."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from typing import cast

from pytask import PPathNode
from pytask import PTask
from pytask import PTaskWithPath
from pytask import PythonNode
from pytask import Session
from pytask import has_mark
from pytask import hookimpl
from pytask.tree_util import tree_map

from pytask_stata.config import CHECK_LOG_LINES
from pytask_stata.config import KEEP_LOG
from pytask_stata.config import get_stata_state
from pytask_stata.serialization import serialize_keyword_arguments
from pytask_stata.shared import STATA_COMMANDS

_INTERNAL_ARGUMENTS = {
    "_script",
    "_options",
    "_cwd",
    "_executable",
    "_log_name",
    "_serialized",
}


@hookimpl
def pytask_execute_task_setup(session: Session, task: PTask) -> None:
    """Check if Stata is found on the PATH."""
    config = session.config
    state = get_stata_state(config)
    if has_mark(task, "stata") and state.executable is None:
        msg = (
            "Stata is needed to run do-files, but it is not found on your PATH.\n\n"
            f"We are looking for one of {STATA_COMMANDS} on your PATH. If you have a"
            "different Stata executable, please, file an issue at "
            "https://github.com/pytask-dev/pytask-stata."
        )
        raise RuntimeError(msg)

    marks = list(task.markers)
    stata_marks = [mark for mark in marks if mark.name == "stata"]
    if stata_marks:
        serializer = stata_marks[0].kwargs.get("serializer")
        if serializer is None:
            return

        serialized_node = task.depends_on["_serialized"]
        if not isinstance(serialized_node, PythonNode):
            msg = "Expected '_serialized' dependency to be a PythonNode."
            raise TypeError(msg)

        kwargs = _collect_stata_keyword_arguments(task)
        if not kwargs:
            serialized_node.value = None
            return

        if not isinstance(serialized_node.value, Path):
            msg = "Expected '_serialized' dependency to contain a pathlib.Path."
            raise TypeError(msg)

        path_to_serialized = serialized_node.value
        path_to_serialized.parent.mkdir(parents=True, exist_ok=True)
        serialize_keyword_arguments(serializer, path_to_serialized, kwargs)


def _collect_stata_keyword_arguments(task: PTask) -> dict[str, Any]:
    """Collect keyword arguments passed to the Stata config file."""
    kwargs: dict[str, Any] = {
        **tree_map(
            lambda node: (
                node.path.as_posix() if isinstance(node, PPathNode) else node.value
            ),
            task.depends_on,
        ),
        **tree_map(
            lambda node: (
                node.path.as_posix() if isinstance(node, PPathNode) else node.value
            ),
            task.produces,
        ),
    }
    return {
        key: value for key, value in kwargs.items() if key not in _INTERNAL_ARGUMENTS
    }


@hookimpl
def pytask_execute_task_teardown(session: Session, task: PTask) -> None:
    """Check if the log file contains no error code.

    Stata has the weird behavior of always returning an exit code of 0 even if an error
    occurred. Therefore, we need to parse the real error code from the log files.

    Error codes have a preceding r and a number enclosed in round brackets like ``r(1)``
    or ``r(601)``.

    """
    if has_mark(task, "stata"):
        script_node = task.depends_on["_script"]
        if isinstance(script_node, PPathNode):
            path_to_script = script_node.path
        else:
            path_to_script = Path(cast("PythonNode", script_node).load())

        config = session.config
        state = get_stata_state(config)
        view = config.for_plugin("stata")
        if state.platform == "win32":
            log_name_node = task.depends_on["_log_name"]
            log_name = cast("PythonNode", log_name_node).load()
            if isinstance(task, PTaskWithPath):
                path_to_log = task.path.with_name(log_name).with_suffix(".log")
            else:
                path_to_log = Path.cwd() / f"{log_name}.log"
        else:
            path_to_log = path_to_script.with_suffix(".log")

        n_lines = view.get_value(CHECK_LOG_LINES)

        log = path_to_log.read_text()
        log_tail = log.split("\n")[-n_lines:]
        for line in log_tail:
            error_found = re.match(r"r\(([0-9]+)\)", line)

            if error_found:
                if not view.get_value(KEEP_LOG):
                    path_to_log.unlink()

                raise RuntimeError(
                    f"Stata reported {error_found.group(0)} while running "
                    f"{path_to_script}.\n\n"
                    f"Here are the last {n_lines} lines of the log "
                    f"{path_to_log}:\n\n" + "\n".join(log_tail)
                )
