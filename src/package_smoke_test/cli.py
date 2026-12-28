from __future__ import annotations

import argparse
import io
import os
import re
import sys
from pathlib import Path

from . import __version__, report, runner
from .config import Package, load
from .errors import ConfigError

DEFAULT_CONFIG = "package-smoke-test.yml"


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="package-smoke-test",
        description="Installs, runs and uninstalls release packages in disposable environments.",
        epilog="Exit codes: 0 all required packages passed, 1 a package failed or none was "
        "tested, 2 wrong configuration.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    commands = parser.add_subparsers(dest="action", required=True)
    for name, text in (("run", "test the packages"), ("check", "only validate the configuration")):
        command = commands.add_parser(name, help=text, description=text)
        command.add_argument("-c", "--config", type=Path, default=Path(DEFAULT_CONFIG))
        command.add_argument(
            "--var", action="append", default=[], metavar="NAME=VALUE",
            help="value of ${NAME} in the configuration, can be repeated",
        )  # fmt: skip
        if name == "run":
            command.add_argument(
                "-p", "--package", action="append", default=[], metavar="NAME",
                help="test only this package, can be repeated",
            )  # fmt: skip
            command.add_argument("--report-dir", type=Path, default=Path("smoke-report"))
            command.add_argument(
                "--allow-host-install", action="store_true",
                help="install Windows and macOS packages on this machine. Only for a machine "
                "that is thrown away afterwards. Not needed on runners hosted by GitHub",
            )  # fmt: skip
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8", errors="replace", line_buffering=True)
    args = _parser().parse_args(argv)
    try:
        packages = load(args.config, _variables(args.var))
        if args.action == "check":
            print(f"{args.config} is valid: {', '.join(p.name for p in packages)}")
            return 0
        return _run(args, packages)
    except ConfigError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2


def _variables(items: list[str]) -> dict[str, str]:
    result = {}
    for item in items:
        name, separator, value = item.partition("=")
        if not separator or not re.fullmatch(r"\w+", name):
            raise ConfigError(f"--var must be NAME=VALUE, not '{item}'")
        result[name] = value
    return result


def _host_is_disposable() -> bool:
    return (
        os.environ.get("GITHUB_ACTIONS") == "true"
        and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    )


def _run(args: argparse.Namespace, packages: list[Package]) -> int:
    chosen = set(args.package)
    if unknown := chosen - {p.name for p in packages}:
        raise ConfigError(f"--package: there is no package {', '.join(sorted(unknown))}")
    selected = [p for p in packages if not chosen or p.name in chosen]
    here = runner.current_system()
    if chosen and (wrong := [p for p in selected if not runner.runs_here(p)]):
        raise ConfigError(f"--package: {wrong[0].name} needs {wrong[0].system}, this is {here}")
    on_host = [p.name for p in selected if p.system != "Linux" and runner.runs_here(p)]
    if on_host and not (args.allow_host_install or _host_is_disposable()):
        raise ConfigError(
            f"{', '.join(on_host)} would be installed on this machine, not in a container. "
            "Run this on a runner hosted by GitHub, or pass --allow-host-install if this "
            "machine is thrown away afterwards. To test only other packages use --package"
        )

    results = []
    for package in selected:
        print(f"\n{package.name} ({package.type})")
        if runner.runs_here(package):
            logs = args.report_dir / "logs"
            result = runner.test_package(package, logs, lambda c: print(report.console(c)))
        else:
            result = runner.skip(package, f"needs {package.system}, this is {here}")
            print(report.console(result.checks[0]))
        results.append(result)

    summary = report.write_all(results, args.report_dir)
    if summary_file := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary_file, "a", encoding="utf-8") as file:
            file.write(summary)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        for result in results:
            for check in result.checks:
                if check.status == runner.FAILED:
                    print(report.annotation(result, check))
    print(f"\n{report.verdict(results)}\nReports: {args.report_dir}")
    return 0 if report.is_ok(results) else 1
