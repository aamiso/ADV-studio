# Development guide

## Requirements

The supported build target is Windows x64. The Windows workflows use Python 3.12. The Python application depends on PySide6, pylibobs and optional speech components listed in [requirements.txt](../requirements.txt). A separate OBS installation is not required.

## Run from source

From a checkout of the repository, create and activate a virtual environment in PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python main.py
```

To open the development launcher, run `python launcher.py`. Device capture and Windows-specific functionality require a suitable Windows environment.

## Tests

```powershell
python -m unittest discover -s tests -v
```

The Windows build workflow also runs an offscreen interface smoke test. Some tests exercise pure Python logic and can run without the full desktop dependencies.

## Project structure

- `main.py` owns the main window and connects interface actions to the engine.
- `engine.py` coordinates libobs initialization and the mixins in `core/`.
- `core/` contains scene, source, mixer, output, text, speech and related logic.
- `config.py` loads and saves user settings and inputs.
- `launcher.py` opens Studio and presents launcher options.
- `native/adv_core/` contains the optional PyO3 extension.
- `installer/` contains the Inno Setup definition.
- `.github/workflows/` contains the build and release workflows.

## Windows builds

The [Armar programa (.exe)](../.github/workflows/build-exe.yml) workflow runs tests, packages Studio and the launcher with PyInstaller, and creates the installer. Run it from the Actions tab or use the configured push triggers. The installer is uploaded as the `ADV-Studio-Instalador` artifact.

The [release workflow](../.github/workflows/publicar-release.yml) builds `ADV-Studio-Setup.exe` and `ADV-Launcher-windows.zip`. It can run when a release is published or when the version in `version.py` changes on `main`. A version change on `main` can publish a release automatically.

## Optional Rust extension

The [ADV Core README](../native/adv_core/README.md) describes the Python extension. The [Rust build workflow](../.github/workflows/build-rust-core.yml) builds a Windows wheel. The Python implementation remains available when the extension is absent.

## Performance measurements

See [CSV measurements](MEDICION_RENDIMIENTO.md) and [Windows process measurements](MEDICION_WINDOWS.md) for the available tools and their limitations. Use equivalent workloads when comparing versions.

## Contributing

Open an [issue](https://github.com/aamiso/ADV-studio/issues) to describe a bug or proposed improvement. For a change, include the affected behavior, relevant tests and any Windows-specific validation. Keep documentation aligned with the implementation and identify experimental branch results clearly.

## Publish a release

The release workflow builds the Windows installer and portable archive and attaches them to the release.

For an automatic release, update `VERSION` in `version.py` and push the change to `main`. The workflow uses the version to create a tag such as `v1.1.0`.

For a manual release, open **Releases → Draft a new release**, create a version tag such as `v1.1.0`, and publish it. The release workflow builds the assets for that tag.

Monitor the workflow in **Actions** and confirm that the release contains both `ADV-Studio-Setup.exe` and `ADV-Launcher-windows.zip`. The build can take several minutes.
