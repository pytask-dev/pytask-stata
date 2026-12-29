from __future__ import annotations

import json
import textwrap
import tomllib
import warnings

import pytest
from pytask import ExitCode
from pytask import PytaskWarning
from pytask import build
from pytask import cli

from pytask_stata.shared import STATA_COMMANDS

DEFAULT_LOG_LINES = 10
CUSTOM_LOG_LINES = 5
LEGACY_LOG_LINES = 7


def _write_pyproject(tmp_path, config: str) -> None:
    tmp_path.joinpath("pyproject.toml").write_text(textwrap.dedent(config))


def test_marker_is_configured(tmp_path):
    session = build(paths=tmp_path)

    assert "plugins.stata.stata" in session.config
    assert "stata" in session.config["markers"]


def test_default_values_and_stata_resolution(tmp_path, monkeypatch):
    detected = STATA_COMMANDS[0] if STATA_COMMANDS else None
    monkeypatch.setattr(
        "pytask_stata.config.shutil.which",
        lambda executable: f"/mock/{executable}",
    )

    session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    view = session.config.for_plugin("stata")  # ty: ignore[missing-attribute]
    assert view.get_value("stata") == detected
    assert view.get_value("stata_keep_log") is False
    assert view.get_value("stata_check_log_lines") == DEFAULT_LOG_LINES
    assert session.config["plugins.stata.stata"] == detected
    assert session.config["plugins.stata.stata_keep_log"] is False
    assert session.config["plugins.stata.stata_check_log_lines"] == DEFAULT_LOG_LINES


def test_reading_values_from_canonical_config_file(tmp_path):
    _write_pyproject(
        tmp_path,
        """
        [tool.pytask.plugins.stata]
        stata = "/custom/Stata"
        stata_keep_log = true
        stata_check_log_lines = 5
        """,
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error", PytaskWarning)
        session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    view = session.config.for_plugin("stata")  # ty: ignore[missing-attribute]
    assert view.get_value("stata") == "/custom/Stata"
    assert view.get_value("stata_keep_log") is True
    assert view.get_value("stata_check_log_lines") == CUSTOM_LOG_LINES
    assert view.get_origin("stata_check_log_lines").layer == "file"
    assert session.config["plugins.stata.stata"] == "/custom/Stata"
    assert session.config["plugins.stata.stata_keep_log"] is True
    assert session.config["plugins.stata.stata_check_log_lines"] == CUSTOM_LOG_LINES


def test_legacy_flat_alias_compatibility(tmp_path, monkeypatch):
    detected = STATA_COMMANDS[0] if STATA_COMMANDS else None
    monkeypatch.setattr(
        "pytask_stata.config.shutil.which",
        lambda executable: f"/mock/{executable}",
    )

    session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.stata.stata"] == detected
    assert session.config["stata"] == detected
    assert session.config["stata_keep_log"] is False
    assert session.config["stata_check_log_lines"] == DEFAULT_LOG_LINES

    _write_pyproject(
        tmp_path,
        """
        [tool.pytask]
        stata = "/legacy/Stata"
        stata_keep_log = true
        stata_check_log_lines = 7
        """,
    )

    with pytest.warns(PytaskWarning) as records:
        session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.stata.stata"] == "/legacy/Stata"
    assert session.config["plugins.stata.stata_keep_log"] is True
    assert session.config["plugins.stata.stata_check_log_lines"] == LEGACY_LOG_LINES
    assert session.config["stata"] == "/legacy/Stata"
    assert session.config["stata_keep_log"] is True
    assert session.config["stata_check_log_lines"] == LEGACY_LOG_LINES

    messages = [str(record.message) for record in records]
    for key in (
        "plugins.stata.stata",
        "plugins.stata.stata_keep_log",
        "plugins.stata.stata_check_log_lines",
    ):
        assert any(key in message for message in messages)


def test_describe_stata_plugin_options(runner):
    result = runner.invoke(
        cli,
        ["config", "describe", "--plugin", "stata", "--format", "json"],
    )
    assert result.exit_code == ExitCode.OK, result.output
    options = {option["key"]: option for option in json.loads(result.output)["options"]}
    assert set(options) == {
        "plugins.stata.stata",
        "plugins.stata.stata_keep_log",
        "plugins.stata.stata_check_log_lines",
    }
    assert options["plugins.stata.stata"]["default"] is None
    assert options["plugins.stata.stata"]["commands"] == ["*"]
    assert options["plugins.stata.stata"]["aliases"] == ["stata"]
    assert options["plugins.stata.stata"]["plugin"] == "stata"
    assert options["plugins.stata.stata"]["cli_option"] is None

    keep_log = options["plugins.stata.stata_keep_log"]
    assert keep_log["type"] == "bool"
    assert keep_log["default"] is False
    assert keep_log["commands"] == ["build"]
    assert keep_log["cli_option"] == "stata_keep_log"
    assert keep_log["aliases"] == ["stata_keep_log"]
    assert keep_log["plugin"] == "stata"

    check_log_lines = options["plugins.stata.stata_check_log_lines"]
    assert check_log_lines["default"] == DEFAULT_LOG_LINES
    assert check_log_lines["commands"] == ["build"]
    assert check_log_lines["cli_option"] == "stata_check_log_lines"
    assert check_log_lines["aliases"] == ["stata_check_log_lines"]
    assert check_log_lines["plugin"] == "stata"


def test_cli_options_and_overrides(tmp_path, runner):
    record_path = tmp_path / "record.txt"
    hooks = tmp_path / "hooks.py"
    hooks.write_text(
        textwrap.dedent(
            """
            from pathlib import Path

            from pytask import hookimpl


            @hookimpl
            def pytask_post_parse(config):
                view = config.for_plugin("stata")
                Path(RECORD).write_text(
                    f"{view.get_value('stata_keep_log')}|"
                    f"{view.get_value('stata_check_log_lines')}"
                )
            """
        ).replace("RECORD", repr(record_path.as_posix()))
    )
    (tmp_path / "task_x.py").write_text("def task_x(): pass\n")

    result = runner.invoke(
        cli,
        [
            str(tmp_path),
            "--hook-module",
            hooks.as_posix(),
            "--stata-keep-log",
            "--stata-check-log-lines",
            "4",
            "-O",
            "plugins.stata.stata_keep_log=false",
            "-O",
            "plugins.stata.stata_check_log_lines=7",
        ],
    )
    assert result.exit_code == ExitCode.OK, result.output
    assert record_path.read_text() == "True|4"


def test_cli_invalid_stata_check_log_lines(tmp_path, runner):
    result = runner.invoke(cli, [str(tmp_path), "--stata-check-log-lines", "0"])
    assert result.exit_code != ExitCode.OK
    assert "0 is not in the range" in result.output


def test_invalid_stata_check_log_lines_in_config(tmp_path, runner):
    path = tmp_path / "pyproject.toml"
    path.write_text(
        textwrap.dedent(
            """
            [tool.pytask.plugins.stata]
            stata_check_log_lines = 0
            """
        )
    )

    result = runner.invoke(cli, ["config", "validate", "-c", str(path)])
    assert result.exit_code != ExitCode.OK
    assert "stata_check_log_lines" in result.output
    assert "range" in result.output


def test_config_migrate_moves_stata_options_into_plugin_table(tmp_path, runner):
    path = tmp_path / "pyproject.toml"
    path.write_text(
        textwrap.dedent(
            """
            [tool.pytask.ini_options]
            stata = "/legacy/Stata"
            stata_keep_log = true
            stata_check_log_lines = 5
            """
        ),
        encoding="utf-8",
    )

    result = runner.invoke(cli, ["config", "migrate", "-c", str(path)])
    assert result.exit_code == ExitCode.OK, result.output

    data = tomllib.loads(path.read_text(encoding="utf-8"))
    pytask = data["tool"]["pytask"]
    assert "ini_options" not in pytask
    assert "stata" not in pytask
    assert "stata_keep_log" not in pytask
    assert "stata_check_log_lines" not in pytask
    assert pytask["plugins"]["stata"] == {
        "stata": "/legacy/Stata",
        "stata_keep_log": True,
        "stata_check_log_lines": 5,
    }

    build_result = runner.invoke(
        cli,
        ["config", "validate", "-c", str(path)],
    )
    assert build_result.exit_code == ExitCode.OK, build_result.output

    second = runner.invoke(cli, ["config", "migrate", "-c", str(path)])
    assert second.exit_code == ExitCode.OK, second.output
    assert "Nothing to migrate." in second.output
