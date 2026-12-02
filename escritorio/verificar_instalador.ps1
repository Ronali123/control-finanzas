<#
.SYNOPSIS
  Verifica el instalador SOLO con la variante de PRUEBA (/DPrueba=1): otro AppId y carpeta. Nunca toca la instalación real.
  Instala en silencio en una carpeta temporal, abre la app contra un servidor local, comprueba ventana, falta de consola y
  una sola instancia, y desinstala. Requiere haber compilado antes:  .\escritorio\build.ps1 -Prueba
#>
$ErrorActionPreference = 'Stop'
$raiz = Split-Path -Parent $PSScriptRoot
$version = (Get-Content (Join-Path $PSScriptRoot 'version.txt') -Raw).Trim()
$setup = Join-Path $raiz "dist\ControlFinanzas-Prueba-Setup-$version.exe"
if (-not (Test-Path $setup)) { throw "Falta $setup (compílalo con escritorio\build.ps1 -Prueba)." }
$fallos = @()
function Ok($c, $m) { if ($c) { Write-Host "  OK  $m" -ForegroundColor Green } else { Write-Host "  FALLA  $m" -ForegroundColor Red; $script:fallos += $m } }

$real = Join-Path $env:LOCALAPPDATA 'Programs\ControlFinanzas'
$antesReal = Test-Path $real
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('cf-prueba-' + [guid]::NewGuid().ToString('N').Substring(0, 8))
$app = Join-Path $tmp 'app'; $datos = Join-Path $tmp 'datos'; $web = Join-Path $tmp 'web'
New-Item -ItemType Directory -Force $app, $datos, $web | Out-Null
Set-Content (Join-Path $web 'index.html') '<!doctype html><html><head><title>Servidor de prueba</title></head><body><h1>Control de Finanzas (prueba)</h1></body></html>' -Encoding UTF8
$puerto = 8765 + (Get-Random -Maximum 200)

Write-Host "Servidor local en el puerto $puerto"
$registro = Join-Path $tmp 'peticiones.log'
$codigo = @"
import http.server, socketserver, os
os.chdir(r'$web')
class H(http.server.SimpleHTTPRequestHandler):
    def log_message(self, formato, *args):
        with open(r'$registro', 'a') as f:
            f.write(formato % args + chr(10))
socketserver.TCPServer(('127.0.0.1', $puerto), H).serve_forever()
"@
$scriptServidor = Join-Path $tmp 'servidor.py'
Set-Content $scriptServidor $codigo -Encoding UTF8
$servidor = Start-Process python -ArgumentList @($scriptServidor) -PassThru -WindowStyle Hidden
Start-Sleep 2
try {
  Write-Host 'Instalando (variante de prueba, en silencio)'
  $p = Start-Process $setup -ArgumentList @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', "/DIR=$app") -Wait -PassThru
  $exe = Join-Path $app 'ControlFinanzas.exe'
  Ok ($p.ExitCode -eq 0 -and (Test-Path $exe)) 'el instalador terminó bien y dejó ControlFinanzas.exe'
  Ok (Test-Path (Join-Path $app 'unins000.exe')) 'hay desinstalador'

  # subsistema GUI (2) = sin consola
  $b = [IO.File]::ReadAllBytes($exe); $pe = [BitConverter]::ToInt32($b, 0x3C); $sub = [BitConverter]::ToUInt16($b, $pe + 24 + 68)
  Ok ($sub -eq 2) "el ejecutable es de ventana (subsistema $sub; 2 = sin consola)"

  $env:FINANZAS_URL = "http://127.0.0.1:$puerto/"; $env:FINANZAS_DATA = $datos
  Write-Host 'Abriendo la app contra el servidor local'
  $a1 = Start-Process $exe -PassThru
  Start-Sleep 10
  $a1.Refresh()
  Ok (-not $a1.HasExited) 'la app sigue abierta'
  Ok ($a1.MainWindowTitle -eq 'Control de Finanzas') "la ventana se titula «$($a1.MainWindowTitle)»"
  $consola = Get-CimInstance Win32_Process | Where-Object { $_.ParentProcessId -eq $a1.Id -and $_.Name -eq 'conhost.exe' }
  Ok (-not $consola) 'no abrió ventana de consola'
  Ok ((Test-Path $registro) -and ((Get-Content $registro -Raw) -match 'GET / ')) 'la ventana pidió la dirección configurada (FINANZAS_URL)'
  Ok (Test-Path (Join-Path $datos 'escritorio.log')) 'el registro y el perfil quedan en la carpeta de datos temporal'

  Write-Host 'Segunda apertura (debe reutilizar la instancia)'
  $a2 = Start-Process $exe -PassThru
  Start-Sleep 5
  $a2.Refresh()
  Ok $a2.HasExited 'la segunda instancia se cerró sola'
  $vivas = @(Get-Process ControlFinanzas -ErrorAction SilentlyContinue | Where-Object { $_.Path -eq $exe })
  Ok ($vivas.Count -eq 1) "una sola instancia en ejecución ($($vivas.Count))"
  Stop-Process -Id $a1.Id -Force -ErrorAction SilentlyContinue
  Get-Process msedgewebview2 -ErrorAction SilentlyContinue | Where-Object { $_.Path -and $_.CommandLine -like "*$datos*" } | Stop-Process -Force -ErrorAction SilentlyContinue
  Start-Sleep 2

  Write-Host 'Desinstalando la variante de prueba'
  $u = Start-Process (Join-Path $app 'unins000.exe') -ArgumentList @('/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART') -Wait -PassThru
  Start-Sleep 3
  Ok (-not (Test-Path $exe)) 'el desinstalador quitó el programa'
  Ok (Test-Path $datos) 'el desinstalador NO borró la carpeta de datos'
  Ok ((Test-Path $real) -eq $antesReal) 'la instalación real del usuario no cambió'
}
finally {
  Remove-Item Env:FINANZAS_URL, Env:FINANZAS_DATA -ErrorAction SilentlyContinue
  Stop-Process -Id $servidor.Id -Force -ErrorAction SilentlyContinue
  Start-Sleep 1
  Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
if ($fallos.Count) { Write-Host "`n$($fallos.Count) fallo(s)" -ForegroundColor Red; exit 1 }
Write-Host "`nTodo bien." -ForegroundColor Green
