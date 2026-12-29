# pytask-stata

[![PyPI](https://img.shields.io/pypi/v/pytask-stata?color=blue)](https://pypi.org/project/pytask-stata)
[![PyPI - Python Version](https://img.shields.io/pypi/pyversions/pytask-stata)](https://pypi.org/project/pytask-stata)
[![image](https://img.shields.io/conda/vn/conda-forge/pytask-stata.svg)](https://anaconda.org/conda-forge/pytask-stata)
[![image](https://img.shields.io/conda/pn/conda-forge/pytask-stata.svg)](https://anaconda.org/conda-forge/pytask-stata)
[![PyPI - License](https://img.shields.io/pypi/l/pytask-stata)](https://pypi.org/project/pytask-stata)
[![image](https://img.shields.io/github/actions/workflow/status/pytask-dev/pytask-stata/main.yml?branch=main)](https://github.com/pytask-dev/pytask-stata/actions?query=branch%3Amain)
[![image](https://codecov.io/gh/pytask-dev/pytask-stata/branch/main/graph/badge.svg)](https://codecov.io/gh/pytask-dev/pytask-stata)
[![pre-commit.ci status](https://results.pre-commit.ci/badge/github/pytask-dev/pytask-stata/main.svg)](https://results.pre-commit.ci/latest/github/pytask-dev/pytask-stata/main)
[![Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json)](https://github.com/astral-sh/ruff)

______________________________________________________________________

Run Stata's do-files with pytask.

## Table of Contents

- [Installation](#installation)
- [Usage](#usage)
  - [Dependencies and Products](#dependencies-and-products)
  - [Accessing dependencies and products in the script](#accessing-dependencies-and-products-in-the-script)
    - [YAML Configuration Files](#yaml-configuration-files)
    - [Command Line Arguments](#command-line-arguments)
  - [Repeating tasks with different scripts or inputs](#repeating-tasks-with-different-scripts-or-inputs)
- [Configuration](#configuration)
- [Changes](#changes)

## Installation

pytask-stata is available on [PyPI](https://pypi.org/project/pytask-stata) and
[Anaconda.org](https://anaconda.org/conda-forge/pytask-stata). Install it with

```console
$ uv add pytask-stata

# or

$ pixi add pytask-stata
```

You also need to have Stata installed on your system and have the executable on your
system's PATH. If you do not know how to do it, [here](https://superuser.com/a/284351)
is an explanation.

## Usage

Similarly to normal task functions which execute Python code, you define tasks to
execute scripts written in Stata with Python functions. The difference is that the
function body does not contain any logic, but the decorator tells pytask how to handle
the task.

Here is an example where you want to run `script.do`.

```python
from pathlib import Path

from pytask import mark


@mark.stata(script=Path("script.do"))
def task_run_do_file(produces: Path = Path("auto.dta")):
    pass
```

When executing a do-file, the current working directory changes to the directory where
the task module is located. This allows you, for example, to reference data sets with a
relative path from the task module.

### Dependencies and Products

Dependencies and products can be added as with a normal pytask task using the task
function signature as explained in this
[tutorial](https://pytask-dev.readthedocs.io/en/stable/tutorials/defining_dependencies_products.html).

Here is a task with one dependency and one product.

```python
from pathlib import Path

from pytask import mark


@mark.stata(script=Path("script.do"))
def task_run_do_file(
    depends_on: Path = Path("input.dta"),
    produces: Path = Path("auto.dta"),
):
    pass
```

pytask uses `input.dta` and `auto.dta` to decide whether the task needs to run. If
`input.dta` changes or `auto.dta` is missing, the Stata task is executed again.

You can also use `@task(kwargs=...)` to define dependencies which are not part of the
function signature.

```python
from pathlib import Path

from pytask import mark
from pytask import task


@task(kwargs={"depends_on": Path("input.dta")})
@mark.stata(script=Path("script.do"))
def task_run_do_file(produces: Path = Path("auto.dta")):
    pass
```

### Accessing dependencies and products in the script

Dependencies and products registered in the task function signature are used by pytask
to order tasks and track whether they are up-to-date. pytask-stata offers two modes to
pass these paths and other task data to the Stata script.

1. Use the default YAML configuration file. This is the recommended mode if your Stata
   installation can use the user-written [`yaml`](https://github.com/jpazvd/yaml)
   package, which is compatible with Stata 14+.
1. Use the `options` argument of the decorator to pass command line arguments. This is
   the compatibility mode for Stata installations where `yaml.ado` is not available or
   not supported.

Do not combine both interfaces. If `options` is supplied, pytask-stata assumes the
do-file receives all required values through command line arguments and does not create
a YAML configuration file. Pass `options=None` to select this mode without passing any
command line arguments.

#### YAML Configuration Files

By default, pytask-stata serializes all task keyword arguments and passes the path to
the generated YAML file as the first argument to the do-file. To read the file inside
Stata, install the user-written [`yaml`](https://github.com/jpazvd/yaml) package, which
is compatible with Stata 14+.

See [YAML Data Passed to Stata](docs/yaml.md) for the supported data types and how they
are represented in Stata.

```stata
ssc install yaml
```

Then read the configuration file in the Stata task.

```python
from pathlib import Path

from pytask import mark


@mark.stata(script=Path("script.do"))
def task_run_do_file(
    depends_on: Path = Path("input.dta"),
    produces: Path = Path("auto.dta"),
):
    pass
```

```do
args config
yaml read using "`config'", locals replace
local depends_on = r(yaml_depends_on)
local produces = r(yaml_produces)

use "`depends_on'", clear
save "`produces'"
```

#### Command Line Arguments

Use the `options` argument of the decorator to pass paths or other values as command
line arguments to your Stata executable. This mode does not require the `yaml` package.

For example, pass paths for the dependency and product with

```python
from pathlib import Path

from pytask import mark


@mark.stata(script=Path("script.do"), options=[Path("input.dta"), Path("auto.dta")])
def task_run_do_file(
    depends_on: Path = Path("input.dta"),
    produces: Path = Path("auto.dta"),
):
    pass
```

And in your `script.do`, you can intercept the values with

```do
* Intercept command line arguments and save them to macros.
args depends_on produces

use "`depends_on'", clear
save "`produces'"
```

The relative path inside the do-file works only because pytask-stata switches the
current working directory to the directory of the task module before the task is
executed.

To make the task independent from the current working directory, pass the full path as a
command line argument. Here is an example.

```python
# Absolute path to the build directory.
from pathlib import Path

from pytask import mark

from src.config import BLD


@mark.stata(script=Path("script.do"), options=BLD / "auto.dta")
def task_run_do_file(produces: Path = BLD / "auto.dta"):
    pass
```

### Repeating tasks with different scripts or inputs

You can also parametrize the execution of scripts, meaning executing multiple do-files
as well as passing different inputs or task data to the same do-file.

The following task executes two do-files which produce different outputs.

```python
from pathlib import Path

from pytask import mark
from pytask import task

for i in range(2):

    @task
    @mark.stata(script=Path(f"script_{i}.do"), options=f"{i}.dta")
    def task_execute_do_file(produces: Path = Path(f"{i}.dta")):
        pass
```

## Configuration

pytask-stata can be configured with the following options in the
`[tool.pytask.plugins.stata]` table.

*`executable`*

Use this option to set the path or name of the Stata executable. If the option is unset,
pytask-stata searches for an installed Stata executable on your `PATH`. The configured
value is kept separate from the effective executable resolved at runtime.

```toml
[tool.pytask.plugins.stata]
executable = "/path/to/Stata"
```

*`keep_log`*

Use this option to keep the `.log` files which are produced for every task. This option
is useful to debug Stata tasks. Set the option via the configuration file with

```toml
[tool.pytask.plugins.stata]
keep_log = true
```

The option is also available in the command line interface via the `--stata-keep-log`
flag.

*`check_log_lines`*

Use this option to vary the number of lines in the log file which are checked for error
codes. It also controls the number of lines displayed on errors. Use any integer greater
than zero. Here is the entry in the configuration file

```toml
[tool.pytask.plugins.stata]
check_log_lines = 10
```

and here via the command line interface

```console
$ pytask build --stata-check-log-lines 10
```

The legacy flat `stata`, `stata_keep_log`, and `stata_check_log_lines` options in
`[tool.pytask.ini_options]` or `[tool.pytask]` still work in pytask 0.8, but emit a
deprecation warning and will be removed in pytask 0.9. Run `pytask config migrate` to
move them into `[tool.pytask.plugins.stata]` as `executable`, `keep_log`, and
`check_log_lines`; the migration command remains available in pytask 0.9 and is planned
to be removed in pytask 0.10 unless still needed.

## Changes

Consult the [release notes](CHANGELOG.md) to find out about what is new.
