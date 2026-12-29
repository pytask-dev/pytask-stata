from __future__ import annotations

import json
import sys
import textwrap
import tomllib
import warnings
from typing import cast

import pytest
from pytask import ExitCode
from pytask import LegacyConfigDict
from pytask import OptionKey
from pytask import PytaskWarning
from pytask import build
from pytask import cli

from pytask_stata.config import StataState
from pytask_stata.shared import STATA_COMMANDS

DEFAULT_LOG_LINES = 10
CUSTOM_LOG_LINES = 5
LEGACY_LOG_LINES = 7
PROGRAMMATIC_LOG_LINES = 4


def _write_pyproject(tmp_path, config: str) -> None:
    tmp_path.joinpath("pyproject.toml").write_text(textwrap.dedent(config))


def test_marker_is_configured(tmp_path):
    session = build(paths=tmp_path)

    assert "plugins.stata.executable" in session.config
    assert "stata" in session.config["markers"]


def test_default_values_and_stata_resolution(tmp_path, monkeypatch):
    detected = STATA_COMMANDS[0] if STATA_COMMANDS else None
    monkeypatch.setattr(
        "pytask_stata.config.shutil.which",
        lambda executable: f"/mock/{executable}",
    )

    session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.stata.executable"] is None
    assert session.config["stata"] is None
    assert session.config["plugins.stata.keep_log"] is False
    assert session.config["plugins.stata.check_log_lines"] == DEFAULT_LOG_LINES
    assert session.config["stata_keep_log"] is False
    assert session.config["stata_check_log_lines"] == DEFAULT_LOG_LINES

    config = cast("LegacyConfigDict", session.config)
    view = config.for_plugin("stata")
    assert view.get_value(OptionKey("executable", namespace="stata")) is None
    assert view.get_value("keep_log") is False
    assert view.get_value("check_log_lines") == DEFAULT_LOG_LINES
    assert view.get_state() == StataState(executable=detected, platform=sys.platform)
    origin = config.get_origin("plugins.stata.executable")
    assert origin is not None
    assert origin.layer == "default"
    view_origin = view.get_origin("keep_log")
    assert view_origin is not None
    assert view_origin.layer == "default"


def test_reading_values_from_canonical_config_file(tmp_path):
    _write_pyproject(
        tmp_path,
        """
        [tool.pytask.plugins.stata]
        executable = "/custom/Stata"
        keep_log = true
        check_log_lines = 5
        """,
    )

    with warnings.catch_warnings():
        warnings.simplefilter("error", PytaskWarning)
        session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    config = cast("LegacyConfigDict", session.config)
    view = config.for_plugin("stata")
    assert view.get_value("executable") == "/custom/Stata"
    assert view.get_value("keep_log") is True
    assert view.get_value("check_log_lines") == CUSTOM_LOG_LINES
    origin = view.get_origin("check_log_lines")
    assert origin is not None
    assert origin.layer == "file"
    assert view.get_state() == StataState(
        executable="/custom/Stata", platform=sys.platform
    )
    assert session.config["plugins.stata.executable"] == "/custom/Stata"
    assert session.config["plugins.stata.keep_log"] is True
    assert session.config["plugins.stata.check_log_lines"] == CUSTOM_LOG_LINES


def test_legacy_flat_alias_compatibility(tmp_path, monkeypatch):
    detected = STATA_COMMANDS[0] if STATA_COMMANDS else None
    monkeypatch.setattr(
        "pytask_stata.config.shutil.which",
        lambda executable: f"/mock/{executable}",
    )

    session = build(paths=tmp_path)

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.stata.executable"] is None
    assert session.config["stata"] is None
    assert session.config["stata_keep_log"] is False
    assert session.config["stata_check_log_lines"] == DEFAULT_LOG_LINES
    assert cast("LegacyConfigDict", session.config).for_plugin("stata").get_state() == (
        StataState(executable=detected, platform=sys.platform)
    )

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
    assert session.config["plugins.stata.executable"] == "/legacy/Stata"
    assert session.config["plugins.stata.keep_log"] is True
    assert session.config["plugins.stata.check_log_lines"] == LEGACY_LOG_LINES
    assert session.config["stata"] == "/legacy/Stata"
    assert session.config["stata_keep_log"] is True
    assert session.config["stata_check_log_lines"] == LEGACY_LOG_LINES
    assert cast("LegacyConfigDict", session.config).for_plugin("stata").get_state() == (
        StataState(executable="/legacy/Stata", platform=sys.platform)
    )

    messages = [str(record.message) for record in records]
    for key in (
        "plugins.stata.executable",
        "plugins.stata.keep_log",
        "plugins.stata.check_log_lines",
    ):
        assert any(key in message for message in messages)


def test_programmatic_canonical_and_legacy_values(tmp_path, monkeypatch):
    monkeypatch.setattr("pytask_stata.config.shutil.which", lambda _executable: None)

    with warnings.catch_warnings():
        warnings.simplefilter("error", PytaskWarning)
        session = build(
            paths=tmp_path,
            **{
                "plugins.stata.executable": "/programmatic/Stata",
                "plugins.stata.keep_log": True,
                "plugins.stata.check_log_lines": PROGRAMMATIC_LOG_LINES,
            },
        )

    assert session.exit_code == ExitCode.OK
    assert session.config["plugins.stata.executable"] == "/programmatic/Stata"
    assert session.config["plugins.stata.keep_log"] is True
    assert session.config["plugins.stata.check_log_lines"] == PROGRAMMATIC_LOG_LINES
    assert cast("LegacyConfigDict", session.config).for_plugin("stata").get_state() == (
        StataState(executable="/programmatic/Stata", platform=sys.platform)
    )

    with pytest.warns(PytaskWarning, match="plugins.stata.executable"):
        legacy_session = build(paths=tmp_path, stata="/legacy/Stata")

    assert legacy_session.exit_code == ExitCode.OK
    assert legacy_session.config["plugins.stata.executable"] == "/legacy/Stata"
    assert legacy_session.config["stata"] == "/legacy/Stata"
    assert cast("LegacyConfigDict", legacy_session.config).for_plugin(
        "stata"
    ).get_state() == StataState(executable="/legacy/Stata", platform=sys.platform)


def test_describe_stata_plugin_options(runner):
    result = runner.invoke(
        cli,
        ["config", "describe", "--plugin", "stata", "--format", "json"],
    )
    assert result.exit_code == ExitCode.OK, result.output
    options = {option["key"]: option for option in json.loads(result.output)["options"]}
    assert set(options) == {
        "plugins.stata.executable",
        "plugins.stata.keep_log",
        "plugins.stata.check_log_lines",
    }
    assert options["plugins.stata.executable"]["default"] is None
    assert options["plugins.stata.executable"]["commands"] == ["*"]
    assert options["plugins.stata.executable"]["aliases"] == ["stata"]
    assert options["plugins.stata.executable"]["plugin"] == "stata"
    assert options["plugins.stata.executable"]["cli_option"] is None

    keep_log = options["plugins.stata.keep_log"]
    assert keep_log["type"] == "bool"
    assert keep_log["default"] is False
    assert keep_log["commands"] == ["build"]
    assert keep_log["cli_option"] == "stata_keep_log"
    assert keep_log["aliases"] == ["stata_keep_log"]
    assert keep_log["plugin"] == "stata"

    check_log_lines = options["plugins.stata.check_log_lines"]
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
                    f"{view.get_value('keep_log')}|"
                    f"{view.get_value('check_log_lines')}"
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
            "plugins.stata.keep_log=false",
            "-O",
            "plugins.stata.check_log_lines=7",
        ],
    )
    assert result.exit_code == ExitCode.OK, result.output
    assert record_path.read_text() == "True|4"


def test_dedicated_cli_options_do_not_warn_deprecation(tmp_path, runner):
    (tmp_path / "task_x.py").write_text("def task_x(): pass\n")

    with warnings.catch_warnings(record=True) as records:
        warnings.simplefilter("always")
        result = runner.invoke(
            cli,
            [
                str(tmp_path),
                "--stata-keep-log",
                "--stata-check-log-lines",
                "4",
            ],
        )

    assert result.exit_code == ExitCode.OK, result.output
    deprecations = [
        str(record.message)
        for record in records
        if issubclass(record.category, PytaskWarning)
        and "deprecated" in str(record.message).lower()
    ]
    assert deprecations == []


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
            check_log_lines = 0
            """
        )
    )

    result = runner.invoke(cli, ["config", "validate", "-c", str(path)])
    assert result.exit_code != ExitCode.OK
    assert "plugins.stata.check_log_lines" in result.output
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
        "executable": "/legacy/Stata",
        "keep_log": True,
        "check_log_lines": 5,
    }

    build_result = runner.invoke(
        cli,
        ["config", "validate", "-c", str(path)],
    )
    assert build_result.exit_code == ExitCode.OK, build_result.output

    second = runner.invoke(cli, ["config", "migrate", "-c", str(path)])
    assert second.exit_code == ExitCode.OK, second.output
    assert "Nothing to migrate." in second.output
