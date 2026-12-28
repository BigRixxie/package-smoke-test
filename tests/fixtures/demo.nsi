Unicode true
Name "PST Demo"
OutFile "${OUTPUT}"
InstallDir "$LOCALAPPDATA\Programs\PST Demo"
RequestExecutionLevel user
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\PstDemo"

Section
!ifdef FAILING_INSTALL
  SetErrorLevel 5
  Quit
!endif
!ifdef HANGS
  MessageBox MB_OK "This dialog is shown also in the silent mode"
!endif
  SetOutPath "$INSTDIR"
  File /r "${APP}\*.*"
  WriteUninstaller "$INSTDIR\uninstall.exe"
!ifdef BAD_SHORTCUT
  CreateShortcut "$SMPROGRAMS\PST Demo.lnk" "$INSTDIR\absent.exe"
!else
  CreateShortcut "$SMPROGRAMS\PST Demo.lnk" "$INSTDIR\demo.exe"
!endif
  WriteRegStr HKCU "${KEY}" "DisplayName" "PST Demo"
  WriteRegStr HKCU "${KEY}" "DisplayVersion" "1.2.3"
  WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\uninstall.exe"'
!ifdef LEFTOVERS
  CreateDirectory "$APPDATA\PST Demo Cache"
!endif
!ifdef NO_UNINSTALLER
  Delete "$INSTDIR\uninstall.exe"
!endif
SectionEnd

Section "Uninstall"
!ifdef BROKEN_UNINSTALLER
  Quit
!endif
  ; longer than the first process of the uninstaller lives
  Sleep 1500
  Delete "$SMPROGRAMS\PST Demo.lnk"
  RMDir /r "$INSTDIR"
  DeleteRegKey HKCU "${KEY}"
SectionEnd
