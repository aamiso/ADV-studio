# Windows process measurements

The Windows measurement scripts sample ADV Studio and its child processes once per second. They record CPU and memory for comparing equivalent workloads.

## Requirements

Windows 10 or 11 and Windows PowerShell 5.1. Use the scripts in `tools/medicion/`. Connect the computer to power, close unrelated workloads and use one Studio instance at a time.

## Validate the measurement tool

From the repository directory, run

```powershell
.\tools\medicion\prueba_medidor.ps1
```

The validation takes about 45 seconds. The historical checklist expects four **PASA** results for application CPU, system CPU, private memory and child-process counting. Investigate any **FALLA** result before interpreting measurements.

## Measure a scenario

Prepare the application manually, then run

```powershell
.\tools\medicion\medir_adv.ps1 -Escenario E0_reposo -Version "python-1.0.0" -Ronda 1
```

The default duration is 60 seconds and the first two seconds are discarded. Use `-Segundos` and `-Descartar` to adjust these values.

| Scenario | Prepare |
| --- | --- |
| E0_reposo | Open Studio without live output or recording |
| E1_previsualizacion | Preview a scene with image, color and camera or video |
| E2_audio | Enable a microphone with steady sound and show the mixer |
| E3_multiview | Open a four-cell Multiview |
| E4_grabacion | Record to a test folder |

Alternate the order of versions across rounds. Close Studio between versions and keep the machine and workload consistent.

## Results

The scripts write per-second CSV files and an accumulated `resultados_medicion.csv` under the results folder. The detail includes system CPU, application CPU normalized per core and per machine, working set, private memory and process count. A CPU value of 100% per core represents one fully occupied core.

Compare the same scenarios across repeated rounds. Large differences between rounds of the same build indicate noisy measurements. For spreadsheet import, use a semicolon delimiter and a period for decimals.

## Reporting

Include the detail CSVs, accumulated summary, validation output, exact build versions and any unusual behavior when reporting a measurement problem. Historical notes marked this script as not yet validated on Windows; run the validation before relying on its results.
