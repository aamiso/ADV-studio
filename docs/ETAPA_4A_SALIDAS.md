# Stage 4A — Outputs and configuration

This historical Slint and Rust experiment describes recording, streaming, configuration and keyboard shortcuts.

## Output behavior

The Python implementation shares an x264 video encoder between recording and streaming, with AAC audio encoders per selected mix. Recording produces timestamped MP4 files. RTMP uses a server and stream key, while SRT and RIST use a destination address. The documented reconnect policy was 20 attempts at 10-second intervals.

## Implementation

`obs-ffi/outputs.rs` wraps encoders, services and outputs. `adv-core/outputs.rs` implements output rules and `adv-core/config.rs` reads and writes the Python-compatible JSON format. The engine starts and stops outputs and reports dropped frames, congestion and reconnection.

The experimental app stores settings in `%APPDATA%\ADV-Studio-Slint\config.json` and can import Python settings if its own file is absent. Its UI includes recording and streaming controls, timers and settings for folders, destinations, bitrates, resolution and audio mixes.

libobs looked for `obs-ffmpeg-mux.exe` beside the application executable, so packaging needed to include it there.

## Recorded validation

Windows CI ran 36 rules and configuration tests. A libobs integration test recorded five seconds of generated video and tone into an MP4 containing H.264 and AAC tracks. Tests covered repeated recording, output error handling and shutdown. UI self-tests verified that recording created a file and streaming without a key displayed an error.

Idle memory was 61 MB for Slint versus 148–189 MB for Python in two rounds. CPU measurements varied too much to establish a difference.

## Open items at this stage

A real streaming destination, physical camera capture and long sessions were not validated. The CI self-test did not exercise saving through the live UI. Recording finalization could block the window for up to 10 seconds. Resolution and frame-rate changes required a restart.

The experiment supported the default shortcuts and imported shortcut overrides. Text fields retained their own keystrokes. Several presentation tools and the shortcut editor remained outside this stage.
