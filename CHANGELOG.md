# Changelog

Versions follow [Semantic Versioning](https://semver.org). Before 1.0 a minor version
can change the configuration format; the change is then described here.

## 0.1.0, release candidate

First version.

- Command line program, GitHub Action and reusable workflow.
- Windows: MSI, NSIS, Inno Setup, portable ZIP. Linux: DEB, TAR.GZ, AppImage.
  macOS: DMG, PKG.
- Checks of checksum, installation, files, commands, shortcuts, version, smoke tests,
  uninstallation and leftover files.
- Reports: GitHub summary, JSON, JUnit and logs.
