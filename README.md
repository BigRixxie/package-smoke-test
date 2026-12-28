# Package Smoke Test

**Install, run and uninstall your release packages before your users do.**

Unit tests check your code. They do not notice that the installer forgot a DLL, that
the `.deb` needs a library of another Ubuntu, that the program reports the previous
version, or that the uninstaller leaves half of it behind.

Package Smoke Test takes the exact files you are about to release and does with them
what a user does. It works with any programming language and any build system, as a
GitHub Action, a reusable workflow or a command line program.

*Status: 0.1.0, the first version. The configuration format can still change before 1.0.*

## Quick start

Try it first with a package that is known to work. These two files need no changes and
work in any repository. They test a published package of
[UniConvertor Next](https://github.com/BigRixxie/uniconvertor-next).

`package-smoke-test.yml`:

```yaml
version: 1
packages:
  - name: ubuntu-package
    type: deb
    image: ubuntu:24.04
    artifact:
      repo: BigRixxie/uniconvertor-next
      tag: v2.1.0a1
      asset: uniconvertor-next-2.1.0a1-ubuntu24.04-amd64.deb
    checksums: SHA256SUMS
    executable: uniconvertor
    expected_version: 2.1.0a1
    version_args: [--parts]
    tests:
      - args: [--help]
        output_contains: SVG
```

`.github/workflows/test-packages.yml`:

```yaml
name: Test packages
on:
  push:
  workflow_dispatch:
permissions:
  contents: read
jobs:
  test-packages:
    uses: BigRixxie/package-smoke-test/.github/workflows/test-packages.yml@v0.1.0
    with:
      runners: '["ubuntu-latest"]'
```

## Your own packages

Describe the files your build makes. Replace `myapp` and the arguments:

```yaml
version: 1
packages:
  - name: windows-setup
    type: nsis                        # or inno, msi, zip
    artifact: dist/myapp-*-setup.exe
    executable: myapp.exe
    expected_version: ${VERSION}

  - name: debian-package
    type: deb
    image: debian:13                  # the system it is made for
    artifact: dist/myapp_*.deb
    executable: myapp
    expected_version: ${VERSION}
    tests:
      - name: convert a file
        args: [in.svg, out.pdf]
        inputs: [tests/data/in.svg]
        creates: [out.pdf]
```

Then test them between the job which builds and the job which publishes, so a broken
package is never published. Copy
[before-release.yml](examples/workflows/before-release.yml) and replace
`./build-packages.sh` with your build. For files which are already published there is
[published-release.yml](examples/workflows/published-release.yml).

## Real output

The published Debian package of
[UniConvertor Next](https://github.com/BigRixxie/uniconvertor-next) 2.1.0a1, tested with
[this configuration](examples/uniconvertor-next.yml):

```text
debian13-deb (deb)
  PASS  artifact: uniconvertor-next-2.1.0a1-debian13-amd64.deb, SHA-256 41b40b710c38… matches
  PASS  environment: container debian:13
  PASS  install: installed uniconvertor-next 2.1.0~a1-1~debian13
  PASS  package version: 2.1.0~a1-1~debian13
  PASS  file /usr/share/man/man1/uniconvertor.1.gz: /usr/share/man/man1/uniconvertor.1.gz
  PASS  executable: /usr/bin/uniconvertor
  PASS  version: the program reports 2.1.0a1
  PASS  test --help: exit code 0
  PASS  test SVG to PDF: exit code 0, created drawing.pdf
  PASS  test missing input is an error: exit code 1
  PASS  uninstall: removed uniconvertor-next with apt-get purge
  PASS  leftover files: nothing unexpected is left

PASSED: 1 passed
```

A package with a forgotten data file, from the tests of this project:

```text
  FAIL  file usr/share/header.txt: usr/share/header.txt was not installed
  PASS  executable: /home/pst/app/package.AppImage
  PASS  version: the program reports 1.2.3
  PASS  test help: exit code 0
  FAIL  test convert: exit code is 1, expected 0
        | demo: cannot open /tmp/appimage_extracted_0ad7…/usr/share/header.txt
```

The same results go to the summary page of the job, and to `report.json`, `junit.xml`
and logs in `smoke-report`.

## What is checked

- SHA-256 of the file, if you give one or a `SHA256SUMS` file
- silent installation, within a time limit
- installed files, commands on `PATH`, shortcuts and what they point to
- version of the program and of the package
- your own commands: exit code, output, created files, or a window that stays open
- uninstallation and what it leaves, except data you want to keep

A failed required package fails the job. A check that did not run is reported as
skipped, never as passed, and a run in which nothing was tested fails.

## Supported packages

"Tested" means that CI of this project installs real packages of this type, good ones
and ones with deliberate defects. Details: [docs/validation.md](docs/validation.md).

| Type | `type` | Where it runs | Tested on |
| --- | --- | --- | --- |
| Windows Installer | `msi` | the runner itself | `windows-2025` |
| NSIS | `nsis` | the runner itself | `windows-2025` |
| Inno Setup | `inno` | the runner itself | `windows-2025` |
| Portable ZIP for Windows | `zip` | the runner itself | `windows-2025` |
| Debian package | `deb` | a new container | Debian 13, Ubuntu 24.04, Ubuntu 26.04 |
| Portable TAR.GZ for Linux | `tar.gz` | a new container | Debian 13, Ubuntu 24.04 |
| AppImage, type 2 | `appimage` | a new container | Debian 13, Ubuntu 24.04 |
| macOS disk image | `dmg` | the runner itself | `macos-latest`, sample packages only |
| macOS installer | `pkg` | the runner itself | `macos-latest` |

Not supported: RPM, MSIX, Flatpak, Snap, ZIP for Linux and macOS, upgrades from the
previous version, clicking in windows.

## Limitations

**A runner is not the computer of a user.**

- Windows runners are Windows *Server* with Visual Studio, many runtimes and
  administrator rights. A missing Visual C++ runtime or an installer that needs
  administrator rights **can pass here and fail for users**. For a pristine Windows 11
  use [sandbox-mcp](https://github.com/shanselman/sandbox-mcp).
- Runners have programs installed. If yours is one of them, for example GitHub CLI, the
  installer cannot be tested there, and the tool says so.
- Containers have no desktop, systemd or FUSE. Services are not started, and an
  AppImage unpacks itself instead of being mounted.
- Container images leave out some files on purpose, for example `ubuntu` has no manual
  pages. Do not list them in `files`.
- Signatures, SmartScreen, Gatekeeper and notarization are not checked.
- Leftovers are compared completely on Linux, and in the usual places on Windows and
  macOS. [What exactly](docs/configuration.md#uninstallation).

## Use as an action

```yaml
- uses: BigRixxie/package-smoke-test@v0.1.0
  with:
    config: package-smoke-test.yml    # default
    packages: |                       # default: every package this runner can test
      windows-setup
    vars: |
      VERSION=1.2.3
```

Packages of another system are skipped, so one configuration works in a matrix. The
runner needs Python 3.10 or newer, and Docker for Linux packages. Runners hosted by
GitHub have both; on their Windows and macOS runners Linux packages are skipped.

## Use on your computer

```sh
pip install git+https://github.com/BigRixxie/package-smoke-test@v0.1.0
package-smoke-test check
package-smoke-test run --package debian-package
```

Linux packages are tested in containers, also from Windows and macOS with Docker.
Windows and macOS packages would be installed on your computer, so the program refuses
to do that. Exit codes: 0 passed, 1 a package failed, 2 wrong configuration.

## Security

The test runs your packages. Give that job no secrets and only `contents: read`, and
publish from another job. See [SECURITY.md](SECURITY.md). There is no telemetry, no
account and no service; the only downloads are PyYAML with pinned hashes, your
container images and the release assets you name.

## More

[Configuration](docs/configuration.md) ·
[Validation results](docs/validation.md) ·
[Existing tools](docs/existing-tools.md) ·
[Contributing](CONTRIBUTING.md) ·
[Changelog](CHANGELOG.md)

MIT license. Tested programs keep their own licenses and are not a part of this project.
