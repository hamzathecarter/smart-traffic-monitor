; Smart Traffic Monitor - Windows installer
Unicode true
!define APP      "Smart Traffic Monitor"
!define VERSION  "0.3.0"
!define PUBLISHER "Muhammad Hamza (hamzathecarter)"
!define URL      "https://github.com/hamzathecarter/smart-traffic-monitor"
!define EXE      "SmartTrafficMonitor.exe"
!define UNINST   "Software\Microsoft\Windows\CurrentVersion\Uninstall\SmartTrafficMonitor"

Name "${APP}"
Caption "${APP} ${VERSION} (beta) Setup"
OutFile "SmartTrafficMonitor-Setup-v${VERSION}-beta.exe"
InstallDir "$PROGRAMFILES64\${APP}"
InstallDirRegKey HKLM "Software\SmartTrafficMonitor" "InstallDir"
RequestExecutionLevel admin
ManifestDPIAware true
SetCompressor /SOLID lzma
SetCompressorDictSize 64
BrandingText "(c) 2026 Muhammad Hamza  |  hamzathecarter"
ShowInstDetails nevershow
ShowUninstDetails nevershow

VIProductVersion "${VERSION}.0"
VIAddVersionKey "ProductName" "${APP} Setup"
VIAddVersionKey "CompanyName" "${PUBLISHER}"
VIAddVersionKey "LegalCopyright" "Copyright (c) 2026 Muhammad Hamza. All rights reserved."
VIAddVersionKey "FileDescription" "${APP} Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION} beta"

!include "MUI2.nsh"
!include "x64.nsh"
!include "FileFunc.nsh"

; ---- look ----
!define MUI_ICON "icon.ico"
!define MUI_UNICON "icon.ico"
!define MUI_WELCOMEFINISHPAGE_BITMAP "welcome.bmp"
!define MUI_UNWELCOMEFINISHPAGE_BITMAP "welcome.bmp"
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_RIGHT
!define MUI_HEADERIMAGE_BITMAP "header.bmp"
!define MUI_ABORTWARNING
!define MUI_ABORTWARNING_TEXT "Are you sure you want to cancel the Smart Traffic Monitor installation?"

; ---- pages ----
!define MUI_WELCOMEPAGE_TITLE "Welcome to Smart Traffic Monitor"
!define MUI_WELCOMEPAGE_TEXT "This will install Smart Traffic Monitor ${VERSION} (beta) on your computer.$\r$\n$\r$\nCount vehicles, measure their speed and run a traffic study from any traffic video or CCTV camera.$\r$\n$\r$\nEverything the app needs is included - no internet or extra downloads required.$\r$\n$\r$\nClick Next to continue."
!insertmacro MUI_PAGE_WELCOME

!define MUI_LICENSEPAGE_CHECKBOX
!define MUI_LICENSEPAGE_CHECKBOX_TEXT "I have read and agree to the Terms of Use"
!define MUI_PAGE_HEADER_TEXT "Terms of Use"
!define MUI_PAGE_HEADER_SUBTEXT "Please read the terms before installing Smart Traffic Monitor."
!define MUI_LICENSEPAGE_TEXT_TOP "Scroll down to read all the terms."
!insertmacro MUI_PAGE_LICENSE "terms.txt"

!define MUI_PAGE_HEADER_SUBTEXT "Choose the folder where Smart Traffic Monitor will be installed."
!insertmacro MUI_PAGE_DIRECTORY

!define MUI_PAGE_HEADER_TEXT "Installing"
!define MUI_PAGE_HEADER_SUBTEXT "Please wait while Smart Traffic Monitor is being installed. This can take a minute."
!insertmacro MUI_PAGE_INSTFILES

!define MUI_FINISHPAGE_TITLE "Smart Traffic Monitor is ready!"
!define MUI_FINISHPAGE_TEXT "Smart Traffic Monitor has been installed.$\r$\n$\r$\nOpen it from the Desktop or the Start menu.$\r$\n$\r$\nThis is a beta version - feedback is welcome from the Feedback page inside the app."
!define MUI_FINISHPAGE_RUN "$INSTDIR\${EXE}"
!define MUI_FINISHPAGE_RUN_TEXT "Open Smart Traffic Monitor now"
!define MUI_FINISHPAGE_LINK "Visit the project on GitHub"
!define MUI_FINISHPAGE_LINK_LOCATION "${URL}"
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "Smart Traffic Monitor needs 64-bit Windows 10 or 11."
    Abort
  ${EndIf}
  SetRegView 64
FunctionEnd

Function un.onInit
  SetRegView 64
FunctionEnd

Section "Smart Traffic Monitor" SecMain
  SectionIn RO
  ; remove an older version's files and old small updates (settings/results are kept)
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\app"
  SetShellVarContext current
  RMDir /r "$LOCALAPPDATA\SmartTrafficMonitor\app"
  RMDir /r "$LOCALAPPDATA\SmartTrafficMonitor\app_pending"

  SetOutPath "$INSTDIR"
  File "SmartTrafficMonitor.exe"
  File "icon.ico"
  File "terms.txt"
  File /r "..\stage\SmartTrafficMonitor\*"

  ; shortcuts for all users
  SetShellVarContext all
  CreateDirectory "$SMPROGRAMS\${APP}"
  CreateShortcut "$SMPROGRAMS\${APP}\${APP}.lnk" "$INSTDIR\${EXE}" "" "$INSTDIR\icon.ico" 0
  CreateShortcut "$SMPROGRAMS\${APP}\Uninstall ${APP}.lnk" "$INSTDIR\Uninstall.exe" "" "$INSTDIR\icon.ico" 0
  CreateShortcut "$DESKTOP\${APP}.lnk" "$INSTDIR\${EXE}" "" "$INSTDIR\icon.ico" 0

  ; Add/Remove Programs entry
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "Software\SmartTrafficMonitor" "InstallDir" "$INSTDIR"
  WriteRegStr HKLM "${UNINST}" "DisplayName" "${APP}"
  WriteRegStr HKLM "${UNINST}" "DisplayVersion" "${VERSION} beta"
  WriteRegStr HKLM "${UNINST}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKLM "${UNINST}" "URLInfoAbout" "${URL}"
  WriteRegStr HKLM "${UNINST}" "HelpLink" "${URL}/issues"
  WriteRegStr HKLM "${UNINST}" "DisplayIcon" "$INSTDIR\icon.ico"
  WriteRegStr HKLM "${UNINST}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKLM "${UNINST}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKLM "${UNINST}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKLM "${UNINST}" "NoModify" 1
  WriteRegDWORD HKLM "${UNINST}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKLM "${UNINST}" "EstimatedSize" "$0"
SectionEnd

Section "Uninstall"
  SetShellVarContext all
  Delete "$DESKTOP\${APP}.lnk"
  RMDir /r "$SMPROGRAMS\${APP}"
  RMDir /r "$INSTDIR\runtime"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\${EXE}"
  Delete "$INSTDIR\icon.ico"
  Delete "$INSTDIR\terms.txt"
  Delete "$INSTDIR\LICENSE.txt"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  SetShellVarContext current
  RMDir /r "$LOCALAPPDATA\SmartTrafficMonitor\app"
  RMDir /r "$LOCALAPPDATA\SmartTrafficMonitor\app_pending"
  DeleteRegKey HKLM "${UNINST}"
  DeleteRegKey HKLM "Software\SmartTrafficMonitor"
SectionEnd
