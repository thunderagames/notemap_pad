# notemap_pad — toca la guitarra y juega al NES

Puente entre **libnotemap** (tu librería ya completada, H1–H5) y **RetroArch/ES-DE**:
convierte los intervalos de la escala que tocas en botones de un **gamepad NES
virtual** (`/dev/uinput`), que RetroArch detecta como un mando físico real.

```
Guitarra (BOSS ME-25) → libnotemap (BACF, La menor, fold)
     → intervalos 0..6 + eventos NOTE_ON/OFF/RETRIGGER
     → botones de un gamepad NES virtual (uinput)
     → RetroArch (driver udev) → cualquier juego NES
```

No depende de paquetes pip: el gamepad se crea con `ctypes` + ioctl del kernel
(zero dependencias). Consume **solo** la API pública C99 de libnotemap vía su
binding Python (frontera SDK-INT).

---

## 1. Requisitos

- Linux con `/dev/uinput` (en CachyOS/Arch ya está).
- RetroArch con driver de joystick **udev** (ya configurado en tu sistema).
- ES-DE apunta a RetroArch para NES (ya configurado: `%EMULATOR_RETROARCH%`).

## 2. Instalación (una sola vez)

```bash
cd ~/notemap_pad
bash setup_udev.sh     # pedirá sudo: grupo 'input' + regla udev + autoconfig
```

Esto:
1. Te añade al grupo `input` (necesario para que RetroArch lea el pad virtual).
2. Instala `/etc/udev/rules.d/99-notemap-pad.rules` para el dispositivo
   `NotemapPad` (en caliente).
3. Copia el autoconfig a `~/.config/retroarch/autoconfig/udev/NotemapPad.cfg`
   para que RetroArch reconozca el pad sin configurar nada.

> Si no puedes usar `sudo` ahora: el test end-to-end de abajo ya demostró que
> RetroArch puede leer el pad (logind otorga ACL `uaccess` en sesión activa);
> la regla solo lo hace robusto también fuera de la sesión gráfica.

## 3. Uso

```bash
cd ~/notemap_pad
bash run_pad.sh                        # entrada por defecto del sistema (ME-25)
bash run_pad.sh --list-devices         # qué entradas de audio hay
bash run_pad.sh --dry-run              # simular sin crear el gamepad
bash run_pad.sh --input "Monitor de Audio Interno Estéreo analógico"   # otro dispositivo
```

Mientras corre, verás en vivo: dBFS · Hz · confianza · intervalos sostenidos, y
cada evento (`NOTE_ON intervalo N → botón X`). **Ctrl-C** termina y suelta los
botones.

> **Nota**: el backend actual de libnotemap abre el dispositivo de audio por
> *defecto* del sistema (no el `device_name` del JSON). Con tu ME-25 enchufado
> y como fuente por defecto (lo está), el `--config nes_pad_config.json` ya
> funciona. Si quieres otra entrada, cámbiala con `pactl set-default-source`.

## 4. Mapeo musical → botones (perfil `pad_profile.json`)

Escala **La menor natural en modo `fold`** (cualquier octava cuenta igual) →
grados 0..6:

| Grado (nota) | Botón NES | Uso típico |
| :--- | :--- | :--- |
| 0 (La)  | → | derecha (avanzar) |
| 1 (Si)  | B | disparo principal |
| 2 (Do)  | A | saltar |
| 3 (Re)  | Start | pausa/menú |
| 4 (Mi)  | Select | seleccionar |
| 5 (Fa)  | ↑ | arriba |
| 6 (Sol) | ↓ | abajo |

- **Re-ataque de la misma nota** (`NOTE_RETRIGGER`) → `tap` del mismo botón
  (p. ej. fuego rápido pulsando dos veces la misma cuerda). Se puede cambiar a
  otro botón con `"retrigger": { "button": "a" }` en el perfil.
- **Nota fuera de escala** → nada (configurable con `out_of_scale`).

Edita `pad_profile.json` para reasignar grados a botones: claves de botón
válidas: `a b x y l r select start up down left right`.

## 5. Integración con ES-DE + RetroArch (flujo diario)

1. Conecta la guitarra al ME-25 (el ME-25 ya es la fuente por defecto).
2. Lanza `bash ~/notemap_pad/run_pad.sh` (déjalo corriendo en su terminal).
3. Abre **ES-DE**, entra en el sistema **nes** y lanza un juego
   (ej. Super Contra). ES-DE invoca RetroArch con el core NES; RetroArch
   detecta automáticamente el pad `NotemapPad` (autoconfig instalado).
4. Toca: La → avanza, Si → dispara, Do → salta, etc.

> **RetroArch**: si el pad no reacciona, en el menú de RetroArch ve a
> *Ajustes → Entrada → Mando del Jugador 1 → Bind All* y pulsa las cuerdas
> correspondientes; o revisa que `input_joypad_driver = "udev"` en
> `~/.config/retroarch/retroarch.cfg`.

> **ES-DE en sí** no necesita el pad: su menú se navega con teclado/mando físico.
> Si algún día quieres navegar ES-DE también con la guitarra, configura su
> *Configure Input* apuntando al mismo dispositivo (opcional).

## 6. Verificación (test end-to-end sin guitarra)

El puente quedó validado con un tono sintético A2/B2 reproducido al sink
`pad_test` mientras `notemap_pad` capturaba su monitor:

```
NOTE_ON  intervalo 0 → botón right      (A2 = 110.0 Hz, conf 1.00)
NOTE_OFF intervalo 0 → suelta right
NOTE_ON  intervalo 1 → botón b          (B2 = 123.5 Hz)
NOTE_OFF intervalo 1 → suelta b
```

El kernel creó `/dev/input/eventN` + `js1` y los eventos se leyeron desde el
nodo (`code 0x223 = right, value 1`): la cadena audio → detección → mapeo →
gamepad → SO funciona completa.

## 7. Archivos

| Archivo | Contenido |
| :--- | :--- |
| `notemap_pad.py` | puente (libnotemap → uinput), zero deps |
| `pad_profile.json` | mapeo intervalo → botón (editable) |
| `nes_pad_config.json` | config de libnotemap (ME-25, La menor fold) |
| `NotemapPad.cfg` | autoconfig de RetroArch (instalado por setup) |
| `setup_udev.sh` | permisos + autoconfig (una vez, requiere sudo) |
| `run_pad.sh` | lanzador |

## 8. Solución de problemas

- **`no se pudo abrir /dev/uinput`** → ejecuta `bash setup_udev.sh` o verifica
  `ls -l /dev/uinput`.
- **Sin señal** (dBFS muy bajo) → revisa la fuente por defecto:
  `pactl get-default-source` (debe ser el ME-25) y que la guitarra tenga
  volumen (el ME-25 es tu interfaz USB).
- **El juego no responde al pad** → confirma `input_joypad_driver = "udev"`,
  que el autoconfig esté en `~/.config/retroarch/autoconfig/udev/`, y usa
  *Bind All* en RetroArch si hace falta.
- **Notas agudas/desafinadas** → ajusta `min_confidence` / `enter_tolerance`
  en `nes_pad_config.json` (tu perfil `electric_guitar_hiz.json` ya está
  calibrado para tu guitarra real).
