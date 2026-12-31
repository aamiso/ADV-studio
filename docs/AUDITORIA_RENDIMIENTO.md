# Performance investigation

This historical investigation examined the Python application on the design branch. It records observations and proposed experiments. Measurements from shared CI and individual workstations are not general performance guarantees.

## Application behavior

libobs runs in the Python process. The default canvas is 1280×720 at 30 fps. The Qt interface polls the engine every 100 ms. Native libobs displays render video into Preview, Program and other video views. Recording and streaming share a video encoder.

## Observations

- **CPU:** The interface polls audio levels, overlays, subtitles and players. Some timers continue when the window is minimized. The exact cost of each timer was not measured.
- **Graphics:** Each video view has a libobs display. Render time is reported by libobs. At 30 fps, the frame budget is approximately 33 ms.
- **Encoding:** The investigated revision used x264 with a veryfast preset and CBR. Hardware encoder availability depends on the libobs build and the device.
- **Memory:** Private video scenes and source callbacks consume memory. The investigation did not establish a memory leak.
- **Audio:** Per-source peak callbacks and master mix callbacks run on the audio thread. A second meter was used for diagnostic comparison. The effect of Python callback contention was not measured.
- **Streaming:** The interface reports dropped frames and reconnection. Network behavior needs measurement during an actual stream.

One workstation observation reported 10% application CPU, 41% total CPU, 74% total RAM and 10 ms render time at 1920×1080, 30 fps. This was a single observation.

## Proposed experiments

The investigation proposed measuring duplicate meter callbacks, diagnostic logging, background polling, secondary display refresh, hardware encoding and audio bus taps. Any change to output quality would require a user choice. These proposals were not established optimizations.

## Comparison method

Use the same machine and settings for idle, one-camera streaming, multiple sources with Multiview, simultaneous recording and streaming, and voice detection. Run each scenario for five minutes, three times, and compare medians. Record application and system CPU, memory, render time, frame rate and dropped frames. Measure GPU activity separately when available.

See [CSV measurements](MEDICION_RENDIMIENTO.md) and [Windows measurements](MEDICION_WINDOWS.md).
