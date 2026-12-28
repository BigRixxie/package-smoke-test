"""Windows packages. They are installed on this machine, which must be disposable."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from collections.abc import Iterable
from pathlib import Path

from ..archive import extract_zip
from ..errors import CheckFailed
from ..process import Completed, run
from .base import unexpected
from .local import LocalTarget, scan

# Names of variables which Windows itself defines for every user.
_SYSTEM_VARIABLES = (
    "ALLUSERSPROFILE", "APPDATA", "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)",
    "COMMONPROGRAMW6432", "COMPUTERNAME", "COMSPEC", "HOMEDRIVE", "HOMEPATH", "LOCALAPPDATA",
    "NUMBER_OF_PROCESSORS", "OS", "PATHEXT", "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER",
    "PROCESSOR_LEVEL", "PROCESSOR_REVISION", "PROGRAMDATA", "PROGRAMFILES", "PROGRAMFILES(X86)",
    "PROGRAMW6432", "PUBLIC", "SYSTEMDRIVE", "SYSTEMROOT", "TEMP", "TMP", "USERDOMAIN",
    "USERNAME", "USERPROFILE", "WINDIR",
)  # fmt: skip
_UNINSTALL = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
_MSI_ERRORS = {
    1602: "the installation was cancelled",
    1603: "fatal error, see the log of msiexec in the report directory",
    1618: "another installation is in progress",
    1619: "the package cannot be opened",
    1620: "the package is not valid",
    1625: "forbidden by the policy of the system",
    1633: "made for another processor architecture",
    1638: "another version is already installed",
}
_REBOOT = (3010, 1641)


def _registry(path: str) -> list[tuple[str, dict[str, str]]]:
    """Subkeys of the path for the machine, 64 and 32 bit, and for the user."""
    found: list[tuple[str, dict[str, str]]] = []
    if sys.platform == "win32":
        import winreg

        for label, hive, view in (
            ("HKLM", winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
            ("HKLM32", winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
            ("HKCU", winreg.HKEY_CURRENT_USER, 0),
        ):
            try:
                parent = winreg.OpenKey(hive, path, access=winreg.KEY_READ | view)
            except FileNotFoundError:
                continue
            with parent:
                for index in range(winreg.QueryInfoKey(parent)[0]):
                    name = winreg.EnumKey(parent, index)
                    with winreg.OpenKey(parent, name) as key:
                        values = (
                            winreg.EnumValue(key, i) for i in range(winreg.QueryInfoKey(key)[1])
                        )
                        data = {v[0]: str(v[1]) for v in values}
                        found.append((rf"{label}\{path}\{name}", data))
    return found


def _path_entries() -> list[str]:
    """PATH which a new terminal would get, not PATH of this process."""
    entries: list[str] = []
    if sys.platform == "win32":
        import winreg

        machine = r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"
        for hive, path in (
            (winreg.HKEY_LOCAL_MACHINE, machine),
            (winreg.HKEY_CURRENT_USER, "Environment"),
        ):
            try:
                with winreg.OpenKey(hive, path) as key:
                    value = str(winreg.QueryValueEx(key, "Path")[0])
            except FileNotFoundError:
                continue
            entries += [os.path.expandvars(item) for item in value.split(";") if item]
    return entries


class WindowsTarget(LocalTarget):
    ignore_case = True
    # Firefox on runners of GitHub has a scheduled task, the others are of Windows itself
    noise = tuple(
        rf"%{place}%\{name}"
        for place in ("APPDATA", "LOCALAPPDATA")
        for name in ("Mozilla", "Microsoft", "Packages", "ConnectedDevicesPlatform", "D3DSCache")
    )
    before_path: list[str]

    def prepare(self) -> None:
        if sys.platform == "win32":
            version = sys.getwindowsversion()
            system = "Windows" if version.product_type == 1 else "Windows Server"
            self.environment = f"{system}, build {version.build}, this machine"
        self.before_path = _path_entries()
        self.remember_files()

    def shallow_dirs(self) -> Iterable[str]:
        names = ("PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "APPDATA", "LOCALAPPDATA",
                 "USERPROFILE")  # fmt: skip
        yield from filter(None, (os.environ.get(name) for name in names))
        yield os.path.expandvars(r"%LOCALAPPDATA%\Programs")

    def deep_dirs(self) -> list[str]:
        return super().deep_dirs() + self.shortcut_dirs()

    def shortcut_dirs(self) -> list[str]:
        menu = r"Microsoft\Windows\Start Menu\Programs"
        return [os.path.expandvars(path) for path in (
            rf"%APPDATA%\{menu}", rf"%PROGRAMDATA%\{menu}", r"%USERPROFILE%\Desktop",
            r"%PUBLIC%\Desktop",
        )]  # fmt: skip

    def app_env(self) -> dict[str, str]:
        env = {name: os.environ[name] for name in _SYSTEM_VARIABLES if name in os.environ}
        root = os.environ["SYSTEMROOT"]
        known = {entry.lower() for entry in self.before_path}
        added = [entry for entry in _path_entries() if entry.lower() not in known]
        # Tools of the CI machine are not on PATH, they could hide a missing file.
        env["PATH"] = ";".join([
            rf"{root}\System32", root, rf"{root}\System32\Wbem",
            rf"{root}\System32\WindowsPowerShell\v1.0", *added,
        ])  # fmt: skip
        return env

    def which(self, command: str) -> str | None:
        folders = self.app_env()["PATH"].split(";")
        for folder in folders:
            for extension in ("", ".com", ".exe", ".bat", ".cmd"):
                path = os.path.join(folder, command + extension)
                if os.path.splitext(path)[1] and os.path.isfile(path):
                    return path
        return None

    def check_shortcut(self, name: str) -> str:
        name = name if name.lower().endswith(".lnk") else f"{name}.lnk"
        places = [os.path.join(folder, name) for folder in self.shortcut_dirs()]
        link = next((path for path in places if os.path.isfile(path)), None)
        if link is None:
            raise CheckFailed(f"there is no shortcut {name} in the Start menu or on the desktop")
        # Without cmdlets: loading their modules can take half a minute on a new machine.
        script = (
            "$shell = [Activator]::CreateInstance([Type]::GetTypeFromProgID('WScript.Shell')); "
            "[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false); "
            "[Console]::Write($shell.CreateShortcut($env:PST_LINK).TargetPath)"
        )
        command = ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script]
        result = run(command, timeout=120, env={**self.app_env(), "PST_LINK": link})
        target = result.output.strip()
        if result.exit_code != 0 or result.timed_out:
            raise CheckFailed(f"cannot read {link}: {target or 'no answer from PowerShell'}")
        if not target or not os.path.exists(target):
            raise CheckFailed(f"{link} points to '{target}', which does not exist")
        return f"{link} points to {target}"


class Zip(WindowsTarget):
    def install(self) -> str:
        self.app_dir.mkdir()
        extract_zip(self.artifact, self.app_dir)
        return "unpacked to a temporary directory"

    def uninstall(self) -> str:
        self.remove_own_dir(self.app_dir)
        return "the program directory was removed, this package has no uninstaller"


class Installer(WindowsTarget):
    """An installer which registers itself in the list of installed programs."""

    uninstall_args: tuple[str, ...] = ()
    entries_before: set[str]
    after_install: set[str]
    registered: dict[str, str] | None = None

    def prepare(self) -> None:
        super().prepare()
        self.entries_before = {key for key, _ in _registry(_UNINSTALL)}
        directory = self.package.install_dir
        if directory and os.path.exists(self.expand(directory)):
            raise CheckFailed(f"{directory} exists before the installation, use a clean machine")

    def new_entries(self) -> dict[str, dict[str, str]]:
        return {k: v for k, v in _registry(_UNINSTALL) if k not in self.entries_before}

    def entry(self) -> dict[str, str] | None:
        """The program in the list of installed programs."""
        entries = list(self.new_entries().values())
        wanted = self.package.uninstall.entry
        if wanted:
            entries = [e for e in entries if e.get("DisplayName") == wanted]
        names = [e.get("DisplayName", "?") for e in entries]
        if len(entries) > 1:
            raise CheckFailed(
                f"the installer registered {len(entries)} programs: {', '.join(names)}. "
                "Write the name of the main one in uninstall.entry"
            )
        return entries[0] if entries else None

    def command(self) -> str:
        raise NotImplementedError

    def install(self) -> str:
        # An installer may open the program at the end. It gets a moment, then it is ended.
        result = self.execute(self.command(), settle=10)
        reboot = result.exit_code in _REBOOT
        if reboot:
            self.log(result)
        else:
            self.check(result, "the installer", self.hint(result))
        entry = self.entry()
        self.registered = entry
        self.after_install = scan(self.base_dir(), deep=True) if self.has_base_dir() else set()
        note = " The installer asks for a restart of the system." if reboot else ""
        if result.lingering:
            note += " A program which it started was still running and was ended."
        name = f"{entry.get('DisplayName')} {entry.get('DisplayVersion', '')}" if entry else ""
        return (f"installed {name}".strip() if entry else "installed, but not registered") + note

    def hint(self, result: Completed) -> str:
        return ""

    def has_base_dir(self) -> bool:
        try:
            return os.path.isdir(self.base_dir())
        except CheckFailed:
            return False

    def base_dir(self) -> str:
        if self.package.install_dir:
            return self.expand(self.package.install_dir)
        entry = self.registered or {}
        location = entry.get("InstallLocation", "").strip().strip('"')
        if location:
            return os.path.normpath(location)
        program = _program(entry.get("UninstallString", ""))
        if program and os.path.basename(program).lower() != "msiexec.exe":
            return os.path.dirname(program)
        raise CheckFailed("the installer does not say where it installed, set install_dir")

    def package_version(self) -> str | None:
        return (self.registered or {}).get("DisplayVersion")

    def uninstall_command(self) -> str:
        entry = self.registered
        if entry is None:
            raise CheckFailed(
                "the program is not in the list of installed programs, so users cannot remove "
                "it. Set uninstall.command if that is intended"
            )
        program = _program(entry.get("UninstallString", ""))
        if not program or not os.path.isfile(program):
            raise CheckFailed(
                f"the registered uninstaller does not exist: {entry.get('UninstallString')!r}"
            )
        return subprocess.list2cmdline([program, *self.uninstall_args])

    def uninstall(self) -> str:
        own = [self.expand(part) for part in self.package.uninstall.command]
        command = subprocess.list2cmdline(own) if own else self.uninstall_command()
        result = self.execute(command, settle=self.package.timeout)
        if result.exit_code in _REBOOT:
            self.log(result)
        else:
            self.check(result, "the uninstaller", self.hint(result))
        if result.lingering:
            raise CheckFailed("the uninstaller did not end, see the log")
        return "the uninstaller finished"

    def leftovers(self) -> list[str]:
        found = super().leftovers()
        found += [f"registry: {key}" for key in self.new_entries()]
        known = {entry.lower() for entry in self.before_path}
        found += [f"PATH entry: {e}" for e in _path_entries() if e.lower() not in known]
        # an install directory in an unusual place is not in the snapshot
        remaining = {path for path in self.after_install if os.path.lexists(path)}
        seen = tuple(found)
        keep = [self.expand(pattern) for pattern in self.package.uninstall.keep]
        extra = unexpected(remaining, keep, ignore_case=True)
        return found + [p for p in extra if not any(_inside(p, s) for s in seen)]


def _inside(path: str, directory: str) -> bool:
    return path.lower() == directory.lower() or path.lower().startswith(directory.lower() + "\\")


def _program(command_line: str) -> str:
    """The program in a command line from the registry, which often has no quotes."""
    match = re.match(r'\s*"([^"]+)"|\s*(.+?\.exe)(?=\s|$)', command_line, re.IGNORECASE)
    return os.path.expandvars(match[1] or match[2]) if match else ""


class Nsis(Installer):
    uninstall_args = ("/S",)

    def command(self) -> str:
        args = self.package.install_args
        # NSIS wants the directory last and without quotes, even if it has spaces
        directory = [arg for arg in args if arg.startswith("/D=")]
        others = [arg for arg in args if not arg.startswith("/D=")]
        line = subprocess.list2cmdline([str(self.artifact), "/S", *others])
        return " ".join([line, *(self.expand_arg(arg) for arg in directory[:1])])

    def expand_arg(self, arg: str) -> str:
        return "/D=" + self.expand(arg[3:])


class Inno(Installer):
    uninstall_args = ("/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART")

    def command(self) -> str:
        args = [str(self.artifact), "/SP-", *self.uninstall_args, *self.package.install_args]
        return subprocess.list2cmdline(args)


class Msi(Installer):
    def msiexec(self, action: str, extra: str = "") -> str:
        log = self.work / f"msiexec{action.replace('/', '-')}.log"
        self.msi_log = log
        program = os.path.join(os.environ["SYSTEMROOT"], "System32", "msiexec.exe")
        base = subprocess.list2cmdline([program, action, str(self.artifact), "/qn", "/norestart"])
        return f"{base} {subprocess.list2cmdline(['/l*v', str(log)])} {extra}".strip()

    def command(self) -> str:
        properties = []
        for arg in self.package.install_args:
            match = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_.]*)=(.*)", arg)
            if not match:
                raise CheckFailed(f"install_args of an MSI must be NAME=value, not {arg!r}")
            value = match[2].replace('"', '""')
            properties.append(f'{match[1]}="{value}"')
        return self.msiexec("/i", " ".join(properties))

    def uninstall_command(self) -> str:
        return self.msiexec("/x")

    def execute(self, argv: list[str] | str, settle: float = 0) -> Completed:
        result = super().execute(argv, settle)
        text = _read_msi_log(self.msi_log) if hasattr(self, "msi_log") else ""
        return Completed(result.argv, result.exit_code, result.output + text, result.seconds,
                         result.timed_out, result.lingering)  # fmt: skip

    def hint(self, result: Completed) -> str:
        reason = _MSI_ERRORS.get(result.exit_code)
        # msiexec writes the reason as "Product: NAME -- text"
        texts = re.findall(r"^.*Product: .+? -- (.+)$", result.output, re.MULTILINE)
        return "".join(f": {part.strip()}" for part in (reason, *texts[:1]) if part)


def _read_msi_log(path: Path) -> str:
    try:
        data = path.read_bytes()
    except OSError:
        return ""
    encoding = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8"
    return data.decode(encoding, errors="replace").replace("\r\n", "\n")
