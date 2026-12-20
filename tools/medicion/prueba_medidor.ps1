<#
Prueba del sistema de medición con carga SINTÉTICA conocida (no es una medición de ADV Studio).
Copia PowerShell con el nombre MedidorPrueba.exe, le pide:
  - ocupar 1 núcleo de CPU,
  - reservar y tocar 300 MB de memoria,
  - lanzar un proceso hijo que ocupa otro núcleo.
Luego comprueba que medir_adv.ps1 lo registra como debe.

Ejecutar (en la carpeta de este archivo):
  powershell -ExecutionPolicy Bypass -File .\prueba_medidor.ps1
#>
$ErrorActionPreference = "Stop"
$aqui = $PSScriptRoot
$nucleos = [Environment]::ProcessorCount
$dir = Join-Path ([IO.Path]::GetTempPath()) ("medidor_prueba_" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory -Path $dir | Out-Null
$exe = Join-Path $dir "MedidorPrueba.exe"
Copy-Item -Path (Join-Path $env:WINDIR "System32\WindowsPowerShell\v1.0\powershell.exe") -Destination $exe

@'
param([int]$Segundos = 55)
$bloque = New-Object byte[] 314572800          # 300 MB
for ($k = 0; $k -lt $bloque.Length; $k += 4096) { $bloque[$k] = 1 }   # tocar las páginas para que cuenten
$hijo = Start-Process -FilePath powershell.exe -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $PSScriptRoot 'quemador_hijo.ps1')) -PassThru -WindowStyle Hidden
$fin = (Get-Date).AddSeconds($Segundos)
$x = 0
while ((Get-Date) -lt $fin) { for ($i = 0; $i -lt 20000; $i++) { $x += $i } }
'@ | Set-Content -Path (Join-Path $dir "quemador.ps1") -Encoding ASCII

@'
$fin = (Get-Date).AddSeconds(50)
$x = 0
while ((Get-Date) -lt $fin) { for ($i = 0; $i -lt 20000; $i++) { $x += $i } }
'@ | Set-Content -Path (Join-Path $dir "quemador_hijo.ps1") -Encoding ASCII

$resultados = New-Object System.Collections.Generic.List[string]
function Check($nombre, [bool]$ok, $detalle) {
    $estado = if ($ok) { "PASA" } else { "FALLA" }
    $resultados.Add("$estado  $nombre  ($detalle)")
}

$carga = $null
try {
    $carga = Start-Process -FilePath $exe -ArgumentList @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', (Join-Path $dir 'quemador.ps1')) -PassThru
    Start-Sleep -Seconds 8   # que reserve la memoria y lance el hijo
    $salidaDir = Join-Path $dir "resultados"
    $r = & (Join-Path $aqui "medir_adv.ps1") -Escenario E0_reposo -Version "prueba-sintetica" -Ronda 1 -Segundos 30 -Descartar 3 -Proceso "MedidorPrueba" -Salida $salidaDir
    $csv = Join-Path $salidaDir "medicion_E0_reposo_prueba-sintetica_ronda1.csv"

    $cpuEsperado = 2 * 100          # dos hilos ocupados (padre + hijo)
    $cpuApp = [double]::Parse($r.cpu_app_nucleos_media, [Globalization.CultureInfo]::InvariantCulture)
    Check "CPU del programa con 2 hilos ocupados (padre + hijo)" ($cpuApp -ge 170 -and $cpuApp -le 230) "medido $cpuApp, esperado ~200 (100 = 1 núcleo)"
    $cpuSis = [double]::Parse($r.cpu_sistema_media, [Globalization.CultureInfo]::InvariantCulture)
    $sisEsperado = $cpuEsperado / $nucleos
    Check "CPU del equipo" ([math]::Abs($cpuSis - $sisEsperado) -le 12) "medido $cpuSis%, esperado ~$([math]::Round($sisEsperado,1))% con $nucleos núcleos"
    $ramPriv = [double]::Parse($r.ram_privada_max_mb, [Globalization.CultureInfo]::InvariantCulture)
    Check "RAM privada incluye los 300 MB reservados" ($ramPriv -ge 330) "máximo $ramPriv MB"
    Check "Cuenta el proceso hijo" ([int]$r.procesos_max -eq 2) "procesos máximos $($r.procesos_max), esperado 2"
    Check "Muestras útiles = 30" ([int]$r.muestras_usadas -eq 30) "muestras $($r.muestras_usadas)"
    $lineas = @(Get-Content -Path $csv -Encoding UTF8).Count
    $usadasCsv = @(Import-Csv -Path $csv -Delimiter ";" -Encoding UTF8 | Where-Object { $_.usada -eq "1" }).Count
    Check "CSV detallado: cabecera + 33 filas, 30 marcadas como usadas" (($lineas -eq 34) -and ($usadasCsv -eq 30)) "líneas $lineas, usadas $usadasCsv"
    Check "Decimales con punto en el CSV" ((Get-Content -Path $csv -Encoding UTF8 | Select-Object -Skip 1 -First 1) -match '\d\.\d') "primera fila de datos"
}
catch {
    $resultados.Add("FALLA  La prueba se detuvo: $($_.Exception.Message)")
}
finally {
    if ($carga -and -not $carga.HasExited) { Stop-Process -Id $carga.Id -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 1
    Remove-Item -Path $dir -Recurse -Force -ErrorAction SilentlyContinue
}

Write-Output "Prueba con carga SINTÉTICA (no mide ADV Studio). Núcleos: $nucleos"
$resultados | ForEach-Object { Write-Output $_ }
if ($resultados | Where-Object { $_ -like "FALLA*" }) { exit 1 } else { exit 0 }
