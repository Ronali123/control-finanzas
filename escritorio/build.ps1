<#
.SYNOPSIS
  Compila Control de Finanzas para Windows: venv propio -> ícono -> PyInstaller -> Inno Setup. Deja dist\ControlFinanzas-Setup-<versión>.exe

.PARAMETER SinInstalador
  Solo genera la carpeta ejecutable (build\pyi-dist\ControlFinanzas), sin Inno Setup.
.PARAMETER Prueba
  Compila la variante de PRUEBA del instalador (otro AppId y carpeta): dist\ControlFinanzas-Prueba-Setup-<versión>.exe
  Ejemplos:  .\escritorio\build.ps1            .\escritorio\build.ps1 -Prueba
#>
param([switch]$SinInstalador, [switch]$Prueba)
$ErrorActionPreference = 'Stop'
$aqui = $PSScriptRoot
$raiz = Split-Path -Parent $aqui
Set-Location $raiz
function Paso($t) { Write-Host "`n=== $t ===" -ForegroundColor Cyan }

Paso 'Entorno propio (escritorio\.venv)'
$venv = Join-Path $aqui '.venv'
$py = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $py)) { if (Get-Command py -ErrorAction SilentlyContinue) { & py -3 -m venv $venv } else { & python -m venv $venv }; if ($LASTEXITCODE -ne 0) { throw 'No se pudo crear el entorno virtual.' } }
& $py -m pip install --quiet --disable-pip-version-check -r (Join-Path $aqui 'requirements-escritorio.txt')
if ($LASTEXITCODE -ne 0) { throw 'No se pudieron instalar las dependencias del escritorio.' }

Paso 'Ícono (desde app\static\img\icono.svg)'
& python -c "import playwright" 2>$null
if ($LASTEXITCODE -eq 0) { & python (Join-Path $raiz 'scripts\generar_iconos.py') } else { Write-Host 'Sin Playwright: se usa el icono-512.png ya generado.' -ForegroundColor Yellow }
& $py (Join-Path $aqui 'hacer_icono.py')
if ($LASTEXITCODE -ne 0) { throw 'No se pudo generar finanzas.ico.' }

$version = (Get-Content (Join-Path $aqui 'version.txt') -Raw).Trim()
Write-Host "Versión: $version"

Paso 'PyInstaller (carpeta, sin consola)'
$carpetaCompilacion = [IO.Path]::GetFullPath((Join-Path $raiz 'build\pyi-dist'))
Get-Process ControlFinanzas -ErrorAction SilentlyContinue | Where-Object { $_.Path -and ([IO.Path]::GetFullPath($_.Path) -like ($carpetaCompilacion + '*')) } | Stop-Process -Force
if (Test-Path 'build\pyi-dist') { Remove-Item 'build\pyi-dist' -Recurse -Force }
& $py -m PyInstaller (Join-Path $aqui 'finanzas.spec') --noconfirm --distpath build\pyi-dist --workpath build\pyi-work
if ($LASTEXITCODE -ne 0) { throw 'PyInstaller falló.' }
if ($SinInstalador) { Write-Host "`nListo (sin instalador): build\pyi-dist\ControlFinanzas\ControlFinanzas.exe"; exit 0 }

Paso 'Inno Setup'
$candidatos = @((Get-Command iscc -ErrorAction SilentlyContinue).Source, "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe", "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe") | Where-Object { $_ -and (Test-Path $_) }
$candidatos = @($candidatos)
if (-not $candidatos) { Write-Host 'No encuentro Inno Setup (winget install --id JRSoftware.InnoSetup -e --scope user).' -ForegroundColor Yellow; exit 3 }
New-Item -ItemType Directory -Force dist | Out-Null
$opciones = @("/DAppVersion=$version")
if ($Prueba) { $opciones += '/DPrueba=1' }
& $candidatos[0] @opciones (Join-Path $aqui 'finanzas.iss')
if ($LASTEXITCODE -ne 0) { throw 'Inno Setup falló.' }
$nombre = if ($Prueba) { "ControlFinanzas-Prueba-Setup-$version.exe" } else { "ControlFinanzas-Setup-$version.exe" }
$setup = Get-Item "dist\$nombre"
Write-Host ("`nListo: {0}  ({1:N1} MB)" -f $setup.FullName, ($setup.Length / 1MB)) -ForegroundColor Green
