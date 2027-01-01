# User guide

This guide covers the Windows desktop application. The interface currently uses Spanish labels. English translations appear alongside the labels below.

## Install and open

Download `ADV-Studio-Setup.exe` from the [latest release](https://github.com/aamiso/ADV-studio/releases/latest). The installer installs for the current user. Open **ADV Studio** from the Start menu or the desktop shortcut if you selected it.

For a portable installation, extract the entire `ADV-Launcher-windows.zip` archive and run `ADV-Launcher.exe`. Keep the launcher and its `apps` folder together.

## Find your way around

The selector at the top center switches between three screens: **Biblia** (Bible), **Producción** (Production) and **Audio**. The round buttons beside **Grabar** (Record) open **Herramientas** (Tools: presets, shortcuts and remote control) and **Configuración** (Settings).

Red always marks what is on air, in the video frames, the scene list and the overlays; white marks the preview. Use the **+** button above the scene list to add a scene.

## Prepare a production

1. Select **Agregar input** (Add input). Choose a camera, capture device, screen, image, video, text, microphone or desktop audio source as appropriate.
2. Give the input a recognizable name and configure its device or file when prompted.
3. Create a scene and add video inputs to it. Use the scene's layer controls to change order, visibility, size and position. An input can be used in more than one scene.
4. Select a scene to inspect it in **Vista previa** (Preview).
5. Use **Corte** (Cut) or **Fundido** (Fade) to send it to **En vivo** (Program). Program is the live output.

Right-click scene or input entries to find contextual actions such as renaming, duplicating, configuring or removing them. Removing an input from a scene leaves the source available for other scenes.

## Mix audio

Use the mixer to adjust each channel and the master level. **Mute** silences a channel, **Solo** isolates selected channels and **Mono** combines the stereo signal. The M, A and B controls route channels to the corresponding mixes. Use the input's filter controls to add, reorder or adjust filters.

Check meters with the actual microphones and playback devices before going live. A video source can have its audio removed from the mixer while its video remains available.

## Record

1. Open **Configuración** (Settings) and choose the recording folder under **Grabación** (Recording).
2. Choose the audio mix and output settings you need.
3. Select **Grabar** (Record) to start. Select it again to stop and allow the file to finish writing.

Recordings use MP4. The default folder is `Videos/Cultos` in the user's home folder unless changed in settings.

## Stream

1. Open **Configuración** and select **Transmisión** (Streaming).
2. Choose the destination and enter the server address and stream key when required. SRT uses a destination address.
3. Review video resolution, frame rate, bitrate and the selected audio mix.
4. Select **Transmitir** (Stream). Monitor the status and stop the stream when finished.

Resolution and frame-rate changes take effect after restarting Studio. Test with your destination before an event. Keep stream keys private when sharing screenshots or logs.

## Titles, passages and subtitles

Open **Herramientas** (Tools) to access presentation tools.

- **Titles** — Enter and style text, then show or hide it on Program. Save frequently used titles where supported.
- **Bible** — Load a compatible JSON or text file, or a supported complete BibleAquifer ZIP. Search for a reference, navigate chapters or verses, and show or hide the passage on Program. Bible text is not bundled with Studio. Use a file you have permission to display.
- **Subtitles** — Load an SRT file and start playback to display timed cues. Stop subtitles when finished.
- **Voice detection** — The voice tool uses a local Vosk speech model. The Spanish model is downloaded only when requested. Configure the microphone and sensitivity in the voice settings.

A simple text Bible file uses one verse per line, with a book name and reference followed by the text. JSON files can contain book, chapter, verse and text fields. The supported BibleAquifer ZIP must contain all 66 book files.

## Monitoring and shortcuts

Open **Multiview** to watch several views at once. **Salida limpia** (Clean output) opens a program output window. Use **Atajos de teclado** (Keyboard shortcuts) to review or customize shortcuts.

| Default key | Action |
| --- | --- |
| Enter | Cut |
| Space | Transition |
| Ctrl+R | Start or stop recording |
| Ctrl+M | Open Multiview |
| Ctrl+L | Show or hide title |
| Ctrl+B | Show or hide Bible passage |
| Ctrl+U | Start or stop subtitles |

## Common issues

- **Camera is missing:** Confirm the device is connected and available to Windows. Check the input's device selection.
- **No audio:** Check the selected device, channel mute and volume, mix routing and Windows input level.
- **Stream does not start:** Check the destination, required stream key and network connection. Review the status shown in Studio.
- **Recording is missing:** Check the configured folder and make sure recording was stopped normally.
- **Studio fails to open:** Look for `log.txt` beside the Studio executable. The launcher also provides access to logs where available.

For help, open a [GitHub issue](https://github.com/aamiso/ADV-studio/issues) with the Studio version, Windows version, steps to reproduce and relevant log messages. Remove stream keys and private details before sharing logs.
