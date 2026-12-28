"""Entry point of the GitHub Action. Inputs arrive as environment variables, so no text
of a workflow is ever a part of a shell script."""

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main() -> int:
    if sys.version_info < (3, 10):  # noqa: UP036, self-hosted runners can have an older one
        print("::error::Package Smoke Test needs Python 3.10 or newer on the runner")
        return 2
    libraries = Path(os.environ["RUNNER_TEMP"]) / "package-smoke-test-libraries"
    if not (libraries / "yaml").is_dir():
        subprocess.run(
            [sys.executable, "-I", "-m", "pip", "install", "--quiet", "--no-input",
             "--disable-pip-version-check", "--require-hashes", "--only-binary", ":all:",
             "--target", str(libraries), "--requirement", str(ROOT / "action/requirements.txt")],
            check=True,
        )  # fmt: skip
    sys.path[:0] = [str(ROOT / "src"), str(libraries)]
    from package_smoke_test.cli import main as run

    def lines(name: str) -> list[str]:
        return [x.strip() for x in os.environ.get(name, "").splitlines() if x.strip()]

    args = ["run", f"--config={os.environ['PST_CONFIG']}"]
    args += [f"--report-dir={os.environ['PST_REPORT_DIR']}"]
    args += [f"--package={name}" for name in lines("PST_PACKAGES")]
    args += [f"--var={item}" for item in lines("PST_VARS")]
    if os.environ.get("PST_ALLOW_HOST_INSTALL") == "true":
        args.append("--allow-host-install")
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
