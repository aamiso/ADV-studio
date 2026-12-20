<#
Mide CPU y memoria de ADV Studio cada segundo, incluidos sus procesos hijos
(por ejemplo obs-ffmpeg-mux.exe, que hace la grabación y la transmisión).
Solo mide: no cambia nada en ADV Studio.

Ejemplo (en la carpeta donde está este archivo):
  powershell -ExecutionPolicy Bypass -File .\medir_adv.ps1 -Escenario E0_reposo -Version "python-1.0.0" -Ronda 1
#>
param(
    [Parameter(Mandatory)][ValidateSet("E0_reposo", "E1_previsualizacion", "E2_audio", "E3_multiview", "E4_grabacion")]
    [string]$Escenario,
    [Parameter(Mandatory)][string]$Version,
    [Parameter(Mandatory)][ValidateRange(1, 99)][int]$Ronda,
    [ValidateRange(10, 3600)][int]$Segundos = 60,
    [ValidateRange(0, 30)][int]$Descartar = 2,
    [string]$Proceso = "ADV-Transmiter-Studio",
    [string]$Salida = (Join-Path $PSScriptRoot "resultados")
)

$ErrorActionPreference = "Stop"
$inv = [System.Globalization.CultureInfo]::InvariantCulture
$nucleos = [Environment]::ProcessorCount

# Tiempos del sistema completo (no depende del idioma de Windows).
if (-not ("MedicionSistema" -as [type])) {
    Add-Type -TypeDefinition @"
using System.Runtime.InteropServices;
public static class MedicionSistema {
    [DllImport("kernel32.dll")]
    public static extern bool GetSystemTimes(out ulong idle, out ulong kernel, out ulong user);
}
"@
}

function Get-TiemposSistema {
    [uint64]$idle = 0; [uint64]$kernel = 0; [uint64]$user = 0
    if (-not [MedicionSistema]::GetSystemTimes([ref]$idle, [ref]$kernel, [ref]$user)) { throw "GetSystemTimes falló." }
    # El tiempo de kernel incluye el de inactividad, así que el total es kernel + user.
    [pscustomobject]@{ Idle = $idle; Total = $kernel + $user }
}

function Get-IdsDelArbol([int]$raiz) {
    $ids = [System.Collections.Generic.HashSet[int]]::new()
    [void]$ids.Add($raiz)
    # conhost.exe es la consola de Windows, no parte del programa: se excluye.
    $todos = @(Get-CimInstance Win32_Process | Where-Object { $_.Name -ne 'conhost.exe' } | Select-Object ProcessId, ParentProcessId)
    do {
        $cambio = $false
        foreach ($p in $todos) {
            if ($ids.Contains([int]$p.ParentProcessId) -and -not $ids.Contains([int]$p.ProcessId)) {
                [void]$ids.Add([int]$p.ProcessId); $cambio = $true
            }
        }
    } while ($cambio)
    return , $ids
}

# Procesos del programa y sus hijos. El CPU de cada hijo se cuenta solo desde que lo vemos,
# para no sumar de golpe todo lo que gastó antes.
$previoCpu = @{}
function Get-Muestra($ids) {
    $cpu = 0.0; $ws = 0.0; $priv = 0.0; $vivos = 0
    foreach ($id in @($ids)) {
        $p = Get-Process -Id $id -ErrorAction SilentlyContinue
        if (-not $p) { [void]$previoCpu.Remove($id); continue }
        $t = $p.TotalProcessorTime.TotalSeconds
        if ($previoCpu.ContainsKey($id)) { $cpu += $t - $previoCpu[$id] }
        $previoCpu[$id] = $t
        $ws += $p.WorkingSet64; $priv += $p.PrivateMemorySize64; $vivos++
    }
    [pscustomobject]@{ CpuSeg = $cpu; WsBytes = $ws; PrivBytes = $priv; Procesos = $vivos }
}

# Confirmar que hay una sola copia del programa.
$procs = @(Get-Process -Name $Proceso -ErrorAction SilentlyContinue)
if ($procs.Count -eq 0) { throw "No encuentro el proceso '$Proceso'. Abre ADV Studio primero." }
if ($procs.Count -gt 1) {
    throw "Hay $($procs.Count) copias abiertas (PID: $($procs.Id -join ', ')). Cierra todas menos una."
}
$app = $procs[0]
Write-Host "Midiendo PID $($app.Id): $($app.Path)"

$bateria = @(Get-CimInstance Win32_Battery -ErrorAction SilentlyContinue)
if ($bateria | Where-Object { $_.BatteryStatus -eq 1 }) {
    Write-Warning "La computadora funciona con batería. Conecta el cargador para que los resultados sean comparables."
}

# Las primeras muestras se descartan para no medir el arranque de la medición.
$total = $Segundos + $Descartar
$filas = New-Object System.Collections.Generic.List[object]
$reloj = [System.Diagnostics.Stopwatch]::StartNew()
$sistemaPrev = Get-TiemposSistema
$muestraPrev = $null
$tPrev = 0.0

$ids = Get-IdsDelArbol $app.Id
$muestraPrev = Get-Muestra $ids
for ($s = 1; $s -le $total; $s++) {
    # Espera hasta el segundo s exacto: así el error no se acumula.
    $resta = ($s * 1000.0) - $reloj.Elapsed.TotalMilliseconds
    if ($resta -gt 0) { Start-Sleep -Milliseconds $resta }

    # El árbol de procesos se recalcula cada 5 s: consultarlo cada segundo gastaría CPU que contaría como consumo.
    if ($s % 5 -eq 1) { $ids = Get-IdsDelArbol $app.Id }
    if (-not (Get-Process -Id $app.Id -ErrorAction SilentlyContinue)) {
        Write-Warning "El programa se cerró en el segundo $s. Los resultados son parciales."
        break
    }
    $t = $reloj.Elapsed.TotalSeconds
    $dt = $t - $tPrev
    $tPrev = $t

    $sistema = Get-TiemposSistema
    $dTotal = [double]($sistema.Total - $sistemaPrev.Total)
    $dIdle = [double]($sistema.Idle - $sistemaPrev.Idle)
    $sistemaPrev = $sistema
    $cpuSistema = if ($dTotal -gt 0) { ($dTotal - $dIdle) / $dTotal * 100 } else { 0 }

    $m = Get-Muestra $ids
    $cpuNucleos = $m.CpuSeg / $dt * 100          # 100 = un núcleo completo
    $filas.Add([pscustomobject]@{
        segundo = $s
        usada = ($s -gt $Descartar)
        cpu_sistema_pct = $cpuSistema
        cpu_app_nucleos_pct = $cpuNucleos
        cpu_app_equipo_pct = $cpuNucleos / $nucleos
        ram_ws_mb = $m.WsBytes / 1MB
        ram_privada_mb = $m.PrivBytes / 1MB
        procesos = $m.Procesos
    })
    if ($s % 10 -eq 0) { Write-Host "  $s de $total s" }
}

$usadas = @($filas | Select-Object -Skip $Descartar)
if ($usadas.Count -lt 5) { throw "Muy pocas muestras útiles ($($usadas.Count))." }

function Fmt([double]$x, [int]$d = 1) { $x.ToString("F$d", $inv) }
function Med($campo) { [double](($usadas | Measure-Object -Property $campo -Average).Average) }
function Max($campo) { [double](($usadas | Measure-Object -Property $campo -Maximum).Maximum) }

# Archivo detallado: una fila por segundo, ";" como separador y punto decimal.
New-Item -ItemType Directory -Force -Path $Salida | Out-Null
$etiqueta = ($Version -replace '[^A-Za-z0-9._-]', '_')
$detalle = Join-Path $Salida "medicion_$($Escenario)_$($etiqueta)_ronda$Ronda.csv"
$lineas = @("segundo;cpu_sistema_pct;cpu_app_nucleos_pct;cpu_app_equipo_pct;ram_ws_mb;ram_privada_mb;procesos;usada")
foreach ($f in $filas) {
    $lineas += "$($f.segundo);$(Fmt $f.cpu_sistema_pct);$(Fmt $f.cpu_app_nucleos_pct);$(Fmt $f.cpu_app_equipo_pct);$(Fmt $f.ram_ws_mb);$(Fmt $f.ram_privada_mb);$($f.procesos);$([int]$f.usada)"
}
[IO.File]::WriteAllLines($detalle, [string[]]$lineas, [Text.UTF8Encoding]::new($false))

# Resumen comparable: una fila por corrida en resultados_medicion.csv.
$resumen = [pscustomobject]@{
    fecha = (Get-Date).ToString("yyyy-MM-dd HH:mm", $inv)
    version = $Version
    escenario = $Escenario
    ronda = $Ronda
    muestras_usadas = $usadas.Count
    nucleos = $nucleos
    cpu_sistema_media = Fmt (Med cpu_sistema_pct)
    cpu_app_nucleos_media = Fmt (Med cpu_app_nucleos_pct)
    cpu_app_nucleos_max = Fmt (Max cpu_app_nucleos_pct)
    ram_ws_media_mb = Fmt (Med ram_ws_mb) 0
    ram_ws_max_mb = Fmt (Max ram_ws_mb) 0
    ram_privada_media_mb = Fmt (Med ram_privada_mb) 0
    ram_privada_max_mb = Fmt (Max ram_privada_mb) 0
    procesos_max = [int](Max procesos)
}
$acumulado = Join-Path $Salida "resultados_medicion.csv"
$cabecera = "fecha;version;escenario;ronda;muestras_usadas;nucleos;cpu_sistema_media;cpu_app_nucleos_media;cpu_app_nucleos_max;ram_ws_media_mb;ram_ws_max_mb;ram_privada_media_mb;ram_privada_max_mb;procesos_max"
$fila = "$($resumen.fecha);$($resumen.version);$($resumen.escenario);$($resumen.ronda);$($resumen.muestras_usadas);$($resumen.nucleos);$($resumen.cpu_sistema_media);$($resumen.cpu_app_nucleos_media);$($resumen.cpu_app_nucleos_max);$($resumen.ram_ws_media_mb);$($resumen.ram_ws_max_mb);$($resumen.ram_privada_media_mb);$($resumen.ram_privada_max_mb);$($resumen.procesos_max)"
if (-not (Test-Path $acumulado)) { [IO.File]::WriteAllLines($acumulado, [string[]]@($cabecera), [Text.UTF8Encoding]::new($false)) }
[IO.File]::AppendAllText($acumulado, $fila + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))

Write-Host "Listo: $($resumen.escenario) ronda $($resumen.ronda) de '$($resumen.version)'"
Write-Host "  CPU del equipo (media): $($resumen.cpu_sistema_media)%"
Write-Host "  CPU del programa, 100 = un núcleo (media / máx): $($resumen.cpu_app_nucleos_media) / $($resumen.cpu_app_nucleos_max)"
Write-Host "  RAM working set (media / máx): $($resumen.ram_ws_media_mb) / $($resumen.ram_ws_max_mb) MB"
Write-Host "  RAM privada (media / máx): $($resumen.ram_privada_media_mb) / $($resumen.ram_privada_max_mb) MB"
Write-Host "  Procesos máximos (programa + hijos): $($resumen.procesos_max)"
Write-Host "Detalle: $detalle"
Write-Host "Resumen acumulado: $acumulado"
return $resumen
