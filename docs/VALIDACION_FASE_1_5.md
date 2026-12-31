# Windows hybrid executable validation

This checklist applies to the historical `hibrido/adv-studio` build. It checks packaging, the optional Rust extension and the Python fallback.

## Obtain the build

In the repository's **Actions** tab, open **Armar hibrido (Python + Rust)**. Select a successful run for the hybrid branch and download the `ADV-Transmiter-Studio-hibrido-windows` artifact. Extract the whole archive into a test folder. Keep the executable with its bundled files.

## Check the extension

1. Locate the `adv_core...pyd` file in the extracted application folder.
2. Open `ADV-Transmiter-Studio.exe` and check the main window.
3. Close the application and inspect `log.txt` beside the executable.
4. The expected message in this phase was `adv_core 0.1.0 cargado: grid_shape usa Rust`. A message that the extension is absent indicates the Python fallback.

## Check the fallback

Close Studio, temporarily move the `.pyd` file outside the application folder and open Studio again. Confirm that the interface opens and the log reports the Python fallback. Close Studio and return the file to its original location.

## Functional checklist

- Create and select a scene; add an image and check Preview.
- Use Cut and Fade to send the scene to Program.
- Adjust a mixer channel and mute it.
- Open Multiview and check the selected 2, 4, 6 or 8 cell layout.
- Record briefly, stop and confirm an MP4 appears in the recording folder.
- Open Settings and keyboard shortcuts.

If validation fails, include the build version, failed step, screenshot and relevant log messages in an issue. Remove stream keys and personal information before sharing logs.
