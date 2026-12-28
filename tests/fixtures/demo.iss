[Setup]
AppId=PstDemo
AppName=PST Demo
AppVersion=1.2.3
DefaultDirName={autopf}\PST Demo
DisableProgramGroupPage=yes
OutputDir={#OutputDir}
OutputBaseFilename={#OutputName}

[Files]
Source: "{#App}\*"; DestDir: "{app}"; Flags: recursesubdirs

[Icons]
#ifdef BAD_SHORTCUT
Name: "{autoprograms}\PST Demo"; Filename: "{app}\absent.exe"
#else
Name: "{autoprograms}\PST Demo"; Filename: "{app}\demo.exe"
#endif

#ifdef LEFTOVERS
[Dirs]
Name: "{commonappdata}\PST Demo Cache"; Flags: uninsneveruninstall
#endif

[Code]
#ifdef FAILING_INSTALL
function InitializeSetup(): Boolean;
begin
  Result := False;
end;
#endif
#ifdef BROKEN_UNINSTALLER
function InitializeUninstall(): Boolean;
begin
  Result := False;
end;
#endif
