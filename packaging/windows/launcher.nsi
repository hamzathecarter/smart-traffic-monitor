; SmartTrafficMonitor.exe - starts the app with the bundled Python (no console window)
Unicode true
Name "Smart Traffic Monitor"
OutFile "SmartTrafficMonitor.exe"
Icon "icon.ico"
RequestExecutionLevel user
SilentInstall silent
ManifestDPIAware true
!include "FileFunc.nsh"

VIProductVersion "0.3.0.0"
VIAddVersionKey "ProductName" "Smart Traffic Monitor"
VIAddVersionKey "CompanyName" "Muhammad Hamza (hamzathecarter)"
VIAddVersionKey "LegalCopyright" "Copyright (c) 2026 Muhammad Hamza. All rights reserved."
VIAddVersionKey "FileDescription" "Smart Traffic Monitor"
VIAddVersionKey "FileVersion" "0.3.0"
VIAddVersionKey "ProductVersion" "0.3.0 beta"

Section
  ${GetParameters} $R0
  IfFileExists "$EXEDIR\runtime\pythonw.exe" runtime_ok 0
    MessageBox MB_ICONSTOP "Smart Traffic Monitor is not installed correctly.$\r$\n$\r$\nPlease reinstall it from:$\r$\ngithub.com/hamzathecarter/smart-traffic-monitor/releases"
    Quit
  runtime_ok:

  ; apply a downloaded update (small patch) if one is waiting
  StrCpy $1 "$LOCALAPPDATA\SmartTrafficMonitor"
  IfFileExists "$1\app_pending\app.py" 0 no_pending
    RMDir /r "$1\app"
    Rename "$1\app_pending" "$1\app"
  no_pending:

  ; use the updated app if present, otherwise the installed one
  StrCpy $2 "$EXEDIR\app"
  IfFileExists "$1\app\app.py" 0 +2
    StrCpy $2 "$1\app"

  SetOutPath "$2"
  Exec '"$EXEDIR\runtime\pythonw.exe" "$2\app.py" $R0'
SectionEnd
