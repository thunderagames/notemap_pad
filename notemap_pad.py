#!/usr/bin/env python3
"""notemap_pad — puente libnotemap → gamepad virtual (uinput)

Consumidor externo de la API pública C99 de libnotemap (via bindings/python):
convierte los intervalos/eventos de la escala en botones de un gamepad NES
virtual que cualquier aplicación (RetroArch, ES-DE, juegos) reconoce como un
mando físico en /dev/input/event*.

Sin dependencias de terceros: el gamepad virtual se crea con ctypes + ioctl
del kernel Linux (uinput).   Uso:

    python3 notemap_pad.py --config nes_pad_config.json [--pad pad_profile.json]
    python3 notemap_pad.py --list-devices
    python3 notemap_pad.py --config nes_pad_config.json --dry-run
    python3 notemap_pad.py --config nes_pad_config.json --input "Monitor de ..."
"""

import argparse
import array
import ctypes
import fcntl
import json
import os
import platform
import re
import struct
import sys
import time

# ---------------------------------------------------------------------------
# Localización del binding oficial (frontera SDK-INT: solo API pública)
# ---------------------------------------------------------------------------
REPO = os.path.expanduser("~/AudioScaleDetector")
if os.path.isdir(REPO):
    sys.path.insert(0, os.path.join(REPO, "bindings", "python"))
os.environ.setdefault("NOTEMAP_LIB", os.path.join(REPO, "build", "dev", "libnotemap.so"))

from libnotemap import Notemap, list_devices, midi_to_note_name  # noqa: E402

# ---------------------------------------------------------------------------
# uinput — ioctls espejo de linux/uinput.h (arquitectura Linux x86_64/aarch64)
# ---------------------------------------------------------------------------
_UINPUT_MAX_NAME = 80
_UI_SET_EVBIT = 0x40045564   # _IOW('U', 100, int)
_UI_SET_KEYBIT = 0x40045565  # _IOW('U', 101, int)
_UI_DEV_SETUP = 0x405C5503   # _IOW('U', 3, struct uinput_setup)  (92 bytes, con padding)
_UI_DEV_CREATE = 0x5501
_UI_DEV_DESTROY = 0x5502
_BUS_USB = 0x03

EV_SYN = 0x00
EV_KEY = 0x01

# botones de mando (electrodo Linux): nombre simplificado → código EV_KEY
BTN = {
    "a": 0x130,        # BTN_SOUTH (tradicional "A" de mando)
    "b": 0x131,        # BTN_EAST
    "x": 0x133,        # BTN_NORTH
    "y": 0x134,        # BTN_WEST
    "l": 0x136,        # BTN_TL
    "r": 0x137,        # BTN_TR
    "select": 0x13A,   # BTN_SELECT
    "start": 0x13B,    # BTN_START
    "up": 0x220,       # BTN_DPAD_UP
    "down": 0x221,     # BTN_DPAD_DOWN
    "left": 0x222,     # BTN_DPAD_LEFT
    "right": 0x223,    # BTN_DPAD_RIGHT
}
BTN_INDEX = {code: i for i, code in enumerate(sorted(set(BTN.values())))}


class VirtualPad:
    """Gamepad virtual NES vía /dev/uinput (sin mutex, sin reservas)."""

    def __init__(self, name, vendor=0x1234, product=0x5678):
        self.name = name[: _UINPUT_MAX_NAME - 1]
        self.vendor = vendor
        self.product = product
        self.fd = None
        self.pressed = set()

    def open(self):
        try:
            self.fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        except OSError as exc:
            raise RuntimeError(
                f"no se pudo abrir /dev/uinput ({exc}); "
                "¿estás en el grupo 'input' o tiene regla udev?"
            ) from exc
        for ev in (EV_KEY, EV_SYN):
            fcntl.ioctl(self.fd, _UI_SET_EVBIT, ev)
        for code in BTN.values():
            fcntl.ioctl(self.fd, _UI_SET_KEYBIT, code)
        # struct uinput_setup del kernel actual (uinput.h):
        #   struct input_id id {4×u16};  char name[80];  __u32 ff_effects_max
        setup = struct.pack(
            "<HHHH80sI", _BUS_USB, self.vendor, self.product, 1,
            self.name.encode("utf-8"), 0,
        )
        fcntl.ioctl(self.fd, _UI_DEV_SETUP, setup)
        fcntl.ioctl(self.fd, _UI_DEV_CREATE, 0)

    @staticmethod
    def _emit_lock(fd, type_, code, value):
        # struct input_event { timeval(8+8); u16 type; u16 code; s32 value }
        ev = struct.pack("<qqHHi", 0, 0, type_, code, value)
        while True:
            try:
                os.write(fd, ev)
                return
            except (BlockingIOError, InterruptedError):
                time.sleep(0.001)

    def _syn(self):
        self._emit_lock(self.fd, EV_SYN, 0, 0)

    def press(self, btn_name):
        code = BTN[btn_name]
        if code in self.pressed:
            return
        self._emit_lock(self.fd, EV_KEY, code, 1)
        self._syn()
        self.pressed.add(code)

    def release(self, btn_name):
        code = BTN[btn_name]
        if code not in self.pressed:
            return
        self._emit_lock(self.fd, EV_KEY, code, 0)
        self._syn()
        self.pressed.discard(code)

    def tap(self, btn_name, ms=60):
        self.press(btn_name)
        time.sleep(max(ms, 20) / 1000.0)
        self.release(btn_name)

    def release_all(self):
        for code in list(self.pressed):
            self._emit_lock(self.fd, EV_KEY, code, 0)
        if self.pressed:
            self._syn()
        self.pressed.clear()

    def close(self):
        if self.fd is not None:
            try:
                self.release_all()
                fcntl.ioctl(self.fd, _UI_DEV_DESTROY, 0)
            finally:
                os.close(self.fd)
                self.fd = None

    def event_device(self):
        """devuelve el /dev/input/eventN asociado a este pad (para verificar)."""
        try:
            with open("/proc/bus/input/devices") as fh:
                lines = fh.read().splitlines()
        except OSError:
            return None
        for i, line in enumerate(lines):
            if line.startswith("N:") and f'Name="{self.name}"' in line:
                for j in range(i, min(i + 6, len(lines))):
                    if lines[j].startswith("H:"):
                        match = re.search(r"event(\d+)", lines[j])
                        if match:
                            return f"/dev/input/event{match.group(1)}"
        return None


# ---------------------------------------------------------------------------
# Perfil: intervalo de escala → botón (mapping musical → mando)
# ---------------------------------------------------------------------------
def load_profile(path):
    with open(path, "r", encoding="utf-8") as fh:
        prof = json.load(fh)
    interval_map = {int(k): v for k, v in prof.get("interval_map", {}).items()}
    # validar botones
    unknown = [b for b in interval_map.values() if b not in BTN]
    if unknown:
        raise ValueError(f"botones desconocidos en perfil: {unknown}")
    tap_btn = prof.get("retrigger", {}).get("button")
    if tap_btn is not None and tap_btn not in BTN:
        raise ValueError(f"botón de re-ataque desconocido: {tap_btn}")
    oos = prof.get("out_of_scale")
    if oos is not None and oos not in BTN:
        raise ValueError(f"botón out-of-scale desconocido: {oos}")
    return {
        "pad_name": prof.get("pad_name", "NotemapPad"),
        "interval_map": interval_map,
        "retrigger_button": tap_btn,   # None → re-tap del mismo botón
        "retrigger_mode": prof.get("retrigger", {}).get("mode", "tap"),
        "out_of_scale_button": oos,
        "tap_ms": prof.get("tap_ms", 60),
    }


# ---------------------------------------------------------------------------
# Bucle principal
# ---------------------------------------------------------------------------
class PadRunner:
    def __init__(self, cfg_path, profile, input_device=None, dry_run=False):
        self.cfg_path = cfg_path
        self.profile = profile
        self.input_device = input_device
        self.dry_run = dry_run
        self.nm = None
        self.pad = None
        self._held = {}          # intervalo → botón presionado
        self._last_metrics = None

    def _log(self, msg):
        print(msg, flush=True)

    def setup(self):
        self._log(f"[libnotemap] cargando {self.cfg_path} ...")
        config_string = None
        if self.input_device:
            with open(self.cfg_path, "r", encoding="utf-8") as fh:
                cfg = json.load(fh)
            cfg.setdefault("audio_input", {})["device_name"] = self.input_device
            config_string = json.dumps(cfg, ensure_ascii=False)
            self._log(f"[libnotemap] entrada de audio sobrescrita: '{self.input_device}'")
        self.nm = Notemap(config_string=config_string) if config_string \
            else Notemap(config_path=self.cfg_path)
        if not self.dry_run:
            self.pad = VirtualPad(self.profile["pad_name"])
            self.pad.open()
            evdev = self.pad.event_device()
            self._log(f"[pad] gamepad virtual creado: '{self.profile['pad_name']}'"
                      + (f" en {evdev}" if evdev else ""))
            self._log("[pad] verifica con: 'RetroArch → Ajustes → Entrada → Mando del Jugador 1'")
        if not self.nm.start_stream():
            raise RuntimeError("no se pudo iniciar el flujo de audio (¿dispositivo ocupado?)")
        self._log("[libnotemap] flujo de audio activo. Toca la guitarra (Ctrl-C termina).")

    def _handle_event(self, ev):
        kind = ev["kind"]
        interval = ev["interval_index"]
        btn = self.profile["interval_map"].get(interval)
        if kind == "NOTE_ON":
            if btn is not None and not self.dry_run:
                self.pad.press(btn)
            self._held[interval] = btn
            self._log(f"  NOTE_ON  intervalo {interval} → botón {btn}")
        elif kind == "NOTE_OFF":
            old = self._held.pop(interval, None)
            if old is not None and not self.dry_run:
                self.pad.release(old)
            self._log(f"  NOTE_OFF intervalo {interval} → suelta {old}")
        elif kind == "NOTE_RETRIGGER":
            if btn is None:
                self._log(f"  RETRIGGER intervalo {interval} (sin botón asignado)")
                return
            if not self.dry_run:
                target = self.profile["retrigger_button"] or btn
                self.pad.tap(target, self.profile["tap_ms"])
            self._log(f"  RETRIGGER intervalo {interval} → tap {self.profile['retrigger_button'] or btn}")
        elif kind == "OUT_OF_SCALE":
            oos = self.profile["out_of_scale_button"]
            if oos is not None and not self.dry_run:
                self.pad.tap(oos, self.profile["tap_ms"])
            self._log(f"  OUT_OF_SCALE ({midi_to_note_name(ev['note_semitone'])}) → {oos}")

    def _status_line(self):
        m = self._last_metrics
        if not m:
            return ""
        note = None
        if m["frequency_hz"]:
            midi = 69 + 12 * __import__("math").log2(m["frequency_hz"] / 440.0)
            note = midi_to_note_name(round(midi))
        held = sorted(self._held.keys())
        return (f"[{m['rms_dbfs']:6.1f} dBFS | {m['frequency_hz']:7.1f} Hz | "
                f"conf {m['confidence']:.2f} | intervalos {held}]")

    def run(self):
        self.setup()
        status_countdown = 10  # ~1 línea de estado cada 40 ms x 10 = cada 0.4 s
        try:
            while True:
                self.nm.poll()
                self._last_metrics = self.nm.signal_metrics()
                while True:
                    ev = self.nm.pop_event()
                    if ev is None:
                        break
                    self._handle_event(ev)
                status_countdown -= 1
                if status_countdown <= 0:
                    status_countdown = 10
                    line = self._status_line()
                    if line:
                        print(f"\r  {line} {' ' * 8}", end="", flush=True)
                time.sleep(0.004)  # ~250 Hz de política (NFR-005: poll a 240 Hz)
        except KeyboardInterrupt:
            self._log("\n[pad] Ctrl-C recibido, soltando botones y cerrando.")
        finally:
            if self.pad is not None:
                self.pad.release_all()
            if self.nm is not None:
                try:
                    self.nm.stop_stream()
                    self.nm.destroy()
                except Exception:
                    pass
            if self.pad is not None:
                self.pad.close()


def main():
    ap = argparse.ArgumentParser(description="libnotemap → gamepad virtual (uinput)")
    ap.add_argument("--config", default=os.path.join(os.path.dirname(__file__), "nes_pad_config.json"),
                    help="configuración JSON de libnotemap")
    ap.add_argument("--pad", default=os.path.join(os.path.dirname(__file__), "pad_profile.json"),
                    help="perfil de mapeo intervalo → botón")
    ap.add_argument("--input", default=None, help="sobrescribe el dispositivo de entrada (nombre)")
    ap.add_argument("--list-devices", action="store_true", help="lista entradas de audio y sale")
    ap.add_argument("--dry-run", action="store_true", help="muestra el mapeo sin crear gamepad")
    args = ap.parse_args()

    if args.list_devices:
        for i, name in enumerate(list_devices()):
            print(f"  {i:2d}. {name}")
        return

    if not os.path.isabs(args.config):
        args.config = os.path.abspath(args.config)
    if not os.path.isabs(args.pad):
        args.pad = os.path.abspath(args.pad)
    profile = load_profile(args.pad)

    print("== notemap_pad ==============================================")
    print(f"  mapeo intervalos: {profile['interval_map']}")
    print(f"  re-ataque:       {profile['retrigger_mode']} → botón {profile['retrigger_button'] or '<mismo>'}")
    print(f"  fuera de escala: {profile['out_of_scale_button'] or '(nada)'}")
    print("=============================================================")

    runner = PadRunner(args.config, profile, input_device=args.input, dry_run=args.dry_run)
    runner.run()


if __name__ == "__main__":
    main()
