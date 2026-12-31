# Stage 3C — Audio mixer

This historical Slint and Rust experiment ports the mixer behavior from `audio.py`, `core/mixer.py`, `core/sources.py` and the Python dialogs.

## Mixer behavior

Each input has a volume and the mixer has a master level. Effective gain is zero when muted and otherwise equals channel volume multiplied by master volume. Controls include mute, solo, mono and monitoring. The app uses Master, A and B mixes on libobs tracks 1, 2 and 3.

Source and final-mix audio callbacks measure peaks in dB with a -100 dB floor. Video inputs can have audio removed from or restored to the mixer without removing their video. Filters retain their type, name, enabled state and settings.

## Implementation

`obs-ffi` wraps volume, mute, mono, routing, monitoring, filters and level taps. `adv-core/mixer.rs` contains tested rules for gain, routing and meter behavior. The engine saves and restores audio state. The UI exposes channel controls, master and mix meters, and filter ordering and settings.

## Recorded validation

Windows CI used a generated 440 Hz WAV file. A source at amplitude 0.5 registered approximately -6 dB; applying 0.5 volume reduced the level to approximately -12 dB. Tests covered mute, mono, routing, monitoring, filters, audio restoration, persistence and shutdown. UI self-tests invoked the same callbacks as the buttons at 100%, 125% and 150% scale.

The recorded idle comparison was 10.2% CPU and 61 MB for Slint versus 11.7% and 187 MB for Python. CPU varied substantially between runs. The test did not establish mixer CPU cost.

## Open items at this stage

Physical microphone capture and headphone monitoring require real audio devices. Filter settings used a JSON editor. Real mouse interaction and performance with multiple active audio channels remained unverified. Output mix selection belonged to a later stage.
