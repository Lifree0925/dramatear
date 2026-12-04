; DramaTear 安装钩子：覆盖前清理残留 sidecar，安装后把关键文件缺失从「静默失败」变成可定位错误。
; 该文件只被 Tauri NSIS 安装器 include，不参与应用运行时。

!include nsDialogs.nsh
!include LogicLib.nsh
!include StrFunc.nsh
${StrRep}

Var DTDataDirectory
Var DTDataDirectoryInput
Var DTDataDirectoryBrowse

!macro NSIS_HOOK_PREFINISHPAGE
  Page custom DTDataDirectoryPageCreate DTDataDirectoryPageLeave ""
!macroend

Function DTDataDirectoryPageCreate
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}
  IfFileExists "$APPDATA\com.dramatear.desktop\data-location.json" dtDataDirectoryAlreadySet
  ${NSD_CreateLabel} 0 0 100% 22u "数据位置 / Data location"
  Pop $0
  ${NSD_CreateLabel} 0 25u 100% 25u "视频、任务和报告将保存在此文件夹。可在设置中迁移。"
  Pop $0
  ${NSD_CreateText} 0 52u 77% 13u "$APPDATA\com.dramatear.desktop"
  Pop $DTDataDirectoryInput
  ${NSD_CreateButton} 79% 52u 21% 14u "浏览… / Browse"
  Pop $DTDataDirectoryBrowse
  ${NSD_OnClick} $DTDataDirectoryBrowse DTDataDirectoryBrowseClick
  nsDialogs::Show
  Return
dtDataDirectoryAlreadySet:
  ${NSD_CreateLabel} 0 0 100% 30u "数据目录已设置。要更改位置，请在应用的设置中操作。"
  Pop $0
  nsDialogs::Show
FunctionEnd

Function DTDataDirectoryBrowseClick
  ${NSD_GetText} $DTDataDirectoryInput $0
  nsDialogs::SelectFolderDialog "选择数据位置 / Select data location" "$0"
  Pop $1
  StrCmp $1 "error" dtDataDirectoryBrowseDone
  StrCmp $1 "" dtDataDirectoryBrowseDone
  ${NSD_SetText} $DTDataDirectoryInput "$1"
dtDataDirectoryBrowseDone:
FunctionEnd

Function DTDataDirectoryPageLeave
  IfFileExists "$APPDATA\com.dramatear.desktop\data-location.json" dtDataDirectoryUnchanged
  ${NSD_GetText} $DTDataDirectoryInput $DTDataDirectory
  ${If} $DTDataDirectory == ""
    MessageBox MB_ICONEXCLAMATION|MB_OK "请选择数据保存目录 / Choose a data folder."
    Abort
  ${EndIf}
  GetFullPathName $DTDataDirectory "$DTDataDirectory"
  ${StrRep} $DTDataDirectory $DTDataDirectory "$\\" "/"
  ${StrRep} $0 $APPDATA "$\\" "/"
  StrCpy $1 "$0/com.dramatear.desktop"
  GetFullPathName $1 "$1"
  ${StrRep} $1 $1 "$\\" "/"
  StrCmp /I $DTDataDirectory $1 dtDataDirectoryUnchanged

  FindFirst $R0 $R1 "$DTDataDirectory\*.*"
  IfErrors dtDataDirectoryEmpty
  StrCmp $R1 "." dtDataDirectoryFindNext
  StrCmp $R1 ".." dtDataDirectoryFindNext
  FindClose $R0
  MessageBox MB_ICONEXCLAMATION|MB_OK "请选择空文件夹 / Choose an empty folder."
  Abort
dtDataDirectoryFindNext:
  FindNext $R0 $R1
  IfErrors dtDataDirectoryClose
  StrCmp $R1 "." dtDataDirectoryFindNext
  StrCmp $R1 ".." dtDataDirectoryFindNext
  FindClose $R0
  MessageBox MB_ICONEXCLAMATION|MB_OK "请选择空文件夹 / Choose an empty folder."
  Abort
dtDataDirectoryClose:
  FindClose $R0
dtDataDirectoryEmpty:

  CreateDirectory "$APPDATA\com.dramatear.desktop"
  FileOpen $0 "$APPDATA\com.dramatear.desktop\data-location.json.tmp" w
  FileWriteUTF16LE /BOM $0 "{$\"active_path$\":$\"$1$\",$\"pending_path$\":$\"$DTDataDirectory$\",$\"error$\":null}"
  FileClose $0
  Rename "$APPDATA\com.dramatear.desktop\data-location.json.tmp" "$APPDATA\com.dramatear.desktop\data-location.json"

dtDataDirectoryUnchanged:
FunctionEnd

!macro DT_WRITE_INSTALL_CHECK_MESSAGE
  FileOpen $9 "$TEMP\dramatear-install-check.log" w
  FileWrite $9 "$INSTDIR$\r$\n"
  FileWrite $9 "安装后自检失败：${DT_INSTALL_CHECK_MESSAGE}$\r$\n"
  FileClose $9
  DetailPrint "${DT_INSTALL_CHECK_MESSAGE}"
!macroend

!macro NSIS_HOOK_PREINSTALL
  ; 覆盖安装前先关闭旧主程序，再清理 sidecar。
  ; 只杀 sidecar 会让旧窗口继续运行并显示“本地服务已退出”，也会干扰新版本启动。
  DetailPrint "关闭正在运行的 DramaTear"
  nsExec::ExecToLog 'taskkill /F /IM dramatear.exe'
  Pop $0
  DetailPrint "关闭残留的本地服务"
  nsExec::ExecToLog 'taskkill /F /IM dramatear-backend.exe'
  Pop $0
!macroend

!macro NSIS_HOOK_POSTINSTALL
  ${IfNot} ${FileExists} "$INSTDIR\dramatear.exe"
    !define DT_INSTALL_CHECK_MESSAGE "缺少主程序 dramatear.exe；安装包可能不完整"
    !insertmacro DT_WRITE_INSTALL_CHECK_MESSAGE
    IfSilent dtPostInstallAbort
    MessageBox MB_ICONSTOP|MB_OK "DramaTear 安装不完整：缺少主程序。请重新下载安装包并校验 SHA-256。"
    dtPostInstallAbort:
    Abort
    !undef DT_INSTALL_CHECK_MESSAGE
  ${EndIf}

  ${IfNot} ${FileExists} "$INSTDIR\dramatear-backend.exe"
    !define DT_INSTALL_CHECK_MESSAGE "缺少后端 dramatear-backend.exe；安装包可能不完整"
    !insertmacro DT_WRITE_INSTALL_CHECK_MESSAGE
    IfSilent dtPostInstallBackendAbort
    MessageBox MB_ICONSTOP|MB_OK "DramaTear 安装不完整：缺少本地服务。请重新下载安装包并校验 SHA-256。"
    dtPostInstallBackendAbort:
    Abort
    !undef DT_INSTALL_CHECK_MESSAGE
  ${EndIf}
!macroend
