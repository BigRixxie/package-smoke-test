"""One class per package type. To add a type, subclass Target and list it here and in config."""

from __future__ import annotations

from .base import Target
from .linux import AppImage, Deb, TarGz
from .macos import Dmg, Pkg
from .windows import Inno, Msi, Nsis, Zip

TARGETS: dict[str, type[Target]] = {
    "msi": Msi,
    "nsis": Nsis,
    "inno": Inno,
    "zip": Zip,
    "deb": Deb,
    "tar.gz": TarGz,
    "appimage": AppImage,
    "dmg": Dmg,
    "pkg": Pkg,
}
