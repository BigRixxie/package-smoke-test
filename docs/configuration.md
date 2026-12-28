# Configuration

One YAML file, by default `package-smoke-test.yml` in the root of the repository.
Unknown keys are errors, so a misspelled check can never be ignored silently.
`package-smoke-test check` validates the file without testing anything.

```yaml
version: 1              # version of this format, always 1
packages:
  - name: windows-setup
    type: nsis
    artifact: dist/app-*-setup.exe
    executable: app.exe
```

Paths of artifacts, checksums and inputs are relative to the configuration file.

## Package

| Key | Meaning |
| --- | --- |
| `name` | **Required.** Used in reports and by `--package`. |
| `type` | **Required.** `msi`, `nsis`, `inno`, `zip`, `deb`, `tar.gz`, `appimage`, `dmg` or `pkg`. |
| `artifact` | **Required.** A local file, `*` is allowed but must match exactly one file. Or a published release asset: `{repo: OWNER/NAME, tag: v1.2.3, asset: FILE}`. |
| `executable` | **Required**, except for `appimage`. See [Paths](#paths). |
| `image` | **Required for Linux.** Container image of the system the package is made for, for example `debian:13`. |
| `sha256` | Expected SHA-256 of the artifact. |
| `checksums` | A `SHA256SUMS` file which must have the right checksum of the artifact. With a release asset it is the name of another asset of the same release. |
| `expected_version` | The program must print this version. `1.2.0` does not match `11.2.0`, `1.2.0.1` or `1.2.0-beta`. |
| `version_args` | Arguments which print the version. Default: `[--version]`. |
| `package_version` | Version known to the system: `Version` of a DEB, *Installed apps* on Windows, `Info.plist` of a DMG, receipt of a PKG. |
| `files` | Files or directories which must be installed. |
| `on_path` | Commands which must work in a new terminal. |
| `shortcuts` | Windows: names in the Start menu or on the desktop; the target must exist. Linux: `.desktop` files; the program in `Exec` must exist. |
| `tests` | See [Smoke tests](#smoke-tests). |
| `uninstall` | See [Uninstallation](#uninstallation). |
| `install_dir` | Windows installers and DMG: where the package installs. Needed only if the installer does not register it, which is common for MSI. |
| `install_args` | More arguments for the installer. For MSI: `NAME=value` properties. |
| `watch` | Windows and macOS: more directories to compare completely before and after. |
| `timeout` | Seconds for each of installation and uninstallation. Default: 300. |
| `required` | `false`: a failure is reported but does not fail the job. Default: `true`. |

## Paths

| Type | `executable` and `files` are relative to |
| --- | --- |
| `msi`, `nsis`, `inno` | The install directory. `%ProgramFiles%` and other variables work. |
| `zip`, `tar.gz` | The unpacked archive. `*` is useful for a top directory with a version: `app-*/bin/app`. |
| `appimage` | The content of the image. |
| `deb` | The root of the file system. An `executable` without `/` is looked up on `PATH`. |
| `dmg` | `install_dir`, by default `/Applications`: `App.app/Contents/MacOS/app`. |
| `pkg` | The root of the file system. |

`*` stays inside one directory and must match exactly one file.

## Smoke tests

```yaml
tests:
  - name: convert a file          # default: the arguments
    args: [in.svg, out.pdf]
    inputs: [tests/data/in.svg]   # copied into the directory of the test
    creates: [out.pdf]            # must exist afterwards and not be empty
    exit_code: 0                  # default
    output_contains: [done]       # all texts, in stdout and stderr together
    output_matches: 'took \d+ ms' # regular expression
    env: {LANGUAGE: en}
    timeout: 60                   # default
    executable: other-tool        # default: executable of the package

  - name: window opens
    stays_running: 10             # must still run after 10 seconds, then it is ended
```

Arguments are always a list and never pass through a shell. Each test starts in a
new empty directory. Programs which a test leaves running are ended.

Tests get a clean environment. Variables of the CI job, such as tokens, are not in
it. On Windows `PATH` has only the directories of Windows and those which the
installer added, so a DLL from a build tool cannot hide a missing file.

## Uninstallation

```yaml
uninstall:
  keep:                       # data which stays on purpose
    - '%APPDATA%\App\**'
  command: [...]              # instead of the registered uninstaller
  entry: App                  # name in Installed apps, if there are several new ones
```

`uninstall: false` turns it off, and the report shows it as skipped.

`*` in `keep` stays inside one directory, `**` does not. A pattern covers
everything below the path it matches.

What is compared before and after:

| Type | Uninstalled with | Compared |
| --- | --- | --- |
| `deb` | `apt-get purge` | The whole file system, except home directories and caches of APT and dpkg. Dependencies are installed first, so their files do not count. |
| `tar.gz`, `appimage` | Removal of the directory | The whole file system: anything the program wrote elsewhere. |
| `msi` | `msiexec /x` | See below. |
| `nsis`, `inno` | The registered uninstaller, silently | See below. |
| `zip` | Removal of the directory | See below. |
| `dmg` | Removal of the application | See below. |
| `pkg` | `uninstall.command`; skipped without it, macOS cannot uninstall a PKG | See below, and every file in the receipt. |

A complete comparison of a Windows or macOS system disk is slow and full of
changes made by the system. So these are compared: the install directory, the Start
menu and the desktop completely; *Installed apps* and `PATH`; and new entries
directly in `Program Files`, `ProgramData`, `AppData`, the user profile or their
macOS equivalents. **Not noticed:** other registry keys, services, scheduled tasks,
and files put inside a directory that existed before. Add such directories to `watch`.

On Windows new directories `Mozilla`, `Microsoft`, `Packages`,
`ConnectedDevicesPlatform` and `D3DSCache` in `AppData` are ignored, because programs
of the runner create them at any time.

## Variables

`${NAME}` is replaced with `--var NAME=VALUE`, or `vars` of the action:

```yaml
artifact: dist/app-${VERSION}.deb
expected_version: ${VERSION}
```

Values are put in after the YAML is read, so they cannot change its structure. Write
versions in quotes: YAML reads `1.10` as the number 1.1.
