# Existing tools

Reviewed in December 2026, from their documentation and source code. They were not
installed or measured. Corrections are welcome.

| Tool | What it does well | Why it does not cover this |
| --- | --- | --- |
| [sandbox-mcp](https://github.com/shanselman/sandbox-mcp) (MIT) | A pristine Windows 11 in Windows Sandbox. `sbx install-test` compares files, registry, services and tasks around an installation. Drives graphical programs. | Windows only. Windows Sandbox needs a Pro or Enterprise edition on a real machine. |
| [installer-ci](https://github.com/scottconverse/installer-ci) (MIT) | A reusable workflow for 13 kinds of project, with upgrade tests and guards against false passes. | Builds the project itself from a detected type, so it does not test the exact files of a release. Does not name MSI or Inno Setup as types. |
| [rust-build-package-release-action](https://github.com/michaelklishin/rust-build-package-release-action) (Apache-2.0) | Builds Rust releases. `test-deb`, `test-rpm` and `test-windows` install, compare the version and uninstall, with checksums. | Conventions of Rust projects. No other smoke tests and no list of leftover files in its documentation. |
| [test-packages-action](https://github.com/paologallinaharbur/test-packages-action) (Apache-2.0) | DEB, RPM and MSI installation and upgrades. | Made for New Relic integrations. Last change in 2022. |
| [ComfyUI Desktop](https://github.com/Comfy-Org/desktop) (GPL-3.0, archived) | `verifyBuild.js` checks required files of a build; Playwright drives the application in CI. | Specific to one Electron application, and tests the build output rather than an installed package. |
| [piuparts](https://manpages.debian.org/testing/piuparts/piuparts.1.en.html) | The reference for DEB: installation, upgrade and removal in a chroot with a complete comparison. | DEB only, and does not run the program. |

## The gap

None of them takes **finished files of any project** and gives one configuration, one
report and one GitHub Action for Windows and Linux packages, on ordinary runners.
That is what this project does. No code was copied from these tools.

## When to use something else

- A Windows desktop as a user has it, or tests that click: sandbox-mcp.
- Policy checks for a package in the Debian archive: piuparts, lintian, autopkgtest.
- Upgrades from the previous release: installer-ci. This project has none yet.
