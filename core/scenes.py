"""Escenas: composiciones con varias fuentes, cada una con su posición, orden, visibilidad y bloqueo.

Cada escena es una escena privada de libobs. La misma fuente (Input) puede estar en varias
escenas a la vez: libobs crea un elemento distinto por escena, sin duplicar la fuente.
Una Escena se usa igual que un Input de video: se manda a Vista previa o En vivo.
"""

from __future__ import annotations

import logging

from audio import FLOOR_DB

log = logging.getLogger("adv.engine")


class SceneEntry:
    """Un elemento dentro de una escena (una fuente con su propia posición y tamaño)."""

    is_video = True

    def __init__(self, inp, item, transform: dict) -> None:
        self.inp = inp
        self.item = item
        self.transform = transform

    @property
    def source(self):
        return self.inp.source

    @property
    def name(self) -> str:
        return self.inp.name

    @property
    def visible(self) -> bool:
        return bool(self.item.visible)

    @property
    def locked(self) -> bool:
        return bool(self.item.locked)


class Composition:
    """Una escena. Imita lo que la interfaz espera de un input de video."""

    type_key = "scene"
    is_video = True
    is_audio = False
    has_audio = False
    level_db = FLOOR_DB
    source = None

    def __init__(self, uid: int, name: str, scene) -> None:
        self.uid = uid
        self.name = name
        self.scene = scene
        self.scene_src = scene.as_source()
        self.entries: list[SceneEntry] = []  # de abajo hacia arriba

    @property
    def scene_ptr(self):
        return self.scene_src._ptr


class ScenesMixin:
    # -- puntos de contacto con libobs (los pruebas los reemplazan) -------------
    def _make_scene(self, uid: int):
        from pylibobs import Scene

        return Scene.create_private(f"composicion {uid}")

    def _showing(self, sc: Composition, on: bool) -> None:
        from pylibobs._ffi import get_lib

        lib = get_lib()  # mantiene la escena "activa" para que su miniatura se mueva
        (lib.obs_source_inc_showing if on else lib.obs_source_dec_showing)(sc.scene_src._ptr)

    # -- escenas ------------------------------------------------------------
    def _unique_scene_name(self, base: str = "Escena") -> str:
        names = {s.name for s in self.scenes}
        n = 1
        while f"{base} {n}" in names:
            n += 1
        return f"{base} {n}"

    def new_scene(self, name: str | None = None) -> Composition:
        self._uid += 1
        sc = Composition(self._uid, (name or "").strip() or self._unique_scene_name(), self._make_scene(self._uid))
        self._showing(sc, True)
        self.scenes.append(sc)
        log.info("Escena creada: %s", sc.name)
        return sc

    def rename_scene(self, sc: Composition, name: str) -> None:
        sc.name = name.strip() or sc.name

    def duplicate_scene(self, sc: Composition) -> Composition:
        new = self.new_scene(f"{sc.name} copia")
        for e in sc.entries:
            self.scene_add(new, e.inp, e.transform, e.visible, e.locked)
        self.selected_entry = None
        return new

    def remove_scene(self, sc: Composition) -> None:
        if sc is self.program:
            raise RuntimeError("Esa escena está en vivo. Cambia a otra antes de quitarla.")
        if sc is self.preview:
            self.set_preview(self.program)  # la vista previa nunca queda en una escena borrada
        self.selected_entry = None
        for e in list(sc.entries):
            self._drop_entry(sc, e)
        self._showing(sc, False)
        sc.scene.release()
        self.scenes.remove(sc)

    # -- elementos de una escena --------------------------------------------
    def scene_add(self, sc: Composition, inp, transform: dict | None = None,
                  visible: bool = True, locked: bool = False) -> SceneEntry:
        if not inp.is_video:
            raise RuntimeError("En una escena solo se pueden poner fuentes de video.")
        item = sc.scene.add(inp.source)
        entry = SceneEntry(inp, item, dict(transform) if transform else {"pct": 100, "x": 0, "y": 0})
        sc.entries.append(entry)
        if transform:
            self._place(item, entry.transform)
        elif len(sc.entries) > 1:
            self._half_size(entry)  # a partir de la segunda fuente entra a medio tamaño y centrada
        else:
            self._place(item, entry.transform)
        item.visible = visible
        item.locked = locked
        self.selected_entry = entry
        self._scene_changed(sc)
        return entry

    def _half_size(self, entry: SceneEntry) -> None:
        sw, sh = self._src_size(entry)
        if sw > 0 and sh > 0:
            k = min(self.W / 2 / sw, self.H / 2 / sh)
            self.set_free(entry, self.W / 2.0, self.H / 2.0, sw * k, sh * k)
        else:
            entry.transform = {"pct": 50, "x": 0, "y": 0}
            self._place(entry.item, entry.transform)

    def _drop_entry(self, sc: Composition, entry: SceneEntry) -> None:
        try:
            entry.item.remove()
        except Exception:
            log.exception("Error quitando %s de %s", entry.name, sc.name)
        sc.entries.remove(entry)
        if self.selected_entry is entry:
            self.selected_entry = None

    def scene_remove(self, sc: Composition, entry: SceneEntry) -> None:
        self._drop_entry(sc, entry)
        self._scene_changed(sc)

    def scene_move(self, sc: Composition, entry: SceneEntry, delta: int) -> None:
        """delta +1 sube una capa, -1 baja una capa."""
        i = sc.entries.index(entry)
        j = max(0, min(len(sc.entries) - 1, i + delta))
        if i == j:
            return
        sc.entries.insert(j, sc.entries.pop(i))
        for k, e in enumerate(sc.entries):
            e.item.order_position = k  # 0 = abajo del todo
        self._scene_changed(sc)

    def scene_set_visible(self, sc: Composition, entry: SceneEntry, on: bool) -> None:
        entry.item.visible = bool(on)
        self._scene_changed(sc)

    def scene_set_locked(self, sc: Composition, entry: SceneEntry, on: bool) -> None:
        entry.item.locked = bool(on)

    def _scene_changed(self, sc: Composition) -> None:
        if sc is self.program:
            self.sync_monitoring()  # el audio de lo que se ve es lo que se escucha

    # -- qué hay en vivo, qué se edita ---------------------------------------
    def program_inputs(self) -> list:
        p = self.program
        if isinstance(p, Composition):
            return [e.inp for e in p.entries if e.visible]
        return [p] if p is not None else []

    def live_inputs(self) -> list:
        """Todo lo que sale al aire: Program y los overlays activos (para escuchar su audio)."""
        return self.program_inputs() + [ov["inp"] for ov in self.overlays if ov and ov["on"]]

    def input_is_live(self, inp) -> bool:
        return any(i is inp for i in self.program_inputs())

    def _drop_from_scenes(self, inp) -> None:
        for sc in self.scenes:
            for e in [e for e in sc.entries if e.inp is inp]:
                self._drop_entry(sc, e)

    def entry_for(self, sc, inp):
        """El elemento de esa escena que usa ese input (o None)."""
        return next((e for e in sc.entries if e.inp is inp), None) if sc is not None else None

    def ensure_default_scene(self) -> None:
        """Si no hay escenas guardadas, cada input de video pasa a ser su propia escena (como antes)."""
        if not self.scenes:
            videos = [i for i in self.inputs if i.is_video and not i.tool]
            for inp in videos:
                self.scene_add(self.new_scene(inp.name), inp)
            if not videos:
                self.new_scene()
            self.selected_entry = None
        if not isinstance(self.program, Composition):
            self._set_program_direct(self.scenes[0])
        self.set_preview(self.scenes[1] if len(self.scenes) > 1 else self.scenes[0])

    def media_input(self, obj):
        """El video con línea de tiempo de una escena (el elegido, o el primero visible); si es un input, él mismo."""
        if not isinstance(obj, Composition):
            return obj
        sel = self.selected_entry
        if sel in obj.entries and sel.inp.type_key == "video":
            return sel.inp
        return next((e.inp for e in obj.entries if e.visible and e.inp.type_key == "video"), None)

    def edit_target(self):
        """Lo que se puede mover y estirar en la Vista previa (un Input, o un elemento de una escena)."""
        p = self.preview
        if isinstance(p, Composition):
            e = self.selected_entry
            return e if e in p.entries and e.visible and not e.locked else None
        return p if p is not None and p.is_video else None

    def pick_entry(self, cx: float, cy: float):
        """Elige el elemento de más arriba que está bajo el punto (coordenadas del lienzo)."""
        p = self.preview
        if not isinstance(p, Composition):
            return None
        for e in reversed(p.entries):
            if not e.visible or e.locked:
                continue
            r = self.content_rect(e)
            if r and abs(cx - r[0]) <= r[2] / 2 and abs(cy - r[1]) <= r[3] / 2:
                self.selected_entry = e
                return e
        return None

    # -- guardar y recuperar -------------------------------------------------
    def export_scenes(self) -> list[dict]:
        idx = {id(i): n for n, i in enumerate(self.inputs)}
        return [dict(name=sc.name, items=[
            dict(input=idx[id(e.inp)], transform=dict(e.transform), visible=e.visible, locked=e.locked)
            for e in sc.entries if id(e.inp) in idx]) for sc in self.scenes]

    def import_scenes(self, data: list[dict]) -> None:
        """Se llama después de import_inputs: `input` es la posición del input en la lista guardada."""
        for d in data or []:
            try:
                sc = self.new_scene(d.get("name"))
                for it in d.get("items") or []:
                    inp = self._import_map.get(it.get("input"))
                    if inp is not None:
                        self.scene_add(sc, inp, it.get("transform") or {"pct": 100, "x": 0, "y": 0},
                                       bool(it.get("visible", True)), bool(it.get("locked", False)))
            except Exception:
                log.exception("No se pudo restaurar la escena %s", d.get("name"))
        self.selected_entry = None
