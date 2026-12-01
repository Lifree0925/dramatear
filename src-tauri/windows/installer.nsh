; DramaTear 安装钩子：覆盖前清理残留 sidecar，安装后把关键文件缺失从「静默失败」变成可定位错误。
; 该文件只被 Tauri NSIS 安装器 include，不参与应用运行时。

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
