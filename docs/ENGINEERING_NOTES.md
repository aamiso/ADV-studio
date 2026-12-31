# Engineering notes

These documents record development experiments and measurements. Many refer to the separate `rediseno/adv-studio` or `hibrido/adv-studio` branches. Results describe the environments and revisions tested at the time. The application on `main` uses Python and PySide6 with libobs.

## Architecture experiments

- [Native interface design](../REDISENO_PREMIUM_NATIVE_UI.md)
- [Slint and Rust migration](MIGRACION_SLINT_RUST.md)
- [Slint stabilization and validation](ESTABILIZACION_SLINT.md)
- [Scenes and inputs](ETAPA_3A_ESCENAS_INPUTS.md)
- [Audio mixer](ETAPA_3C_MEZCLADOR.md)
- [Outputs and configuration](ETAPA_4A_SALIDAS.md)
- [Python and Rust integration baseline](FASE_0_1_HIBRIDO.md)
- [Windows hybrid executable validation](VALIDACION_FASE_1_5.md)

## Performance

- [Performance investigation](AUDITORIA_RENDIMIENTO.md)
- [In-app CSV measurements](MEDICION_RENDIMIENTO.md)
- [Windows process measurements](MEDICION_WINDOWS.md)

Historical measurements on shared CI machines do not establish performance on a physical workstation. Compare equivalent workloads on the target hardware before drawing conclusions.
