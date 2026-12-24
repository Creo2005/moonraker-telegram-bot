# moonraker-telegram-bot — Creo2005 fork

**English** | [Українська](README.uk.md)

This is a fork of [nlef/moonraker-telegram-bot](https://github.com/nlef/moonraker-telegram-bot), which is no longer maintained by its author.
Everything described in the [original wiki](https://github.com/nlef/moonraker-telegram-bot/wiki) works here as well.
Below are only the changes and additions made in this fork.

**All `telegram.conf` options** — original ones and those added in the fork (marked `new!`) — are described in one place: [CONFIG.md](CONFIG.md).

## What's changed

**Telegram messages**
- Print status is a single message: the photo and the text below it are updated in place with one request.
- If the status message is deleted, the bot sends a new one instead of silently stopping status updates.
- Progress notifications by height (`[progress_notification] height`) work with fractional values such as 0.2 or 0.5 and below 1 mm; in the original bot they never fired for them.
- Service messages are off by default and can be turned back on in the config (see below):
  - "Klippy changed state to ready";
  - the "Upload logs to analyzer /logs_upload" and "Send logs to chat /logs" hints in error messages.
  The `/logs` and `/logs_upload` commands themselves are always available.
- Optional link to the [Klipper Log Visualizer](https://sineos.github.io) by Sineos under error messages and the `/logs` reply.
  It turns `klippy.log` into graphs (MCU load, bandwidth, retransmits, CAN errors, temperatures, shutdowns) and shows the
  config and the lines around a shutdown. The log is processed locally in your browser and is not uploaded anywhere:
  get `klippy.log` with `/logs` and drop it on the page.
- Chat photos and time-lapse frames have the date and time of the shot in the bottom right corner (can be turned off, see below).

**Time-lapse**
- The video is built by ffmpeg directly from the JPEG frames (MJPEG cameras: crowsnest / ustreamer / mjpg-streamer).
- On computers with Intel graphics the video is encoded on the GPU via VA-API (JPEG decoding, scaling and H.264).
  If the GPU is not available, the CPU is used automatically.
- Build time for 100 frames of 2048×1536 on an HP Pro Tablet 10 (Atom Z3735F):

  | How | Time |
  |---|---|
  | Original bot | 56 s |
  | Fork, CPU, full resolution | 16 s |
  | Fork, CPU, `video_width: 1536` | 8 s |
  | Fork, GPU, `video_width: 1536` | 4 s |
- The video resolution can be reduced for an even faster build and a smaller file.
- When a print completes, the bot waits until all end-gcode moves (parking, lowering the bed) have finished and takes
  one more frame, so the video ends with the finished part and the head parked. Previously the last frame was taken
  in the middle of the end moves and the final view was missing.
- Frames and videos no longer pile up on disk:
  - they are removed after the video is sent, and also when the video is too big for Telegram, sending is disabled or the print ends with an error;
  - if building the video fails, the frames are kept and the bot offers to build the time-lapse again on its next start;
  - the video is kept only if it is not stored anywhere else (not sent and not copied to `copy_finished_timelapse_dir`);
  - leftovers after crashes and power loss that have not been touched for a day are removed when the bot starts.
- If the video is larger than the Telegram limit (`max_upload_file_size`, 50 MB for regular bots), the bot re-encodes it
  with a lower bitrate so that it fits and sends it, instead of the "filesize restriction" message.

**Under the hood**
- python-telegram-bot 22.8, Pillow 13, websockets 17 and other up-to-date dependencies on Python 3.11+.
  Python 3.9 and 3.10 (Debian 11, Ubuntu 22.04) get the newest versions that still support them.
- Wi-Fi/DNS drops are logged as a single line instead of a full traceback.
- Time-lapses build with older ffmpeg too (Debian 11 / Raspberry Pi OS Bullseye ships 4.3).
- All frames of a print go into one time-lapse even if end-gcode clears the file name (`SDCARD_RESET_FILE`) or the same file is printed again; before, the video could end up with only the last frames.
- `install.sh` works on Debian 13 / Ubuntu 24.04 (`libuv1` was renamed to `libuv1t64` there) as well as on older systems.

## New `telegram.conf` options

Short list below; the full reference with every option is in [CONFIG.md](CONFIG.md).

```ini
[bot]
# Size limit for files the bot sends to Telegram, MB. A bigger time-lapse is re-encoded to fit.
# Default: 50 for api.telegram.org (Telegram limit for bots), 2000 for your own Bot API server (api_url)
max_upload_file_size: 50

[telegram_ui]
# "Klippy changed state to ready" after Klipper recovers from an error. Default: false
klippy_ready_message: false
# "Upload logs to analyzer /logs_upload" / "Send logs to chat /logs" under error messages. Default: false
error_logs_hint: false
# Link to the Klipper Log Visualizer (https://sineos.github.io) under error messages and the /logs reply. Default: false
log_visualizer_hint: false

[camera]
# Date and time of the shot on chat photos (bottom right corner). Default: true
timestamp: true

[timelapse]
# Maximum width of the time-lapse video in pixels, height is scaled proportionally.
# 0 = camera resolution (default). For example 1280 or 1536.
video_width: 1280
# Intel GPU encoding (VA-API): auto = use it when available, otherwise the CPU; off = CPU only.
# Default: auto
hardware_encoding: auto
# Extra frame after the print completes and the head is parked. Default: true
final_frame: true
# X,Y where the final frame is taken (see below). Default: empty
final_frame_position:
# Date and time on every time-lapse frame (MJPEG cameras). Default: true
timestamp: true
# Delete the print status message once the time-lapse video is in the chat. Default: false
delete_status_message: false
# Folder for the full-size video when it is bigger than max_upload_file_size, e.g. ~/printer_data/timelapse.
# Default: empty (not saved)
save_oversized_dir:
# Delete saved videos (copy_finished_timelapse_dir, save_oversized_dir) older than N days / beyond N MB per folder.
# The newest one is always kept. Default: 0 (off)
saved_videos_keep_days: 0
saved_videos_max_size: 0
```

> **Why 50 MB.** This is the Telegram limit for bots, not for groups or channels. A person can send a file of up to 2 GB
> to a group (4 GB with Premium), but a bot using the official `api.telegram.org` server can only send up to 50 MB: Telegram rejects bigger files.
> So setting `max_upload_file_size` above 50 without your own server makes no sense — the bot will send the file, but Telegram will not accept it.
> The limit can only be raised to 2000 MB with your own [Telegram Bot API server](https://github.com/tdlib/telegram-bot-api)
> (the `api_url` option in `[bot]`).

### Final frame at the park position

If your end-gcode does more after parking (for example lowers the bed or moves the head again), set the park position.
Once the end-gcode is reached, the bot watches the real head position and takes the final frame the moment the head
gets there. After that no more frames are taken for this print, so later moves don't end up in the video:

```ini
[timelapse]
# X,Y of your PARK position. Empty (default) = take the final frame when the printer has fully stopped.
final_frame_position: 10,250
```

> `G28 X0 Y0` does not move the head to 0,0: it stays at the endstops. In that case use `position_endstop` of
> `[stepper_x]` and `[stepper_y]` from `printer.cfg`, e.g. `0,300`. If the head never reaches the position, the final
> frame is taken after the end-gcode, and `telegram.log` says where the head stopped.

Alternatively a macro can request the final frame itself (needs `[respond]`). This is the better choice if the end macro
switches the light off: `G4` and `M400` hold the macro until the frame is taken.

```ini
[gcode_macro PRINT_END]
gcode:
    # ... park the head ...
    RESPOND PREFIX=timelapse MSG=final_frame
    G4 P2000
    M400
    # ... lower the bed, light off ...
```

### GPU encoding (Intel, VA-API)

You need a VA-API driver and access to `/dev/dri/renderD128` for the user the bot runs as:

```bash
sudo apt install i965-va-driver   # older Intel (Atom Bay Trail, Core up to 8th gen); for newer ones — intel-media-va-driver
sudo usermod -aG render $USER
sudo reboot
```

You can check it in `telegram.log` after the first time-lapse: `Time-lapse encoded with vaapi`.
`vaapi-encode` means only the encoding runs on the GPU, and `cpu` means the GPU is not available.

### Raspberry Pi and Orange Pi

GPU encoding in this fork currently works only via VA-API, i.e. on x86 with Intel (and AMD) graphics.
On ARM single-board computers the bot builds the video on the CPU **by itself** — nothing to configure, time-lapses work as before,
just faster than in the original bot (ffmpeg reads the JPEG files directly).

To speed up the build on a single-board computer, reduce the video size — this gives the biggest gain:

```ini
[timelapse]
video_width: 1280
```

Hardware encoding on popular boards:

| Board | Hardware H.264 encoder | In this fork |
|---|---|---|
| Raspberry Pi 5 | **none** — Raspberry Pi 5 encodes H.264 in software only (libx264) | CPU (4 Cortex-A76 cores handle it well) |
| Raspberry Pi 4 / 3 / Zero 2 W | yes, `h264_v4l2m2m` in ffmpeg | CPU for now |
| Orange Pi 5 / 5 Plus / 3B and other Rockchip boards (RK3588, RK3566) | yes (MPP), but regular ffmpeg can't use it — needs the [ffmpeg-rockchip](https://github.com/nyanmisaka/ffmpeg-rockchip) build with the `h264_rkmpp` encoder | CPU for now |
| Orange Pi Zero / 3 and other Allwinner boards (H3, H6, H616, H618) | practically not available to ffmpeg | CPU |

If you have a Raspberry Pi 4 or a Rockchip-based Orange Pi and want hardware encoding, open an issue:
support for `h264_v4l2m2m` / `h264_rkmpp` can be added, but it has to be tested on a real board.
To see which encoders your ffmpeg has: `ffmpeg -hide_banner -encoders | grep -E "v4l2m2m|rkmpp|vaapi"`.

Useful existing options to keep the chat clean:

```ini
[bot]
# talk to Moonraker directly, without nginx (fewer 502/404 errors in the log)
server: localhost:7125

[telegram_ui]
# no "Printer online on ..." after the bot starts
send_greeting_message: false
# do not pin the status message
pin_status_single_message: false
# no "Status has been updated" after every status update
progress_update_message: false
```

## Fresh install

```bash
cd ~
git clone https://github.com/Creo2005/moonraker-telegram-bot.git
./moonraker-telegram-bot/scripts/install.sh
```

Then configure `telegram.conf`: all options are described in [CONFIG.md](CONFIG.md).

## Switching from the original bot to this fork

```bash
cd ~/moonraker-telegram-bot
git remote set-url origin https://github.com/Creo2005/moonraker-telegram-bot.git
git fetch origin
git reset --hard origin/master
./scripts/switch_to_fork.sh
```

`switch_to_fork.sh` installs the Python dependencies, changes `origin` in the `[update_manager moonraker-telegram-bot]`
section of `~/printer_data/config/moonraker.conf` to this fork (a backup of the file is made first) and restarts Moonraker
and the bot. If your `moonraker.conf` is elsewhere, pass its path: `./scripts/switch_to_fork.sh /path/to/moonraker.conf`.

> Changing only the git remote is not enough: while `moonraker.conf` still has the original repository as `origin`,
> Fluidd/Mainsail keep showing the original repository, and a "Recover" there switches the bot back to the original code.

`git reset --hard` discards local changes to the bot code; your settings in `~/printer_data/config` are not touched.

## Updates via Fluidd / Mainsail

Set the fork as the update source in `moonraker.conf`:

```ini
[update_manager moonraker-telegram-bot]
type: git_repo
path: ~/moonraker-telegram-bot
origin: https://github.com/Creo2005/moonraker-telegram-bot.git
primary_branch: master
env: ~/moonraker-telegram-bot-env/bin/python
requirements: scripts/requirements.txt
install_script: scripts/install.sh
```

Then restart Moonraker: `sudo systemctl restart moonraker`.

On its first start after the update the bot adds the description of your options and every missing option (commented out) to `telegram.conf` once, keeping your lines and comments and saving the old file as `telegram.conf.bak-<date>-<time>`; see [Upgrading an existing config](CONFIG.md#telegramconf--full-configuration-reference).

---

<details>
<summary>Original README</summary>

# moonraker-telegram-bot

![image](https://user-images.githubusercontent.com/51682059/140623765-3b839b4b-40c2-4f87-8969-6cb609f2c5f1.png)


The general idea of this project is to provide you with a way to control and monitor your printer without having to setup a vpn, opening your home network, or doing any sort of other network-related vodoo.
In addition you get the benefits of push-style notifications always in your pocket, and a bandwidth-friendly way to check up on your print progress, when not near the printer.

As always with solutions like these, we kindly remind you not to print unattended, and always to take all necessary precautions against fire hazards.


## Features and Installation:

Please check out our [wiki](https://github.com/nlef/moonraker-telegram-bot/wiki) for installation instructions and detailed feature descriptions.

## Issues and bug reports

We will be happy to assist you with any issues that you have, as long as you can form a coherent sentence and are polite in your requests.
Please open an issue, and we will try our best to reproduce and fix it.
Feature requests and ideas are also more than welcome.

When writing issues/contacting for support please attach the 'telegram.log' as well as the output of `sudo journalctl -r -u moonraker-telegram-bot`.




### Happy Printing!
[![Donate](https://img.shields.io/badge/Donate-PayPal-green.svg)](https://www.paypal.com/donate/?hosted_button_id=KCKKK5WLXNEFE)





---

**Klipper** by [KevinOConnor](https://github.com/KevinOConnor) :

https://github.com/KevinOConnor/klipper

---
**Moonraker** by [Arksine](https://github.com/Arksine) :

https://github.com/Arksine/moonraker

---

**KIAUH - Klipper Installation And Update Helper** by [th33xitus](https://github.com/th33xitus) :

https://github.com/th33xitus/KIAUH

---

**Mainsail Webinterface** by [meteyou](https://github.com/meteyou) :

https://github.com/meteyou/mainsail

---

**Fluidd Webinterface** by [cadriel](https://github.com/cadriel) :

https://github.com/cadriel/fluidd

---

</details>
