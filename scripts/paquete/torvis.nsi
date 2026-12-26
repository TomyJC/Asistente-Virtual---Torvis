; El instalador de Torvis para Windows: Torvis-VERSIÓN.exe. Lo crea «python3 scripts/paquetes.py exe».
;
; No pide administrador: todo queda en %LOCALAPPDATA%\Programs\Torvis, en carpetas propias que el
; desinstalador puede borrar enteras. Lleva el código y uv; Python, las bibliotecas, la voz y Whisper
; se descargan aquí. Los ajustes, el historial y las claves viven fuera y no se tocan.
Unicode true
SetCompressor /SOLID lzma
!include MUI2.nsh
!include LogicLib.nsh
!include Sections.nsh
!include WinVer.nsh
!include x64.nsh

; Lo que escribe en el disco cada paso, en MB, medido en un Windows 10 limpio: el peso de cada uno en la
; barra. Si cambia lo que se descarga, la barra se queda un rato quieta o da un salto; nada más.
!define MBUV 800
!define MBTORVIS 550
!define MBCLAUDE 640          ; lo que descarga; al acabar lo copia otra vez, en un momento
!define MBGIT 70
!define MBNVIDIA 3500           ; más en las bibliotecas
!define MBWHISPER 1000          ; más en Whisper, que con la tarjeta es el mediano

!define CLAVE "Software\Microsoft\Windows\CurrentVersion\Uninstall\Torvis"

Name "Torvis"
OutFile "${SALIDA}"
InstallDir "$LOCALAPPDATA\Programs\Torvis"
RequestExecutionLevel user
ManifestDPIAware true
ShowInstDetails show
ShowUninstDetails show
BrandingText "Torvis ${VERSION}"

VIProductVersion "${NUMERO}"
VIAddVersionKey ProductName "Torvis"
VIAddVersionKey FileDescription "Instalador de Torvis"
VIAddVersionKey FileVersion "${VERSION}"
VIAddVersionKey ProductVersion "${VERSION}"
VIAddVersionKey CompanyName "TomyJC"
VIAddVersionKey LegalCopyright "TomyJC"

!define MUI_ICON "${ICONO}"
!define MUI_UNICON "${ICONO}"
!define MUI_WELCOMEFINISHPAGE_BITMAP "${LADO}"
!define MUI_ABORTWARNING
!define MUI_CUSTOMFUNCTION_GUIINIT MarcaVentana

!define MUI_WELCOMEPAGE_TITLE "$(BienvenidaTitulo)"
!define MUI_WELCOMEPAGE_TEXT "$(BienvenidaTexto)"
!insertmacro MUI_PAGE_WELCOME
!define MUI_PAGE_CUSTOMFUNCTION_PRE ComponentesPre
!define MUI_COMPONENTSPAGE_SMALLDESC
!insertmacro MUI_PAGE_COMPONENTS
!define MUI_PAGE_CUSTOMFUNCTION_SHOW BarraPropia
!define MUI_PAGE_HEADER_TEXT "$(InstalaTitulo)"
!define MUI_PAGE_HEADER_SUBTEXT "$(InstalaTexto)"
!define MUI_INSTFILESPAGE_FINISHHEADER_TEXT "$(FinTitulo)"
!define MUI_INSTFILESPAGE_FINISHHEADER_SUBTEXT " "
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_TITLE "$(FinTitulo)"
!define MUI_FINISHPAGE_TEXT "$(FinTexto)"
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_TEXT "$(FinAbrir)"
!define MUI_FINISHPAGE_RUN_FUNCTION Abre
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Spanish"
!insertmacro MUI_LANGUAGE "English"

LangString BienvenidaTitulo ${LANG_SPANISH} "Instalar Torvis"
LangString BienvenidaTitulo ${LANG_ENGLISH} "Install Torvis"
LangString BienvenidaTexto ${LANG_SPANISH} "Torvis es un asistente de voz para tu equipo.$\r$\n$\r$\nVoy a descargar Python, sus bibliotecas, una voz y Whisper, que entiende lo que dices: cerca de 1 GB, o varios más si usas la tarjeta NVIDIA. Hace falta internet y puede tardar varios minutos.$\r$\n$\r$\nQueda solo en tu usuario, sin permisos de administrador. Si ya tenías Torvis, se cierra y se pone al día; tus ajustes se conservan."
LangString BienvenidaTexto ${LANG_ENGLISH} "Torvis is a voice assistant for your computer.$\r$\n$\r$\nThis will download Python, its libraries, a voice and Whisper, which understands what you say: about 1 GB, or several more if you use the NVIDIA card. It needs internet and may take several minutes.$\r$\n$\r$\nIt is installed only for your user, without administrator rights. If you already had Torvis, it is closed and updated; your settings are kept."
LangString InstalaTitulo ${LANG_SPANISH} "Instalando"
LangString InstalaTitulo ${LANG_ENGLISH} "Installing"
LangString InstalaTexto ${LANG_SPANISH} "Puedes seguir usando el equipo mientras tanto."
LangString InstalaTexto ${LANG_ENGLISH} "You can keep using your computer meanwhile."
LangString FinTitulo ${LANG_SPANISH} "Torvis está instalado"
LangString FinTitulo ${LANG_ENGLISH} "Torvis is installed"
LangString FinTexto ${LANG_SPANISH} "Lo tienes en el menú Inicio y arrancará al iniciar sesión.$\r$\n$\r$\nLa primera vez te pedirá elegir la IA y el micrófono."
LangString FinTexto ${LANG_ENGLISH} "It is in the Start menu and will start when you sign in.$\r$\n$\r$\nThe first time, it will ask you to choose the AI and the microphone."
LangString FinAbrir ${LANG_SPANISH} "Abrir Torvis"
LangString FinAbrir ${LANG_ENGLISH} "Open Torvis"

LangString SecTorvis ${LANG_SPANISH} "Torvis"
LangString SecTorvis ${LANG_ENGLISH} "Torvis"
LangString SecNvidia ${LANG_SPANISH} "Usar la tarjeta NVIDIA"
LangString SecNvidia ${LANG_ENGLISH} "Use the NVIDIA card"
LangString SecGit ${LANG_SPANISH} "Git para Windows"
LangString SecGit ${LANG_ENGLISH} "Git for Windows"
LangString SecClaude ${LANG_SPANISH} "Claude Code"
LangString SecClaude ${LANG_ENGLISH} "Claude Code"
LangString DescTorvis ${LANG_SPANISH} "El programa, la voz y Whisper."
LangString DescTorvis ${LANG_ENGLISH} "The program, the voice and Whisper."
LangString DescNvidia ${LANG_SPANISH} "Entiende lo que dices más rápido y mejor. Descarga varios GB más."
LangString DescNvidia ${LANG_ENGLISH} "Understands you faster and better. Downloads several more GB."
LangString DescGit ${LANG_SPANISH} "Claude lo usa para ejecutar órdenes. Windows te pedirá permiso para instalarlo."
LangString DescGit ${LANG_ENGLISH} "Claude uses it to run commands. Windows will ask for permission to install it."
LangString DescClaude ${LANG_SPANISH} "Para usar Torvis con tu cuenta de Claude. Es el programa oficial de Anthropic y se baja de claude.ai."
LangString DescClaude ${LANG_ENGLISH} "To use Torvis with your Claude account. It is the official Anthropic program, downloaded from claude.ai."

LangString SinWindows ${LANG_SPANISH} "Torvis necesita Windows 10 o 11 de 64 bits."
LangString SinWindows ${LANG_ENGLISH} "Torvis needs 64-bit Windows 10 or 11."
LangString YaAbierto ${LANG_SPANISH} "El instalador de Torvis ya está abierto."
LangString YaAbierto ${LANG_ENGLISH} "The Torvis installer is already open."
LangString PasoCerrar ${LANG_SPANISH} "Cierro Torvis si está abierto…"
LangString PasoCerrar ${LANG_ENGLISH} "Closing Torvis if it is open…"
LangString PasoPython ${LANG_SPANISH} "Descargo Python y las bibliotecas de Torvis…"
LangString PasoPython ${LANG_ENGLISH} "Downloading Python and the Torvis libraries…"
LangString PasoGit ${LANG_SPANISH} "Instalo Git para Windows…"
LangString PasoGit ${LANG_ENGLISH} "Installing Git for Windows…"
LangString PasoGitMal ${LANG_SPANISH} "Aviso: Git no se instaló. Puedes hacerlo después desde https://git-scm.com/download/win"
LangString PasoGitMal ${LANG_ENGLISH} "Warning: Git was not installed. You can do it later from https://git-scm.com/download/win"
LangString PasoClaude ${LANG_SPANISH} "Instalo Claude Code…"
LangString PasoClaude ${LANG_ENGLISH} "Installing Claude Code…"
LangString PasoClaudeMal ${LANG_SPANISH} "Aviso: Claude Code no se instaló. Torvis lo instalará cuando entres con tu cuenta de Claude."
LangString PasoClaudeMal ${LANG_ENGLISH} "Warning: Claude Code was not installed. Torvis will install it when you sign in with your Claude account."
LangString PasoTorvis ${LANG_SPANISH} "Preparo la voz, Whisper y el menú Inicio…"
LangString PasoTorvis ${LANG_ENGLISH} "Preparing the voice, Whisper and the Start menu…"
LangString FallaCerrar ${LANG_SPANISH} "Torvis sigue abierto y no puedo cambiar sus archivos. Ciérralo y pulsa Reintentar."
LangString FallaCerrar ${LANG_ENGLISH} "Torvis is still open and its files cannot be changed. Close it and press Retry."
LangString FallaRed ${LANG_SPANISH} "No pude descargar lo que falta. Revisa la conexión y el espacio libre, y pulsa Reintentar: sigue donde se quedó."
LangString FallaRed ${LANG_ENGLISH} "The download failed. Check your connection and free space, and press Retry: it continues where it stopped."
LangString FallaFin ${LANG_SPANISH} "Torvis no terminó de instalarse. Vuelve a abrir este instalador para seguir. El detalle está en:$\r$\n$INSTDIR\instalacion.log"
LangString FallaFin ${LANG_ENGLISH} "Torvis was not fully installed. Open this installer again to continue. The details are in:$\r$\n$INSTDIR\instalacion.log"
LangString Quitado ${LANG_SPANISH} "Tus ajustes, tu historial y Whisper se quedan, por si vuelves. Las carpetas están en la lista de arriba."
LangString Quitado ${LANG_ENGLISH} "Your settings, history and Whisper are kept in case you come back. The folders are listed above."

; --- Piezas ------------------------------------------------------------------------

!macro Variable nombre valor
  System::Call 'kernel32::SetEnvironmentVariable(t "${nombre}", t "${valor}")'
!macroend

; Lo que uv y Python ven: solo lo de esta carpeta, sin los ajustes de otros Python del equipo.
!macro Entorno
  System::Call 'kernel32::SetEnvironmentVariable(t "PYTHONHOME", p 0)'
  System::Call 'kernel32::SetEnvironmentVariable(t "PYTHONPATH", p 0)'
  System::Call 'kernel32::SetEnvironmentVariable(t "VIRTUAL_ENV", p 0)'
  !insertmacro Variable UV_NO_CONFIG "1"
  !insertmacro Variable UV_PROJECT_ENVIRONMENT "$INSTDIR\entorno"
  !insertmacro Variable UV_PYTHON_INSTALL_DIR "$INSTDIR\python"
  !insertmacro Variable UV_PYTHON_PREFERENCE "only-managed"
  !insertmacro Variable UV_PYTHON_INSTALL_REGISTRY "0"
  !insertmacro Variable UV_PYTHON_INSTALL_BIN "0"
  !insertmacro Variable UV_CACHE_DIR "$INSTDIR\cache"
  !insertmacro Variable TORVIS_SALIDA "mbcs"
!macroend

; Cierra los programas que se ejecutan desde esta carpeta, y ningún otro. La ruta viaja en una variable:
; un nombre de usuario con comillas no rompe la orden. Sin cerrar a sus hijos: si a este instalador lo
; abrió Torvis, es uno de ellos. Con el PowerShell de 64 bits (Sysnative): el de 32, que es el que
; tocaría a este instalador, no ve la ruta de los programas de 64. $0 queda en 0 si ya no hay ninguno.
!macro Cierra
  !insertmacro Variable TORVIS_CARPETA "$INSTDIR\"
  nsExec::ExecToLog `"$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -Command "\
$$de = { Get-Process | Where-Object { $$_.Path -and ($$_.Path.StartsWith($$env:TORVIS_CARPETA + 'entorno\', 'OrdinalIgnoreCase') -or $$_.Path.StartsWith($$env:TORVIS_CARPETA + 'python\', 'OrdinalIgnoreCase')) } }; \
& $$de | Stop-Process -Force -ErrorAction SilentlyContinue; \
foreach ($$i in 1..20) { if (-not (& $$de)) { exit 0 }; Start-Sleep -Milliseconds 250 }; exit 1"`
  Pop $0
!macroend

Function MarcaVentana
  SendMessage $HWNDPARENT ${WM_SETTEXT} 0 "STR:Torvis ${VERSION}"
FunctionEnd

; --- La barra con el porcentaje ---
; La de NSIS avanza por instrucciones, no por tiempo ni por tamaño: se esconde y se pone otra en su sitio.
Var Barra
Var Rotulo
Var Total       ; MB de todos los pasos elegidos
Var Hecho       ; MB de los pasos terminados
Var Puesto      ; lo que marca la barra, de 0 a 1000: nunca retrocede
Var Orden
Var Peso
Var Linea

Function BarraPropia
  FindWindow $0 "#32770" "" $HWNDPARENT
  GetDlgItem $1 $0 1004
  System::Call '*(i, i, i, i) p .r2'
  System::Call 'user32::GetWindowRect(p r1, p r2)'
  System::Call 'user32::MapWindowPoints(p 0, p r0, p r2, i 2)'
  System::Call '*$2(i .r3, i .r4, i .r5, i .r6)'
  System::Free $2
  IntOp $5 $5 - $3      ; ancho
  IntOp $6 $6 - $4      ; alto
  IntOp $7 $5 / 9       ; para «100 %»
  IntOp $5 $5 - $7
  ShowWindow $1 ${SW_HIDE}
  System::Call 'user32::CreateWindowEx(i 0, t "msctls_progress32", t "", i 0x50000001, i r3, i r4, i r5, i r6, p r0, p 0, p 0, p 0) p .r8'
  StrCpy $Barra $8
  SendMessage $Barra 0x406 0 1000     ; PBM_SETRANGE32
  IntOp $3 $3 + $5
  System::Call 'user32::CreateWindowEx(i 0, t "STATIC", t "0 %", i 0x50000202, i r3, i r4, i r7, i r6, p r0, p 0, p 0, p 0) p .r8'
  StrCpy $Rotulo $8
  GetDlgItem $1 $0 1006
  SendMessage $1 ${WM_GETFONT} 0 0 $2
  SendMessage $Rotulo ${WM_SETFONT} $2 1
FunctionEnd

; $1: MB que lleva el paso en marcha.
Function Avanza
  ${If} $1 > $Peso
    StrCpy $1 $Peso
  ${EndIf}
  IntOp $1 $1 + $Hecho
  IntOp $1 $1 * 1000
  IntOp $1 $1 / $Total
  ${If} $1 > 990        ; el 100 %, solo cuando está
    StrCpy $1 990
  ${EndIf}
  ${If} $1 > $Puesto
    StrCpy $Puesto $1
    Call Pinta
  ${EndIf}
FunctionEnd

Function Pinta
  SendMessage $Barra ${PBM_SETPOS} $Puesto 0
  IntOp $1 $Puesto / 10
  SendMessage $Rotulo ${WM_SETTEXT} 0 "STR:$1 %"
  SendMessage $HWNDPARENT ${WM_SETTEXT} 0 "STR:$1 % · Torvis ${VERSION}"
FunctionEnd

; Lo que el programa haya escrito desde la última vez, línea a línea. $6: el archivo.
Function LeeSalida
  ${Do}
    ClearErrors
    FileRead $6 $1
    ${If} ${Errors}
    ${OrIf} $1 == ""
      ${ExitDo}
    ${EndIf}
    StrCpy $Linea "$Linea$1"
    StrCpy $2 $1 1 -1
    ${If} $2 == "$\n"
    ${OrIf} $2 == "$\r"
      ${Do}
        StrCpy $2 $Linea 1 -1
        ${If} $2 != "$\n"
        ${AndIf} $2 != "$\r"
          ${ExitDo}
        ${EndIf}
        StrCpy $Linea $Linea -1
      ${Loop}
      ${If} $Linea != ""
        DetailPrint "$Linea"
      ${EndIf}
      StrCpy $Linea ""
    ${EndIf}
  ${Loop}
  ClearErrors
FunctionEnd

; Ejecuta $Orden sin ventana, enseña lo que dice y mueve la barra con lo que escriben en el disco él y los
; programas que abre: van en un «job» de Windows, que lleva la cuenta. $0: el código, o «error».
Function Ejecuta
  StrCpy $Linea ""
  StrCpy $0 "error"
  System::Call '*(i 12, p 0, i 1) p .r1'        ; SECURITY_ATTRIBUTES: lo hereda el programa
  System::Call 'kernel32::CreateFile(t "$PLUGINSDIR\salida.txt", i 0x100004, i 7, p r1, i 2, i 0x80, p 0) p .r2'
  System::Call 'kernel32::CreateFile(t "NUL", i 0x80000000, i 3, p r1, i 3, i 0, p 0) p .r3'
  System::Free $1
  System::Call 'kernel32::CreateFile(t "$PLUGINSDIR\salida.txt", i 0x80000000, i 7, p 0, i 3, i 0x80, p 0) p .r6'
  System::Call 'kernel32::CreateJobObject(p 0, p 0) p .r7'
  System::Call '*(i 68, p 0, p 0, p 0, i 0, i 0, i 0, i 0, i 0, i 0, i 0, i 0x100, i 0, p 0, p r3, p r2, p r2) p .r4'
  System::Call '*(p 0, p 0, i 0, i 0) p .r5'
  ; CREATE_SUSPENDED | CREATE_NO_WINDOW: entra en el «job» antes de empezar.
  StrCpy $9 $Orden
  System::Call 'kernel32::CreateProcess(p 0, t r9, p 0, p 0, i 1, i 0x08000004, p 0, p 0, p r4, p r5) i .r8'
  System::Free $4
  System::Call '*$5(p .r4, p .r9)'
  System::Free $5
  System::Call 'kernel32::CloseHandle(p r2)'
  System::Call 'kernel32::CloseHandle(p r3)'
  ${If} $8 <> 0
    System::Call 'kernel32::AssignProcessToJobObject(p r7, p r4)'
    System::Call 'kernel32::ResumeThread(p r9)'
    System::Call 'kernel32::CloseHandle(p r9)'
    System::Alloc 96
    Pop $5
    ${Do}
      System::Call 'kernel32::WaitForSingleObject(p r4, i 250) i .r8'
      Call LeeSalida
      System::Call 'kernel32::QueryInformationJobObject(p r7, i 8, p r5, i 96, p 0) i .r3'
      ${If} $3 <> 0
        IntOp $3 $5 + 80        ; IO_COUNTERS.WriteTransferCount
        System::Call '*$3(l .r1)'
        System::Int64Op $1 / 1048576
        Pop $1
        Call Avanza
      ${EndIf}
    ${LoopWhile} $8 = 258       ; WAIT_TIMEOUT
    System::Free $5
    System::Call 'kernel32::GetExitCodeProcess(p r4, *i .r0)'
    System::Call 'kernel32::CloseHandle(p r4)'
    ${If} $Linea != ""
      DetailPrint "$Linea"
    ${EndIf}
  ${EndIf}
  System::Call 'kernel32::CloseHandle(p r7)'
  System::Call 'kernel32::CloseHandle(p r6)'
  SetDetailsPrint none
  Delete "$PLUGINSDIR\salida.txt"
  SetDetailsPrint both
FunctionEnd

!macro Ejecuta peso orden
  StrCpy $Peso ${peso}
  StrCpy $Orden `${orden}`
  Call Ejecuta
!macroend

; El paso terminó: cuenta entero aunque escribiera menos, porque algo ya estaba.
Function Cumplido
  StrCpy $1 $Peso
  Call Avanza
  IntOp $Hecho $Hecho + $Peso
FunctionEnd

; La lista de detalles, a instalacion.log: es lo que hace falta para ayudar a quien le falló.
Function GuardaDetalle
  Push $0
  Push $1
  Push $2
  Push $3
  Push $4
  Push $5
  FindWindow $0 "#32770" "" $HWNDPARENT
  GetDlgItem $0 $0 1016
  ${If} $0 <> 0
    FileOpen $1 "$INSTDIR\instalacion.log" w
    FileWriteWord $1 0xFEFF
    SendMessage $0 0x1004 0 0 $2      ; LVM_GETITEMCOUNT
    System::Call '*(&t1024) p .r3'
    StrCpy $4 0
    ${While} $4 < $2
      System::Call '*(i 0, i 0, i 0, i 0, i 0, p r3, i 1023, i 0, p 0) p .r5'
      System::Call 'user32::SendMessage(p r0, i 0x1073, p r4, p r5)'      ; LVM_GETITEMTEXTW
      System::Free $5
      System::Call '*$3(&t1024 .r5)'
      FileWriteUTF16LE $1 "$5$\r$\n"
      IntOp $4 $4 + 1
    ${EndWhile}
    System::Free $3
    FileClose $1
  ${EndIf}
  Pop $5
  Pop $4
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

Function Falla
  Call GuardaDetalle
  SetErrorLevel 1
  MessageBox MB_OK|MB_ICONSTOP "$(FallaFin)" /SD IDOK
  Abort
FunctionEnd

; Fuera de la carpeta del programa: Windows no deja borrar la carpeta de trabajo de un proceso vivo.
; Sin TORVIS_SALIDA: es para que este instalador lea las salidas en mbcs. Torvis la heredaría, y la ventana,
; que lee UTF-8, mostraría «�» en lugar de tildes y eñes.
Function Abre
  System::Call 'kernel32::SetEnvironmentVariable(t "TORVIS_SALIDA", p 0)'
  SetOutPath "$PROFILE"
  Exec '"$INSTDIR\entorno\Scripts\pythonw.exe" -m torvis --interfaz'
FunctionEnd

; --- Instalar ----------------------------------------------------------------------

Section "$(SecTorvis)" Torvis
  SectionIn RO
  AddSize ${TAMANO}
  Call Cuenta
  !insertmacro Entorno
  DetailPrint "$(PasoCerrar)"
  ${Do}
    !insertmacro Cierra
    ${If} $0 == 0
      ${ExitDo}
    ${EndIf}
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(FallaCerrar)" /SD IDCANCEL IDRETRY +2
    Call Falla
  ${Loop}

  ; Solo lo que se copia aquí. El entorno se conserva: al actualizar se descarga lo que cambió.
  SetDetailsPrint none
  RMDir /r "$INSTDIR\programa"
  SetOutPath "$INSTDIR\programa"
  File /r "${PROGRAMA}/*.*"
  SetOutPath "$INSTDIR"
  File "${UV}"
  File "/oname=torvis.ico" "${ICONO}"

  ; Antes de descargar: si algo falla, también se puede quitar.
  WriteUninstaller "$INSTDIR\Desinstalar.exe"
  WriteRegStr HKCU "${CLAVE}" "DisplayName" "Torvis"
  WriteRegStr HKCU "${CLAVE}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${CLAVE}" "Publisher" "TomyJC"
  WriteRegStr HKCU "${CLAVE}" "DisplayIcon" "$INSTDIR\torvis.ico"
  WriteRegStr HKCU "${CLAVE}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${CLAVE}" "UninstallString" '"$INSTDIR\Desinstalar.exe"'
  WriteRegStr HKCU "${CLAVE}" "QuietUninstallString" '"$INSTDIR\Desinstalar.exe" /S'
  WriteRegDWORD HKCU "${CLAVE}" "NoModify" 1
  WriteRegDWORD HKCU "${CLAVE}" "NoRepair" 1
  SetDetailsPrint both
SectionEnd

Section /o "$(SecNvidia)" Nvidia
  AddSize 3500000
SectionEnd

Section /o "$(SecGit)" Git
  AddSize 350000
  DetailPrint "$(PasoGit)"
  !insertmacro Ejecuta ${MBGIT} 'winget install --id Git.Git -e --source winget --silent --accept-package-agreements --accept-source-agreements'
  Call Cumplido
  ${If} $0 != 0
    DetailPrint "$(PasoGitMal)"
  ${EndIf}
SectionEnd

; Con su instalador oficial, que lo deja en %USERPROFILE%\.local\bin y lo pone al día solo. Con el
; PowerShell de 64 bits: el de 32 haría creer al instalador que este Windows es de 32.
Section /o "$(SecClaude)" Claude
  AddSize 650000
  DetailPrint "$(PasoClaude)"
  !insertmacro Ejecuta ${MBCLAUDE} `"$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "\
[Console]::OutputEncoding = [Text.Encoding]::UTF8; \
$$dice = irm https://claude.ai/install.ps1 | iex 2>&1 | Out-String; \
[Console]::OutputEncoding = [Text.Encoding]::Default; $$dice"`
  Call Cumplido
  ${IfNot} ${FileExists} "$PROFILE\.local\bin\claude.exe"
    DetailPrint "$(PasoClaudeMal)"
  ${EndIf}
SectionEnd

Section "-Preparar"
  StrCpy $R1 ""
  StrCpy $R2 ${MBUV}
  StrCpy $R3 ${MBTORVIS}
  ${If} ${SectionIsSelected} ${Nvidia}
    StrCpy $R1 "--extra cuda"
    IntOp $R2 $R2 + ${MBNVIDIA}
    IntOp $R3 $R3 + ${MBWHISPER}
  ${EndIf}
  DetailPrint "$(PasoPython)"
  ${Do}
    !insertmacro Ejecuta $R2 '"$INSTDIR\uv.exe" sync --project "$INSTDIR\programa" --python ${PYTHON} --no-dev --frozen --no-editable --inexact --reinstall-package torvis ${PARTES} $R1'
    ${If} $0 == 0
      ${ExitDo}
    ${EndIf}
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(FallaRed)" /SD IDCANCEL IDRETRY +2
    Call Falla
  ${Loop}

  Call Cumplido
  DetailPrint "$(PasoTorvis)"
  SetDetailsPrint none
  SetOutPath "$PROFILE"
  SetDetailsPrint both
  ${Do}
    !insertmacro Ejecuta $R3 '"$INSTDIR\entorno\Scripts\python.exe" -u -m torvis --instalar'
    ${If} $0 == 0
      ${ExitDo}
    ${EndIf}
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(FallaRed)" /SD IDCANCEL IDRETRY +2
    Call Falla
  ${Loop}
  Call Cumplido
  SetDetailsPrint none
  RMDir /r "$INSTDIR\cache"       ; varios GB que ya están en el entorno
  SetDetailsPrint both
  StrCpy $Puesto 1000
  Call Pinta
  Call GuardaDetalle
SectionEnd

; Después de las secciones: antes, NSIS no conoce sus nombres.
Function Cuenta
  StrCpy $Hecho 0
  StrCpy $Puesto 0
  IntOp $Total ${MBUV} + ${MBTORVIS}
  ${If} ${SectionIsSelected} ${Nvidia}
    IntOp $Total $Total + ${MBNVIDIA}
    IntOp $Total $Total + ${MBWHISPER}
  ${EndIf}
  ${If} ${SectionIsSelected} ${Git}
    IntOp $Total $Total + ${MBGIT}
  ${EndIf}
  ${If} ${SectionIsSelected} ${Claude}
    IntOp $Total $Total + ${MBCLAUDE}
  ${EndIf}
FunctionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${Torvis} "$(DescTorvis)"
  !insertmacro MUI_DESCRIPTION_TEXT ${Nvidia} "$(DescNvidia)"
  !insertmacro MUI_DESCRIPTION_TEXT ${Git} "$(DescGit)"
  !insertmacro MUI_DESCRIPTION_TEXT ${Claude} "$(DescClaude)"
!insertmacro MUI_FUNCTION_DESCRIPTION_END

; Lo que este equipo no necesita no se enseña. $R8: tarjeta NVIDIA; $R9: falta Git; $R7: falta Claude Code.
Function .onInit
  ${IfNot} ${AtLeastWin10}
  ${OrIfNot} ${RunningX64}
    MessageBox MB_OK|MB_ICONSTOP "$(SinWindows)" /SD IDOK
    SetErrorLevel 1
    Quit
  ${EndIf}
  System::Call 'kernel32::CreateMutex(p 0, i 0, t "TorvisInstalador") p .r1 ?e'
  Pop $0
  ${If} $0 = 183      ; ERROR_ALREADY_EXISTS
    MessageBox MB_OK|MB_ICONEXCLAMATION "$(YaAbierto)" /SD IDOK
    SetErrorLevel 1
    Quit
  ${EndIf}

  StrCpy $R8 0
  ${DisableX64FSRedirection}
  ${If} ${FileExists} "$SYSDIR\nvidia-smi.exe"
    StrCpy $R8 1
  ${EndIf}
  ${EnableX64FSRedirection}
  ${If} $R8 = 1
    !insertmacro SelectSection ${Nvidia}
  ${Else}
    SectionSetText ${Nvidia} ""
  ${EndIf}

  StrCpy $R9 1
  ${If} ${FileExists} "$PROGRAMFILES64\Git\bin\bash.exe"
  ${OrIf} ${FileExists} "$LOCALAPPDATA\Programs\Git\bin\bash.exe"
  ${OrIfNot} ${FileExists} "$LOCALAPPDATA\Microsoft\WindowsApps\winget.exe"
    StrCpy $R9 0
  ${EndIf}
  SetRegView 64
  ReadRegStr $0 HKLM "SOFTWARE\GitForWindows" "InstallPath"
  SetRegView lastused
  ${If} $0 != ""
    StrCpy $R9 0
  ${EndIf}
  ${If} $R9 = 1
    !insertmacro SelectSection ${Git}
  ${Else}
    SectionSetText ${Git} ""
  ${EndIf}

  StrCpy $R7 1
  ${If} ${FileExists} "$PROFILE\.local\bin\claude.exe"
    StrCpy $R7 0
  ${Else}
    SearchPath $0 "claude.exe"
    ${If} $0 != ""
      StrCpy $R7 0
    ${EndIf}
  ${EndIf}
  ${If} $R7 = 1
    !insertmacro SelectSection ${Claude}
  ${Else}
    SectionSetText ${Claude} ""
  ${EndIf}
FunctionEnd

Function ComponentesPre
  ${If} $R8 = 0
  ${AndIf} $R9 = 0
  ${AndIf} $R7 = 0
    Abort
  ${EndIf}
FunctionEnd

; --- Quitar ------------------------------------------------------------------------

Section "Uninstall"
  !insertmacro Entorno
  DetailPrint "$(PasoCerrar)"
  ${Do}
    !insertmacro Cierra
    ${If} $0 == 0
      ${ExitDo}
    ${EndIf}
    MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(FallaCerrar)" /SD IDCANCEL IDRETRY +3
    SetErrorLevel 1
    Abort
  ${Loop}
  SetOutPath "$PROFILE"
  ${If} ${FileExists} "$INSTDIR\entorno\Scripts\python.exe"
    nsExec::ExecToLog '"$INSTDIR\entorno\Scripts\python.exe" -u -m torvis --desinstalar'
    Pop $0
  ${EndIf}
  SetDetailsPrint none
  ; Por nombre, nunca la carpeta entera: si alguien guardó algo suyo dentro, se queda.
  RMDir /r "$INSTDIR\entorno"
  RMDir /r "$INSTDIR\programa"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\cache"
  Delete "$INSTDIR\uv.exe"
  Delete "$INSTDIR\torvis.ico"
  Delete "$INSTDIR\instalacion.log"
  Delete "$INSTDIR\Desinstalar.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${CLAVE}"
  SetDetailsPrint both
  DetailPrint "$(Quitado)"
SectionEnd
