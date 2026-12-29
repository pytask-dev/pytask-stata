from __future__ import annotations

import logging
import shlex
import subprocess
import sys
import textwrap
from contextlib import ExitStack as does_not_raise  # noqa: N813
from pathlib import Path

import pytest
from pytask import Config
from pytask import ExitCode
from pytask import Mark
from pytask import PathNode
from pytask import PythonNode
from pytask import Session
from pytask import Task
from pytask import build
from pytask import cli
from pytask import console

from pytask_stata.collect import run_stata_script
from pytask_stata.config import STATA_COMMANDS
from pytask_stata.config import StataState
from pytask_stata.execute import pytask_execute_task_setup
from pytask_stata.execute import pytask_execute_task_teardown
from tests.conftest import needs_stata


def _make_config(
    *,
    executable: str | None,
    platform: str,
    keep_log: bool = False,
    check_log_lines: int = 10,
) -> Config:
    config = Config(
        {
            "plugins.stata.keep_log": keep_log,
            "plugins.stata.check_log_lines": check_log_lines,
        }
    )
    config.set_plugin_state(
        "stata", StataState(executable=executable, platform=platform)
    )
    return config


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


def test_run_stata_script_quotes_command_in_log_without_writing_to_streams(
    tmp_path, monkeypatch, caplog, capsys
):
    script = tmp_path / "script.do"
    serialized = tmp_path / "config.yaml"
    options = ["--label", "two words", "--quote", 'it\'s "quoted"']
    expected_cmd = [
        "stata",
        "-e",
        "do",
        script.as_posix(),
        *options,
        serialized.as_posix(),
        "-task_example",
    ]
    calls = []

    def fake_run(cmd, *, cwd, check):
        calls.append((cmd, cwd, check))

    monkeypatch.setattr("pytask_stata.collect.subprocess.run", fake_run)

    with caplog.at_level(logging.INFO, logger="pytask_stata.collect"):
        run_stata_script(
            _executable="stata",
            _script=script,
            _options=options,
            _serialized=serialized,
            _log_name="task_example",
            _cwd=tmp_path,
        )

    assert calls == [(expected_cmd, tmp_path, True)]
    records = [r for r in caplog.records if r.name == "pytask_stata.collect"]
    assert len(records) == 1
    assert records[0].levelno == logging.INFO
    assert records[0].getMessage() == f"Executing {shlex.join(expected_cmd)}."
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def test_run_stata_script_raises_runtime_error_on_subprocess_failure(
    tmp_path, monkeypatch, capsys
):
    script = tmp_path / "script.do"
    options = ["--label", "two words", "--quote", 'it\'s "quoted"']
    expected_cmd = [
        "stata",
        "-e",
        "do",
        script.as_posix(),
        *options,
        "-task_example",
    ]
    exit_code = 7
    failure = subprocess.CalledProcessError(
        exit_code, expected_cmd, output="stdout", stderr="stderr"
    )

    def fake_run(cmd, *, cwd, check):
        assert cwd == tmp_path
        assert cmd == expected_cmd
        assert check is True
        raise failure

    monkeypatch.setattr("pytask_stata.collect.subprocess.run", fake_run)

    with pytest.raises(RuntimeError) as exc_info:
        run_stata_script(
            _executable="stata",
            _script=script,
            _options=options,
            _serialized=None,
            _log_name="task_example",
            _cwd=tmp_path,
        )

    message = str(exc_info.value)
    assert message.splitlines()[0] == f"script.do failed with exit code {exit_code}."
    assert message == (
        f"script.do failed with exit code {exit_code}.\n\n"
        f"Command:\n{shlex.join(expected_cmd)}"
    )
    assert "'two words'" in message
    assert exc_info.value.__cause__ is failure
    assert failure.returncode == exit_code
    assert failure.cmd == expected_cmd
    assert failure.output == "stdout"
    assert failure.stderr == "stderr"
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == ""


def _prepare_failing_stata_cli_project(tmp_path, monkeypatch):
    project = (
        tmp_path
        / "nested"
        / "very"
        / "long"
        / "disposable"
        / "project"
        / "directory"
        / "for"
        / "cli"
        / "diagnostics"
    )
    project.mkdir(parents=True)
    task_source = """
    from pathlib import Path

    import pytask


    @pytask.mark.stata(
        script=Path("script.do"),
        options=["--label", "two words"],
    )
    def task_run_do_file():
        pass
    """
    project.joinpath("task_example.py").write_text(textwrap.dedent(task_source))
    script = project / "script.do"
    script.write_text("display 1\n", encoding="utf-8")

    monkeypatch.setattr("pytask_stata.config.shutil.which", lambda _: "stata")

    marker = "STDERR_MARKER_FROM_FAKE_STATA"
    calls = []

    def fake_run(cmd, *, cwd, check):
        calls.append((list(cmd), cwd, check))
        sys.stderr.write(f"{marker}\n")
        sys.stderr.flush()
        raise subprocess.CalledProcessError(7, cmd)

    monkeypatch.setattr("pytask_stata.collect.subprocess.run", fake_run)
    return project, script, marker, calls


def _has_tb_option():
    command = cli.commands.get("build")
    return command is not None and any(param.name == "tb" for param in command.params)


@pytest.mark.skipif(not _has_tb_option(), reason="pytask does not support --tb.")
@pytest.mark.parametrize("width", [80, 160])
def test_cli_tb_line_keeps_concise_error_hidden_command_and_stderr(
    runner, tmp_path, monkeypatch, width
):
    monkeypatch.setattr(console, "width", width)
    project, script, marker, calls = _prepare_failing_stata_cli_project(
        tmp_path, monkeypatch
    )

    result = runner.invoke(cli, [project.as_posix(), "--tb=line"])

    assert result.exit_code == ExitCode.FAILED
    output = result.output
    failure_line = next(line for line in output.splitlines() if "RuntimeError" in line)
    assert "script.do" in failure_line
    assert "failed with exit code 7" in failure_line
    assert "Command:" not in output
    assert "-e do" not in output
    assert f"{STATA_COMMANDS[0]} -e" not in output
    assert "--label" not in output
    assert "two words" not in output
    assert str(script) not in output
    assert script.as_posix() not in output
    assert "Captured" not in output
    assert marker not in output
    assert len(calls) == 1
    assert calls[0][0][0] == STATA_COMMANDS[0]
    assert "--label" in calls[0][0]
    assert "two words" in calls[0][0]


def test_cli_auto_traceback_shows_command_and_captured_stderr(
    runner, tmp_path, monkeypatch
):
    monkeypatch.setattr(console, "width", 80)
    project, script, marker, calls = _prepare_failing_stata_cli_project(
        tmp_path, monkeypatch
    )

    result = runner.invoke(cli, [project.as_posix()])

    assert result.exit_code == ExitCode.FAILED
    output = result.output
    normalized = " ".join(output.split())
    compact = "".join(output.split())
    assert "script.do failed with exit code 7.\n\nCommand:\n" in output
    assert "Command:" in normalized
    assert f"{STATA_COMMANDS[0]} -e do" in normalized
    assert script.as_posix() in compact
    assert "--label 'two words'" in normalized
    assert "".join(shlex.join(calls[0][0]).split()) in compact
    assert "returned non-zero exit status 7" in normalized
    assert "CalledProcessError" in normalized
    assert "Captured stderr" in normalized
    assert marker in output
    assert len(calls) == 1
    assert calls[0][0][0] == STATA_COMMANDS[0]
    assert "--label" in calls[0][0]
    assert "two words" in calls[0][0]


def _make_stata_task(tmp_path, script, log_name="task_example_py_task_example"):
    return Task(
        base_name="task_example",
        path=tmp_path / "task_example.py",
        function=lambda: None,
        depends_on={
            "_script": PathNode(path=script),
            "_log_name": PythonNode(value=log_name),
        },
        markers=[Mark("stata", (), {})],
    )


@pytest.mark.parametrize("platform", ["win32", "linux", "darwin"])
@pytest.mark.parametrize("keep_log", [True, False])
def test_pytask_execute_task_teardown_reports_error_in_log(
    tmp_path, platform, keep_log
):
    script = tmp_path / "script.do"
    script.touch()
    log_name = "task_example_py_task_example"
    path_to_log = (
        tmp_path / f"{log_name}.log"
        if platform == "win32"
        else script.with_suffix(".log")
    )
    path_to_log.write_text(
        "first line\nsecond line\nr(601)\nlast line", encoding="utf-8"
    )
    task = _make_stata_task(tmp_path, script, log_name)
    session = Session(
        config={
            "platform": platform,
            "stata_check_log_lines": 3,
            "stata_keep_log": keep_log,
        }
    )

    with pytest.raises(RuntimeError) as exc_info:
        pytask_execute_task_teardown(session, task)

    message = str(exc_info.value)
    first_line = message.splitlines()[0]
    assert str(script) in first_line
    assert "r(601)" in first_line
    assert "second line" in message
    assert "last line" in message
    assert "first line" not in message
    if keep_log:
        assert path_to_log.exists()
    else:
        assert not path_to_log.exists()


@pytest.mark.parametrize("platform", ["win32", "linux"])
def test_pytask_execute_task_teardown_ignores_error_outside_log_tail(
    tmp_path, platform
):
    script = tmp_path / "script.do"
    script.touch()
    log_name = "task_example_py_task_example"
    path_to_log = (
        tmp_path / f"{log_name}.log"
        if platform == "win32"
        else script.with_suffix(".log")
    )
    path_to_log.write_text("r(601)\nline one\nline two\nline three", encoding="utf-8")
    task = _make_stata_task(tmp_path, script, log_name)
    session = Session(
        config={
            "platform": platform,
            "stata_check_log_lines": 2,
            "stata_keep_log": False,
        }
    )

    pytask_execute_task_teardown(session, task)

    assert path_to_log.exists()


def test_pytask_execute_task_teardown_ignores_task_without_stata_mark(tmp_path):
    task = Task(
        base_name="task_example",
        path=tmp_path / "task_example.py",
        function=lambda: None,
        markers=[],
    )
    session = Session(config={})

    pytask_execute_task_teardown(session, task)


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
