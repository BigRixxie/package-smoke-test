# Contributing

Bug reports with the report directory of a failed run are as useful as code.

## Set up

Python 3.10 or newer, and Docker for the Linux tests:

```sh
python -m venv .venv
. .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install --editable . --group dev
```

```sh
ruff check . && ruff format --check . && mypy
pytest                          # unit tests, change nothing on the computer
pytest -m linux_e2e -n 4        # real packages in containers
```

`-m windows_e2e` and `-m macos_e2e` install packages on the machine itself. They are
for runners of GitHub, and the program refuses to do it elsewhere. Do not work around
that on your own computer: open a pull request and CI runs them.

## Rules

- A check must be able to fail. For every new check, add a package with that defect
  in `tests/fixtures` and a test which expects exactly this check to fail.
- A type of package is called supported only after a package of that type was
  installed in CI. Add the evidence to [docs/validation.md](docs/validation.md).
- Everything that comes from a package is untrusted: names, metadata and output. Never
  put it into a shell command. Never delete a directory this program did not make.
- A step that did not run is `skipped`, never `passed`.
- The only dependency is PyYAML. Please ask in an issue before adding another.

## Add a type of package

1. Subclass `Target` in `src/package_smoke_test/targets`, usually `LinuxTarget`,
   `Installer` or `MacTarget`.
2. Add it to `TARGETS` in `targets/__init__.py`, to `TYPES` in `config.py` and, if the
   format has a signature, to `_MAGIC` in `artifact.py`.
3. Add sample packages and end-to-end tests, then documentation.

## Release

1. Set the version in `src/package_smoke_test/__init__.py` update `CHANGELOG.md`
   and write `docs/releases/vX.Y.Z.md`. CI of this commit must have passed.
2. Push the tag `vX.Y.Z`. A workflow builds the files and makes a **draft** release.
3. Compare the checksums with `scripts/build.sh dist` of the same commit, then publish.
