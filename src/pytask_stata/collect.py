"""Collect tasks."""

from __future__ import annotations

import functools
import logging
import shlex
import subprocess
import warnings
from pathlib import Path
from typing import Any
from typing import cast

from pytask import Mark
from pytask import NodeInfo
from pytask import PathNode
from pytask import PTask
from pytask import PythonNode
from pytask import Session
from pytask import Task
from pytask import TaskWithoutPath
from pytask import has_mark
from pytask import hookimpl
from pytask import is_task_function
from pytask import parse_dependencies_from_task_function
from pytask import parse_products_from_task_function
from pytask import remove_marks

from pytask_stata.config import get_stata_state
from pytask_stata.serialization import SERIALIZERS
from pytask_stata.serialization import create_path_to_serialized
from pytask_stata.shared import convert_task_id_to_name_of_log_file
from pytask_stata.shared import stata

logger = logging.getLogger(__name__)


def run_stata_script(
    _executable: str,
    _script: Path,
    _options: list[str],
    _serialized: Path | None,
    _log_name: str,
    _cwd: Path,
    **_kwargs: Any,
) -> None:
    """Run a Stata do-file."""
    serialized_option = [] if _serialized is None else [_serialized.as_posix()]
    cmd = [
        _executable,
        "-e",
        "do",
        _script.as_posix(),
        *_options,
        *serialized_option,
        f"-{_log_name}",
    ]
    command = shlex.join(cmd)
    logger.info("Executing %s.", command)
    try:
        subprocess.run(cmd, cwd=_cwd, check=True)  # noqa: S603
    except subprocess.CalledProcessError as error:
        msg = (
            f"{_script.name} failed with exit code {error.returncode}.\n\n"
            f"Command:\n{command}"
        )
        raise RuntimeError(msg) from error


@hookimpl
def pytask_collect_task(
    session: Session, path: Path, name: str, obj: Any
) -> Task | None:
    """Perform some checks and prepare the task function."""
    __tracebackhide__ = True

    if (
        (name.startswith("task_") or has_mark(obj, "task"))
        and is_task_function(obj)
        and has_mark(obj, "stata")
    ):
        # Parse the @pytask.mark.stata decorator.
        obj, marks = remove_marks(obj, "stata")
        if len(marks) > 1:
            msg = (
                f"Task {name!r} has multiple @pytask.mark.stata marks, but only one is "
                "allowed."
            )
            raise ValueError(msg)

        mark = _parse_stata_mark(mark=marks[0])
        script = mark.kwargs["script"]
        options = mark.kwargs["options"] or []
        cast("Any", obj).pytask_meta.markers.append(mark)

        # Collect the nodes in @pytask.mark.julia and validate them.
        path_nodes = Path.cwd() if path is None else path.parent

        if isinstance(script, str):
            warnings.warn(
                "Passing a string to the @pytask.mark.stata parameter 'script' is "
                "deprecated. Please, use a pathlib.Path instead.",
                stacklevel=1,
            )
            script = Path(script)

        script_node = session.hook.pytask_collect_node(
            session=session,
            path=path_nodes,
            node_info=NodeInfo(
                arg_name="script", path=(), value=script, task_path=path, task_name=name
            ),
        )

        if not (isinstance(script_node, PathNode) and script_node.path.suffix == ".do"):
            msg = (
                "The 'script' keyword of the @pytask.mark.stata decorator must point "
                f"to a file with the .do suffix, but it is {script_node}."
            )
            raise ValueError(msg)

        options_node = session.hook.pytask_collect_node(
            session=session,
            path=path_nodes,
            node_info=NodeInfo(
                arg_name="_options",
                path=(),
                value=options,
                task_path=path,
                task_name=name,
            ),
        )

        state = get_stata_state(session.config)
        executable_node = session.hook.pytask_collect_node(
            session=session,
            path=path_nodes,
            node_info=NodeInfo(
                arg_name="_executable",
                path=(),
                value=state.executable,
                task_path=path,
                task_name=name,
            ),
        )

        cwd_node = session.hook.pytask_collect_node(
            session=session,
            path=path_nodes,
            node_info=NodeInfo(
                arg_name="_cwd",
                path=(),
                value=path.parent.as_posix(),
                task_path=path,
                task_name=name,
            ),
        )

        dependencies = parse_dependencies_from_task_function(
            session, path, name, path_nodes, obj
        )
        products = parse_products_from_task_function(
            session, path, name, path_nodes, obj
        )

        # Add script
        dependencies["_script"] = script_node
        dependencies["_options"] = options_node
        dependencies["_cwd"] = cwd_node
        dependencies["_executable"] = executable_node

        partialed = functools.partial(run_stata_script, _cwd=path.parent)
        markers = obj.pytask_meta.markers if hasattr(obj, "pytask_meta") else []  # ty: ignore[missing-attribute]

        task: PTask
        if path is None:
            task = TaskWithoutPath(
                name=name,
                function=partialed,
                depends_on=dependencies,
                produces=products,
                markers=markers,
            )
        else:
            task = Task(
                base_name=name,
                path=path,
                function=partialed,
                depends_on=dependencies,
                produces=products,
                markers=markers,
            )

        # Add log_name node that depends on the task id.
        if state.platform == "win32":
            log_name = convert_task_id_to_name_of_log_file(task)
        else:
            log_name = ""

        log_name_node = session.hook.pytask_collect_node(
            session=session,
            path=path_nodes,
            node_info=NodeInfo(
                arg_name="_log_name",
                path=(),
                value=PythonNode(value=log_name),
                task_path=path,
                task_name=name,
            ),
        )
        task.depends_on["_log_name"] = log_name_node

        suffix = mark.kwargs["suffix"]
        serialized = None if suffix is None else create_path_to_serialized(task, suffix)
        task.depends_on["_serialized"] = _collect_serialized_node(
            session=session,
            path_nodes=path_nodes,
            node_info=NodeInfo(
                arg_name="_serialized",
                path=(),
                value=PythonNode(value=serialized),
                task_path=path,
                task_name=name,
            ),
        )

        return task
    return None


def _collect_serialized_node(
    *,
    session: Session,
    path_nodes: Path,
    node_info: NodeInfo,
) -> PythonNode:
    """Collect the node for the serialized task configuration."""
    serialized_node = session.hook.pytask_collect_node(
        session=session,
        path=path_nodes,
        node_info=node_info,
    )
    return cast("PythonNode", serialized_node)


def _parse_stata_mark(mark: Mark) -> Mark:
    """Parse a Stata mark."""
    script, options, serializer, suffix = stata(**mark.kwargs)

    if options is not None and (serializer is not None or suffix is not None):
        msg = (
            "The @pytask.mark.stata interfaces cannot be mixed. Use either "
            "'options' for command line arguments or 'serializer'/'suffix' for "
            "serialized task arguments."
        )
        raise ValueError(msg)

    if options is None and serializer is None:
        serializer = "yaml"

    if isinstance(serializer, str) and serializer not in SERIALIZERS:
        msg = (
            f"Serializer {serializer!r} is not known. Available serializers are "
            f"{sorted(SERIALIZERS)}."
        )
        raise ValueError(msg)

    proposed_suffix = (
        SERIALIZERS[serializer]["suffix"]
        if isinstance(serializer, str) and serializer in SERIALIZERS and suffix is None
        else suffix
    )
    if serializer is not None and proposed_suffix is None:
        msg = "Missing suffix for serialized Stata task."
        raise ValueError(msg)
    parsed_kwargs = {
        "script": script or None,
        "options": options,
        "serializer": serializer,
        "suffix": proposed_suffix,
    }
    return Mark("stata", (), parsed_kwargs)
