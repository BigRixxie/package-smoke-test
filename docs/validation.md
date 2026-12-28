# Validation

Results of version 0.1.0. Everything here ran in CI of this repository, workflow
[ci.yml](../.github/workflows/ci.yml), on 28 December 2026. To repeat it, run the
workflow: the packages are built from source in `tests/fixtures` or downloaded from
the named release.

Windows was Windows Server 2025, build 26100. macOS was macOS 26 on ARM64. Both are
runners hosted by GitHub, **not** consumer systems. Linux was tested in containers of the
named images on `ubuntu-latest`, x86-64. No other architecture was tested.

## Deliberate defects

Original sample packages, each with one defect. A test passes only if exactly the
expected checks fail, so a false alarm is found as well.

| Defect | deb | tar.gz | appimage | msi | nsis | inno | zip | dmg | pkg |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| none, everything must pass | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| data file is missing | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| program is missing | ✓ | ✓ | | ✓ | ✓ | ✓ | ✓ | | |
| wrong exit code | ✓ | ✓ | | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| wrong version | ✓ | ✓ | | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ |
| shortcut to nothing | ✓ | – | – | ✓ | ✓ | ✓ | – | – | – |
| installation fails | ✓ | | | ✓ | ✓ | ✓ | | | |
| dependency does not exist | ✓ | – | – | – | – | – | – | – | – |
| installer waits for a dialog | | – | – | | ✓ | | – | – | |
| uninstaller is broken | ✓ | – | – | ✓ | ✓ | ✓ | – | – | ✓ |
| uninstaller leaves files | ✓ | | | ✓ | ✓ | ✓ | | – | |

✓ detected, – does not apply, empty: not tested.

Also tested: a program which hangs, one which leaves a background process, output with
commands for GitHub Actions, tokens of the job which must not reach the program, user
data in `keep`, an image which does not exist, and archives with unsafe paths and links.

## UniConvertor Next 2.1.0a1

[Published release](https://github.com/BigRixxie/uniconvertor-next/releases/tag/v2.1.0a1),
[configuration](../examples/uniconvertor-next.yml). The files were compared with
`SHA256SUMS` of the release. The other repository was not changed.

| File | System | Result |
| --- | --- | --- |
| `…-debian13-amd64.deb` | Debian 13 | **passed**, 12 checks |
| `…-ubuntu24.04-amd64.deb` | Ubuntu 24.04 | **passed**, 10 checks |
| `…-ubuntu26.04-amd64.deb` | Ubuntu 26.04 | **passed**, 10 checks |
| `…-debian13-amd64.deb` | Ubuntu 24.04 | **failed**, as its release notes say: needs Python 3.13 and ImageMagick 7 |
| `…-windows-x64-setup.exe` (NSIS) | Windows Server 2025 | **passed**, 16 checks |
| `…-windows-x64-portable.zip` | Windows Server 2025 | **passed**, 10 checks |

Worth knowing: on Windows the program keeps its settings in `%USERPROFILE%\.config\uc2`,
and they stay after uninstallation. The configuration allows that with `keep`.

## Independent projects

| Package | System | Result |
| --- | --- | --- |
| [GitHub CLI](https://github.com/cli/cli) 2.108.0, `.deb` and `.tar.gz` | Debian 13 | **passed** |
| GitHub CLI 2.108.0, `.zip` | Windows Server 2025 | **passed** |
| GitHub CLI 2.108.0, `.pkg` | macOS 26 | **passed**, uninstallation **skipped**: a PKG has none |
| GitHub CLI 2.108.0, `.msi` | Windows Server 2025 | **cannot be tested**: the runner already has the program, and the tool refused |
| [Neovim](https://github.com/neovim/neovim) 0.13.0, `.msi` | Windows Server 2025 | **passed** |
| Neovim 0.13.0, AppImage | Ubuntu 24.04 | **passed**; it leaves `/tmp/nvim.USER`, allowed with `keep` |

## Called from another repository

A separate private repository called the reusable workflow and the action, both at commit
`9f80483`. There was no release or tag at that time, so nothing depends on release files.
Private repositories need the *Access* setting of Actions for this; a public one does not.

| Caller | Expected | Result |
| --- | --- | --- |
| The two files of the quick start in the README | passes | **passed**, 8 checks |
| Ubuntu 24.04 DEB of UniConvertor Next, SVG to FIG, content of the FIG file | passes | **passed**, 11 checks |
| The same with `expected_version: 9.9.9` | fails only in `version` | **failed**, *the program does not report version 9.9.9*; the 10 other checks passed |
| [before-release.yml](../examples/workflows/before-release.yml), right version, Ubuntu and Windows | publishes | **published** the files with their original checksums |
| before-release.yml, tag of a wrong version | does not publish | **failed** on both systems, `publish` was skipped |
| [published-release.yml](../examples/workflows/published-release.yml), Ubuntu and Windows | passes | **passed** |

`report.json` and `junit.xml` of the first three were compared: same checks, same result,
right numbers of failures, and every log exists.

## Not tested

- Inno Setup and DMG packages of other projects, only samples made here.
- Windows 10 and 11, Windows on ARM, Linux on ARM, macOS on Intel.
- Images other than Debian 13, Ubuntu 24.04 and Ubuntu 26.04. DEB needs an APT with
  `apt-get satisfy`.
- `stays_running` with a real graphical program, only with a console program.
- Self-hosted runners and GitHub Enterprise Server. The reusable workflow cannot work on
  Enterprise Server, because it needs `uses: $/`.
