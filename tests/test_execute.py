from __future__ import annotations

import sys
import textwrap
from contextlib import ExitStack as does_not_raise  # noqa: N813
from pathlib import Path
from typing import Any
from typing import cast

import pytest
from pytask import ExitCode
from pytask import LegacyConfigDict
from pytask import Mark
from pytask import PythonNode
from pytask import Session
from pytask import Task
from pytask import build
from pytask import cli

from pytask_stata.config import STATA_COMMANDS
from pytask_stata.config import StataState
from pytask_stata.execute import pytask_execute_task_setup
from tests.conftest import needs_stata


def _make_config(
    *,
    executable: str | None,
    platform: str,
    keep_log: bool = False,
    check_log_lines: int = 10,
) -> dict[str, Any]:
    config = LegacyConfigDict(
        {
            "plugins.stata.keep_log": keep_log,
            "plugins.stata.check_log_lines": check_log_lines,
        }
    )
    config.set_plugin_state(
        "stata", StataState(executable=executable, platform=platform)
    )
    return cast("dict[str, Any]", config)


@pytest.mark.parametrize(
    ("stata", "expectation"),
    [(executable, does_not_raise()) for executable in STATA_COMMANDS]
    + [(None, pytest.raises(RuntimeError, match="Stata is needed"))],
)
@pytest.mark.parametrize("platform", ["win32", "linux", "darwin"])
def test_pytask_execute_task_setup_raise_error(stata, platform, expectation):
    """Make sure that the task setup raises errors."""
    # Act like r is installed since we do not test this.
    task = Task(
        base_name="task_example",
        path=Path(),
        function=lambda: None,
        markers=[Mark("stata", (), {})],
    )

    session = Session(config=_make_config(executable=stata, platform=platform))

    with expectation:
        pytask_execute_task_setup(session, task)


def test_pytask_execute_task_setup_serializes_keyword_arguments(tmp_path):
    path_to_serialized = tmp_path / "config.txt"
    product = tmp_path / "out.dta"

    def serializer(kwargs):
        return f"produces={kwargs['produces']};_input={kwargs['_input']}"

    task = Task(
        base_name="task_example",
        path=tmp_path / "task_example.py",
        function=lambda: None,
        depends_on={
            "_serialized": PythonNode(value=path_to_serialized),
            "_script": PythonNode(value=tmp_path / "script.do"),
            "_options": PythonNode(value=[]),
            "_log_name": PythonNode(value=""),
            "_input": PythonNode(value="input.dta"),
            "produces": PythonNode(value=product),
        },
        markers=[
            Mark(
                "stata",
                (),
                {
                    "script": "script.do",
                    "serializer": serializer,
                    "suffix": ".txt",
                },
            )
        ],
    )
    session = Session(config=_make_config(executable="stata", platform=sys.platform))

    pytask_execute_task_setup(session, task)

    assert path_to_serialized.read_text() == (
        f"produces={product.as_posix()};_input=input.dta"
    )


@needs_stata
def test_run_do_file_with_yaml_config(runner, tmp_path):
    task_source = """
    import pytask
    from pathlib import Path

    @pytask.mark.stata(script="script.do")
    def task_run_do_file(produces=Path("auto.dta")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    do_file = """
    args config
    yaml read using "`config'", locals replace
    local produces = r(yaml_produces)
    sysuse auto, clear
    save "`produces'", replace
    """
    tmp_path.joinpath("script.do").write_text(textwrap.dedent(do_file))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("auto.dta").exists()


@needs_stata
def test_run_do_file_without_task_arguments(runner, tmp_path):
    task_source = """
    import pytask

    @pytask.mark.stata(script="script.do")
    def task_run_do_file():
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    do_file = """
    sysuse auto, clear
    save "auto.dta", replace
    """
    tmp_path.joinpath("script.do").write_text(textwrap.dedent(do_file))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("auto.dta").exists()
    assert not tmp_path.joinpath(".pytask", "pytask-stata").exists()


@needs_stata
def test_run_do_file_with_supported_yaml_values(runner, tmp_path):
    task_source = """
    from pathlib import Path

    import pytask


    @pytask.task(
        kwargs={
            "string_value": "hello",
            "integer_value": 42,
            "float_value": 3.14,
            "bool_value": True,
            "none_value": None,
            "path_value": Path("input.txt"),
            "list_numbers": [1, 2],
            "tuple_strings": ("a", "b"),
            "nested_mapping": {
                "child_int": 1,
                "child_bool": False,
                "child_string": "value",
            },
        }
    )
    @pytask.mark.stata(script="script.do")
    def task_run_do_file(produces=Path("supported.dta")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))
    tmp_path.joinpath("input.txt").write_text("input")

    do_file = """
    args config
    yaml read using "`config'", locals replace
    yaml validate, ///
        required(string_value integer_value float_value bool_value none_value ///
            path_value list_numbers list_numbers_1 list_numbers_2 ///
            tuple_strings tuple_strings_1 tuple_strings_2 nested_mapping ///
            nested_mapping_child_int nested_mapping_child_bool ///
            nested_mapping_child_string produces) ///
        types(integer_value:numeric float_value:numeric bool_value:boolean ///
            none_value:null nested_mapping_child_bool:boolean)
    yaml get nested_mapping, attributes(child_int child_bool child_string) quiet
    local produces = r(yaml_produces)
    sysuse auto, clear
    save "`produces'", replace
    """
    tmp_path.joinpath("script.do").write_text(textwrap.dedent(do_file))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("supported.dta").exists()


@needs_stata
def test_run_do_file(runner, tmp_path):
    task_source = """
    import pytask
    from pathlib import Path

    @pytask.mark.stata(script="script.do")
    def task_run_do_file(produces=Path("auto.dta")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    do_file = """
    sysuse auto, clear
    save auto
    """
    tmp_path.joinpath("script.do").write_text(textwrap.dedent(do_file))

    result = runner.invoke(cli, [tmp_path.as_posix(), "--stata-keep-log"])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("auto.dta").exists()

    if sys.platform == "win32":
        assert tmp_path.joinpath("task_example_py_task_run_do_file.log").exists()
    else:
        assert tmp_path.joinpath("script.log").exists()


@needs_stata
def test_run_do_file_w_task_decorator(runner, tmp_path):
    task_source = """
    import pytask
    from pathlib import Path
    from pytask import task

    @task
    @pytask.mark.stata(script="script.do")
    def run_do_file(produces=Path("auto.dta")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    do_file = """
    sysuse auto, clear
    save auto
    """
    tmp_path.joinpath("script.do").write_text(textwrap.dedent(do_file))

    result = runner.invoke(cli, [tmp_path.as_posix(), "--stata-keep-log"])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("auto.dta").exists()

    if sys.platform == "win32":
        assert tmp_path.joinpath("task_example_py_run_do_file.log").exists()
    else:
        assert tmp_path.joinpath("script.log").exists()


@needs_stata
def test_run_do_file_with_dependency(runner, tmp_path):
    task_source = """
    import pytask
    from pathlib import Path

    @pytask.mark.stata(script="script.do")
    def task_run_do_file(depends_on=Path("input.dta"), produces=Path("auto.dta")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))
    tmp_path.joinpath("input.dta").write_text("content")

    do_file = """
    sysuse auto, clear
    save auto
    """
    tmp_path.joinpath("script.do").write_text(textwrap.dedent(do_file))

    result = runner.invoke(cli, [tmp_path.as_posix(), "--stata-keep-log"])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("auto.dta").exists()


@needs_stata
def test_run_do_file_with_dependency_from_task_kwargs(runner, tmp_path):
    task_source = """
    import pytask
    from pathlib import Path
    from pytask import task

    @task(kwargs={"depends_on": Path("input.dta")})
    @pytask.mark.stata(script="script.do")
    def task_run_do_file(produces=Path("auto.dta")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))
    tmp_path.joinpath("input.dta").write_text("content")

    do_file = """
    sysuse auto, clear
    save auto
    """
    tmp_path.joinpath("script.do").write_text(textwrap.dedent(do_file))

    result = runner.invoke(cli, [tmp_path.as_posix(), "--stata-keep-log"])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("auto.dta").exists()


def test_raise_error_if_stata_is_not_found(tmp_path, monkeypatch):
    task_source = """
    from pytask import mark, task

    @task(kwargs={"produces": "out.dta"})
    @mark.stata(script="script.do")
    def task_run_do_file():
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))
    tmp_path.joinpath("script.do").write_text(textwrap.dedent("1 + 1"))

    # Hide Stata if available.
    monkeypatch.setattr(
        "pytask_stata.config.shutil.which",
        lambda x: None,  # noqa: ARG005
    )

    session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.FAILED
    exc_info = session.execution_reports[0].exc_info
    assert exc_info is not None
    assert isinstance(exc_info[1], RuntimeError)


@needs_stata
def test_run_do_file_w_wrong_cmd_option(runner, tmp_path):
    """Apparently, Stata simply discards wrong cmd options."""
    task_source = """
    import pytask
    from pathlib import Path

    @pytask.mark.stata(script="script.do", options="--wrong-flag")
    def task_run_do_file(produces=Path("out.dta")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    do_file = """
    sysuse auto, clear
    save out
    """
    tmp_path.joinpath("script.do").write_text(textwrap.dedent(do_file))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("out.dta").exists()


@needs_stata
def test_run_do_file_by_passing_path(runner, tmp_path):
    """Replicates example under "Command Line Arguments" in Readme."""
    task_source = """
    import pytask
    from pathlib import Path

    @pytask.mark.stata(script="script.do", options=Path(__file__).parent / "auto.dta")
    def task_run_do_file(produces=Path("auto.dta")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    do_file = """
    args produces
    sysuse auto, clear
    save "`produces'"
    """
    tmp_path.joinpath("script.do").write_text(textwrap.dedent(do_file))

    result = runner.invoke(cli, [tmp_path.as_posix()])
    assert result.exit_code == ExitCode.OK


@needs_stata
def test_run_do_file_fails_with_stata_error(runner, tmp_path):
    task_source = """
    import pytask
    from pathlib import Path

    @pytask.mark.stata(script="script.do")
    def task_run_do_file(produces=Path("out.dta")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    do_file = """
    error 601
    """
    tmp_path.joinpath("script.do").write_text(textwrap.dedent(do_file))

    result = runner.invoke(cli, [tmp_path.as_posix()])

    assert result.exit_code == ExitCode.FAILED
    assert "r(601)" in result.output


@needs_stata
def test_run_do_file_fails_with_multiple_marks(runner, tmp_path):
    task_source = """
    import pytask
    from pathlib import Path

    @pytask.mark.stata(script="script.do")
    @pytask.mark.stata(script="script.do")
    def task_run_do_file(produces=Path("auto.dta")):
        pass
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))
    tmp_path.joinpath("script.do").touch()

    result = runner.invoke(cli, [tmp_path.as_posix(), "--stata-keep-log"])

    assert result.exit_code == ExitCode.COLLECTION_FAILED
    assert "has multiple @pytask.mark.stata marks" in result.output


@needs_stata
def test_with_task_without_path(runner, tmp_path):
    task_source = """
    import pytask
    from pathlib import Path
    from pytask import task

    task_example = pytask.mark.stata(script="script.do")(
        task(kwargs={"produces": Path("auto.dta")})(lambda produces: None)
    )
    """
    tmp_path.joinpath("task_example.py").write_text(textwrap.dedent(task_source))

    do_file = """
    sysuse auto, clear
    save auto
    """
    tmp_path.joinpath("script.do").write_text(textwrap.dedent(do_file))

    result = runner.invoke(cli, [tmp_path.as_posix(), "--stata-keep-log"])

    assert result.exit_code == ExitCode.OK
    assert tmp_path.joinpath("auto.dta").exists()

    if sys.platform == "win32":
        assert tmp_path.joinpath("task_example_py_lambda.log").exists()
    else:
        assert not tmp_path.joinpath("task_example_py_lambda.log").exists()
