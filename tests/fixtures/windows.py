"""Builds sample Windows packages, good ones and ones with a deliberate defect.

Needs NSIS, Inno Setup 6 and WiX Toolset 3. The C# compiler is a part of Windows.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import zipfile
from pathlib import Path

HERE = Path(__file__).parent


def _tool(name: str, *places: str) -> str:
    for place in places:
        path = os.path.join(os.path.expandvars(place), name)
        if os.path.isfile(path):
            return path
    found = shutil.which(name)
    assert found, f"{name} is not installed"
    return found


def _run(*command: str) -> None:
    done = subprocess.run(command, capture_output=True, text=True, errors="replace")
    assert done.returncode == 0, done.stdout + done.stderr


def _define(defect: str) -> str:
    return defect.upper().replace("-", "_")


def app(directory: Path, defect: str) -> Path:
    result = directory / "app"
    (result / "data").mkdir(parents=True)
    compiler = _tool("csc.exe", r"%SYSTEMROOT%\Microsoft.NET\Framework64\v4.0.30319")
    program = result / "demo.exe"
    _run(
        compiler, "/nologo", f"/define:{_define(defect)}", f"/out:{program}", str(HERE / "demo.cs")
    )
    (result / "data" / "header.txt").write_text("header\n")
    if defect == "missing-file":
        shutil.rmtree(result / "data")
    if defect == "missing-program":
        program.unlink()
        (result / "readme.txt").write_text("the program is missing\n")
    return result


def portable(target: Path, defect: str) -> None:
    root = app(target.parent, defect)
    with zipfile.ZipFile(target, "w") as archive:
        for path in sorted(root.rglob("*")):
            archive.write(path, Path("demo-1.2.3") / path.relative_to(root))


def nsis(target: Path, defect: str) -> None:
    compiler = _tool("makensis.exe", r"%ProgramFiles(x86)%\NSIS", r"%ProgramFiles%\NSIS")
    source = app(target.parent, defect)
    _run(compiler, "/V2", f"/DOUTPUT={target}", f"/DAPP={source}", f"/D{_define(defect)}",
         str(HERE / "demo.nsi"))  # fmt: skip


def inno(target: Path, defect: str) -> None:
    compiler = _tool("ISCC.exe", r"%ProgramFiles(x86)%\Inno Setup 6")
    source = app(target.parent, defect)
    _run(compiler, "/Q", f"/DOutputDir={target.parent}", f"/DOutputName={target.stem}",
         f"/DApp={source}", f"/D{_define(defect)}", str(HERE / "demo.iss"))  # fmt: skip


def msi(target: Path, defect: str) -> None:
    places = (r"%WIX%\bin", r"%ProgramFiles(x86)%\WiX Toolset v3.14\bin")
    source = app(target.parent, defect)
    compiled = target.with_suffix(".wixobj")
    _run(_tool("candle.exe", *places), "-nologo", "-arch", "x64", f"-dApp={source}",
         f"-d{_define(defect)}=1", "-out", str(compiled), str(HERE / "demo.wxs"))  # fmt: skip
    _run(
        _tool("light.exe", *places), "-nologo", "-sval", "-spdb", "-out", str(target), str(compiled)
    )


def clean() -> None:
    """Removes what the sample packages with defects leave. Only for disposable machines."""
    assert os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
    # the sample whose uninstaller fails has to be removed without its custom action
    script = r"""
    $menu = 'Microsoft\Windows\Start Menu\Programs\PST Demo.lnk'
    $uninstall = 'Software\Microsoft\Windows\CurrentVersion\Uninstall'
    Get-ChildItem "HKLM:\$uninstall" | Where-Object {
        $_.GetValue('DisplayName') -eq 'PST Demo' -and $_.PSChildName -like '{*'
    } | ForEach-Object {
        $code = $_.PSChildName
        $installer = New-Object -ComObject WindowsInstaller.Installer
        $cache = $installer.ProductInfo($code, 'LocalPackage')
        $db = $installer.OpenDatabase($cache, 1)
        $view = $db.OpenView("DELETE FROM InstallExecuteSequence WHERE Action = 'Fail'")
        $view.Execute(); $view.Close(); $db.Commit()
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($view)
        [void][Runtime.InteropServices.Marshal]::ReleaseComObject($db)
        Start-Process msiexec.exe "/x $code /qn /norestart" -Wait
    }
    Remove-Item -Recurse -Force -ErrorAction SilentlyContinue -LiteralPath @(
        "$env:LOCALAPPDATA\Programs\PST Demo", "$env:ProgramFiles\PST Demo",
        "${env:ProgramFiles(x86)}\PST Demo", "$env:APPDATA\PST Demo Cache",
        "$env:ProgramData\PST Demo Cache", "$env:APPDATA\PstDemo",
        "$env:APPDATA\$menu", "$env:ProgramData\$menu",
        "HKCU:\$uninstall\PstDemo", "HKLM:\$uninstall\PstDemo_is1",
        "HKCU:\$uninstall\PstDemo_is1",
        "HKLM:\SOFTWARE\WOW6432Node\$($uninstall.Substring(9))\PstDemo_is1"
    )
    exit 0
    """
    _run("powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script)
