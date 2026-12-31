# Native interface design notes

This historical design brief describes a proposed desktop appearance for the `rediseno/adv-studio` branch.

## Scope

Add a native menu bar with **File**, **Edit** and **View**, using actions already supported by the application. Add a compact production toolbar beneath it for existing recording, streaming, engine status, performance and information controls. Reuse existing widgets and callbacks when moving controls.

## Layout

Preserve the arrangement of Preview, transition controls, Program, Scenes, Inputs and Mixer. Keep existing panel sizes, ordering and positions. The design brief leaves media engine, audio, overlays, streaming and recording behavior unchanged.

## Visual direction

Use a restrained desktop appearance with graphite surfaces, subtle separators, system typography and consistent controls. Keep the toolbar compact and avoid oversized buttons and additional cards.

## Validation

The brief targeted the design branch. Preserve shortcuts, avoid duplicate signal connections and check that the toolbar leaves sufficient workspace. Windows validation requires an actual Windows run.
