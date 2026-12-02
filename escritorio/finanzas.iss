; Instalador de Control de Finanzas para Windows (Inno Setup 6). Se compila con escritorio\build.ps1 (pasa /DAppVersion=X.Y.Z); a mano:
;   ISCC /DAppVersion=0.1.0 escritorio\finanzas.iss
; Por usuario, sin administrador. Actualizar = ejecutar el instalador nuevo encima (mismo AppId).
; El desinstalador NO borra datos: la app no guarda datos financieros en el equipo (solo el perfil de la ventana, en %LOCALAPPDATA%\ControlFinanzas).

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppExe "ControlFinanzas.exe"

; VARIANTE DE PRUEBA (/DPrueba=1): otro AppId, otra carpeta y otros accesos directos; se niega a instalarse sobre la carpeta real.
#ifdef Prueba
  #define AppIdGuid "{{5E81B7C2-94AD-4D3F-A6E0-18C7F2D9B365}"
  #define AppName "Control de Finanzas (prueba)"
  #define DirName "ControlFinanzasPrueba"
  #define Salida "ControlFinanzas-Prueba-Setup-"
#else
  #define AppIdGuid "{{A3D5C1E8-7B24-4F96-8C0D-2E91B5F7A640}"
  #define AppName "Control de Finanzas"
  #define DirName "ControlFinanzas"
  #define Salida "ControlFinanzas-Setup-"
#endif

[Setup]
AppId={#AppIdGuid}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Zulueta Agencia de Aduana
VersionInfoVersion={#AppVersion}
VersionInfoDescription=Instalador de {#AppName}
DefaultDirName={localappdata}\Programs\{#DirName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename={#Salida}{#AppVersion}
SetupIconFile=finanzas.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
UsePreviousTasks=yes

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el &Escritorio"; GroupDescription: "Accesos directos:"; Flags: unchecked

[Files]
Source: "..\build\pyi-dist\ControlFinanzas\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "Abrir {#AppName}"; WorkingDir: "{app}"; Flags: nowait postinstall skipifsilent

[Code]
// Cierra SOLO la app de ESTA instalación: procesos cuyo ejecutable es exactamente {app}\ControlFinanzas.exe (comparado por ruta).
procedure CerrarApp();
var
  Codigo: Integer;
  Ruta, Orden: String;
begin
  Ruta := ExpandConstant('{app}\{#AppExe}');
  StringChangeEx(Ruta, '''', '''''', True);
  Orden := '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "Get-Process | Where-Object { $_.Path -eq ''' + Ruta + ''' } | ForEach-Object { & taskkill.exe /F /T /PID $_.Id | Out-Null }"';
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), Orden, '', SW_HIDE, ewWaitUntilTerminated, Codigo);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
#ifdef Prueba
  if CompareText(RemoveBackslash(ExpandConstant('{app}')), ExpandConstant('{localappdata}\Programs\ControlFinanzas')) = 0 then
  begin
    Result := 'Instalador de PRUEBA: se niega a instalarse sobre la instalación real de Control de Finanzas.';
    Exit;
  end;
#endif
  CerrarApp();
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  // No se borra ninguna carpeta de datos: desinstalar solo quita los programas.
  if CurUninstallStep = usUninstall then CerrarApp();
end;
