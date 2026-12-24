# telegram.conf — full configuration reference

**English** | [Українська](CONFIG.uk.md)

Every option the bot understands, with its default value. Options marked **`new!`** were added in this fork,
options marked **`changed!`** behave differently than in the original bot. Everything else works exactly as in the
[original bot](https://github.com/nlef/moonraker-telegram-bot).

The file lives in the Klipper config folder (usually `~/printer_data/config/telegram.conf`). Options you don't set
use the default values shown here. The blocks below can be copied into the file as they are; remove `#` in front of
an option to set it.

**Upgrading an existing config.** On its first start after the update, the bot adds to `telegram.conf` once:
- your lines and comments stay as they were, in the same order;
- below every option you set, its description from this page is added;
- options you don't have are added at the end of their section, commented out with their default and description,
  and sections you don't have are added commented out at the end of the file, so new options (`new!`) are visible
  right in the file;
- the old file is kept next to it as `telegram.conf.bak-<date>-<time>`, `[include ...]` files are not touched;
- the bot sends a message to the chat with the backup name.

This happens only once (the file gets the line `# layout: full-v2`). A file rewritten by the first version of this
upgrade (`# layout: full-v1`, it dropped your comments) is repaired: your comments and layout are taken from the backup
it made, your current settings are kept.

The descriptions are added in English. To get them in Ukrainian, run this instead of restarting the bot after the
update; `--force` adds options that appeared in later versions to an already upgraded file:

```bash
~/moonraker-telegram-bot-env/bin/python ~/moonraker-telegram-bot/bot/config_upgrade.py -c ~/printer_data/config/telegram.conf --lang uk
sudo systemctl restart moonraker-telegram-bot
```

## What's new or changed in the fork

| Section | Option | |
|---|---|---|
| `[bot]` | [`max_upload_file_size`](#bot) | **new!** Telegram upload limit; bigger time-lapses are re-encoded to fit |
| `[camera]` | [`timestamp`](#camera) | **new!** date and time on chat photos |
| `[timelapse]` | [`timestamp`](#timelapse) | **new!** date and time on time-lapse frames |
| `[timelapse]` | [`save_oversized_dir`](#timelapse) | **new!** keep the full-size video on the host when it is bigger than the Telegram limit |
| `[timelapse]` | [`saved_videos_keep_days`, `saved_videos_max_size`](#timelapse) | **new!** delete old saved videos by age or folder size |
| `[timelapse]` | [`delete_status_message`](#timelapse) | **new!** delete the print status message after the time-lapse is sent |
| `[timelapse]` | [`video_width`](#timelapse) | **new!** downscale the time-lapse video |
| `[timelapse]` | [`hardware_encoding`](#timelapse) | **new!** encode on an Intel GPU (VA-API) |
| `[timelapse]` | [`final_frame`](#timelapse) | **new!** extra frame after the print, with the head parked |
| `[timelapse]` | [`final_frame_position`](#timelapse) | **new!** take the final frame as soon as the head reaches the park position |
| `[timelapse]` | [`cleanup`](#timelapse) | **changed!** also cleans up after oversized videos and print errors; keeps the frames if the build fails |
| `[telegram_ui]` | [`klippy_ready_message`](#telegram_ui) | **new!** "Klippy changed state to ready" — off by default |
| `[telegram_ui]` | [`error_logs_hint`](#telegram_ui) | **new!** `/logs_upload` and `/logs` hints under errors — off by default |
| `[telegram_ui]` | [`log_visualizer_hint`](#telegram_ui) | **new!** link to the Klipper Log Visualizer — off by default |
| G-code | [`RESPOND PREFIX=timelapse MSG=final_frame`](#g-code-commands) | **new!** request the final time-lapse frame from a macro |

## Contents

- [`[bot]`](#bot) — connection to Moonraker and Telegram
- [`[secrets]`](#secrets) — credentials in a separate file
- [`[camera]`](#camera) — camera, photos and videos
- [`[progress_notification]`](#progress_notification) — progress notifications during a print
- [`[timelapse]`](#timelapse) — time-lapse
- [`[telegram_ui]`](#telegram_ui) — chat behaviour, buttons and messages
- [`[status_message_content]`](#status_message_content) — what the status message shows
- [G-code commands](#g-code-commands)

## [bot]

```ini
[bot]
server: localhost
#   Address of Moonraker. Usually "localhost". Can include a port: "localhost:7125" talks to Moonraker directly,
#   without nginx (recommended, fewer 502/404 errors in the log), "192.168.0.19:7125" for a bot on another machine.
#port: 80
#   Moonraker port, used when "server" has no port in it. Default: 80.
bot_token: xxxxxxxxxx:xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
#   Bot token from @BotFather. Keep it secret. Can be moved to a secrets file, see [secrets].
chat_id: 0
#   ID of the chat the bot talks to; only this chat can control the printer. Can be moved to a secrets file.
#ssl: false
#   Use https/wss to connect to Moonraker. Default: false.
#ssl_verify: true
#   Verify the Moonraker certificate when ssl is enabled. Default: true.
#user:
#password:
#   Moonraker user and password, if Moonraker authorization is enabled. Can be moved to a secrets file.
#api_token:
#   Moonraker API key, as an alternative to user/password. Can be moved to a secrets file.
#api_url: https://api.telegram.org/bot
#   Telegram Bot API server. Change it only for your own Bot API server (allows uploads up to 2000 MB).
#socks_proxy:
#   SOCKS5 proxy for Telegram, e.g. 192.168.0.22:1080. Default: no proxy.
#max_upload_file_size: 50
#   new! Maximum size of files the bot sends to Telegram, MB. A time-lapse bigger than this is re-encoded with a lower
#   bitrate so that it fits. Default: 50 with api.telegram.org (the Telegram limit for bots, setting more is pointless),
#   2000 with a custom api_url.
#light_device:
#   Moonraker power device that switches the printer/chamber light. The bot can turn it on for photos, videos
#   and time-lapse frames, see light_control_timeout in [camera]. Default: none.
#power_device:
#   Moonraker power device of the printer, for the /power command and the power button. Default: none.
#services: klipper, moonraker
#   Services shown by the /services command, which can restart them. Default: klipper, moonraker.
#upload_path:
#   Folder, relative to the gcodes folder, where G-code files sent to the bot are saved. Default: the gcodes folder.
#debug: false
#   Verbose logging for troubleshooting. Default: false.
#log_parser: false
#   Accepted for compatibility, currently has no effect.
```

## [secrets]

Keeps credentials out of `telegram.conf`, e.g. if you back up or publish your config. Optional.

```ini
#[secrets]
#secrets_path: ~/printer_data/config/secrets.conf
#   Path to the secrets file, or to the folder containing secrets.conf.
```

The secrets file itself contains a `[secrets]` section with any of `bot_token`, `chat_id`, `user`, `password`,
`api_token` (described in [`[bot]`](#bot)). When a secrets file is found, these options in `[bot]` are ignored.

## [camera]

```ini
[camera]
host: http://localhost:8080/?action=stream
#   Camera stream address, the same as in your web interface. Without it there are no photos, videos or time-lapses.
#type: mjpeg
#   How the stream is read: mjpeg (crowsnest / ustreamer / mjpg-streamer, recommended), ffmpeg or opencv.
#   Default: mjpeg.
#host_snapshot:
#   Snapshot address for type mjpeg. Default: "host" with "stream" replaced by "snapshot".
#timestamp: true
#   new! Date and time of the shot in the bottom right corner of photos sent to the chat. For time-lapse frames
#   see timestamp in [timelapse]. Default: true.
#fps:
#   Stream frame rate, used for the /video command. Default: not set (15 is assumed for mjpeg).
#flip_vertically: false
#flip_horizontally: false
#   Flip the image. Default: false.
#rotate:
#   Rotate the image: 90_cw, 90_ccw or 180. Default: no rotation.
#fourcc: h264
#   Video codec for videos and time-lapses: h264 or mpeg4. Default: h264.
#threads: 2
#   Threads for image processing (opencv/ffmpeg types). Default: 2.
#video_duration: 5
#   Length of the /video clip, seconds. Default: 5.
#video_buffer_size: 2
#   Frame buffer for /video with opencv/ffmpeg types. Increase if videos come out shorter than video_duration
#   and you have free RAM. Default: 2.
#light_control_timeout: 0
#   If light_device is off, switch it on for the shot and wait this many seconds, so the camera can adjust; then
#   switch it off again. Default: 0 (the bot does not touch the light).
#picture_quality: high
#   JPEG quality of photos: high (95) or low (65). Default: high.
```

## [progress_notification]

Photo notifications with the progress during a print. Optional; can also be changed at runtime from G-code
(see [Interacting with Klipper](https://github.com/nlef/moonraker-telegram-bot/wiki/Interacting-with-klipper)).

```ini
#[progress_notification]
#percent: 0
#   Every N percent of progress. Default: 0 (off).
#height: 0
#   Every N mm of print height. Default: 0 (off).
#time: 0
#   Every N seconds of print time (recommended; keeps coming while paused). Default: 0 (off).
#groups:
#   Telegram groups that also receive notifications, e.g. -1001234567890, -1009876543210:12 (":12" = topic/thread).
#   Groups only receive notifications, they cannot control the printer. Default: none.
#group_only: false
#   Send notifications only to the groups, not to the personal chat. Default: false.
```

## [timelapse]

Optional; without this section there are no time-lapses. Can also be changed at runtime from G-code.

```ini
#[timelapse]
#basedir: ~/moonraker-telegram-bot-timelapse
#   Where frames and the video are kept while building. /tmp/timelapse keeps them in RAM and spares the SD card.
#copy_finished_timelapse_dir:
#   Folder to copy finished videos to (e.g. a network share). Default: not copied.
#save_oversized_dir:
#   new! Folder on the host for the full-size video when it is bigger than max_upload_file_size, e.g.
#   ~/printer_data/timelapse (with moonraker-timelapse installed, Fluidd/Mainsail show this folder and can download
#   from it). The copy is made before the video is shrunk to fit Telegram, and the chat caption shows where it is.
#   Default: empty (not saved).
#saved_videos_keep_days: 0
#saved_videos_max_size: 0
#   new! Clean-up of the videos the bot saves in copy_finished_timelapse_dir and save_oversized_dir: delete videos
#   older than this many days, and/or delete the oldest ones until each folder is at most this many MB. The newest
#   video is always kept, only .mp4 files are touched. Checked when the bot starts and after every time-lapse.
#   Default: 0 (off, nothing is deleted).
#cleanup: true
#   changed! Remove frames and the video when they are no longer needed. In the fork this also happens when the video
#   is too big for Telegram, sending is disabled or the print ends with an error; the video is kept only if it exists
#   nowhere else (not sent and not copied). If building the video fails, the frames are kept and the bot offers to
#   build it again on its next start. Leftovers untouched for a day are removed when the bot starts. Set to false to
#   keep everything. Default: true.
#height: 0
#   Take a frame every N mm of Z height. Default: 0 (off).
#time: 0
#   Take a frame every N seconds. Default: 0 (off).
#target_fps: 15
#   Frames per second of the video. Default: 15.
#limit_fps: false
#   Drop frames instead of raising fps above target_fps when max_lapse_duration is reached. Default: false.
#min_lapse_duration: 0
#max_lapse_duration: 0
#   Desired minimum/maximum video length, seconds (without last_frame_duration); fps is adjusted. Default: 0 (off).
#last_frame_duration: 5
#   How long the last frame is shown at the end of the video, seconds. Default: 5.
#video_width: 0
#   new! Maximum video width in pixels, the height follows. 0 = camera resolution. Smaller is faster to build and
#   gives a smaller file, e.g. 1280 or 1536. Default: 0.
#hardware_encoding: auto
#   new! Encode on an Intel GPU via VA-API: auto = when available, otherwise the CPU; off = CPU only.
#   Needs a VA-API driver and access to /dev/dri/renderD128, see the README. Default: auto.
#final_frame: true
#   new! When the print completes, wait until all end-gcode moves have finished and take one more frame, so the video
#   ends with the finished part and the head parked. Default: true.
#final_frame_position:
#   new! X,Y of your park position, e.g. 10,250. If set (and final_frame is true), the final frame is taken
#   the moment the head reaches it, before any later end-gcode moves such as lowering the bed. After that no more
#   frames are taken for this print. After "G28 X0 Y0" the head stays at the endstops, not at 0,0: use
#   position_endstop of [stepper_x] and [stepper_y] from printer.cfg. If the head never gets there, the frame is
#   taken after the end-gcode and the log says where the head stopped.
#   Default: empty (frame when the printer has fully stopped).
#timestamp: true
#   new! Date and time in the bottom right corner of every time-lapse frame, so the video shows when each moment
#   was printed. MJPEG cameras (type: mjpeg). Default: true.
#delete_status_message: false
#   new! Delete the print status message ("Finished printing" with the photo) once the time-lapse video is in the
#   chat, so the chat ends with the video. The message is kept if the video was not sent. Default: false.
#send_finished_lapse: true
#   Send the finished video to the chat. Default: true.
#after_lapse_gcode:
#   Macro or G-code to run after the video is built. Default: none.
#manual_mode: false
#   Only G-code commands control the time-lapse (start/stop/pause/create). Default: false.
#after_photo_gcode:
#   Macro or G-code to run after the "photo_and_gcode" command. Default: none.
#save_lapse_photos_as_images: false
#   opencv type only: also keep frames as image files. Default: false.
#raw_compressed:
#   Accepted for compatibility, currently has no effect.
```

## [telegram_ui]

```ini
#[telegram_ui]
#buttons: [status,pause,cancel,resume],[files,emergency,macros,shutdown]
#   Keyboard buttons, one [...] per row. Bot commands and your own macros (/MACRO_NAME, uppercase, up to 54 chars).
#   Default: [pause,cancel,resume],[status,files,macros],[fw_restart,emergency,shutdown,services].
#require_confirmation: logs, logs_upload, shutdown, restart, cancel, fw_restart, emergency, reboot, power, bot_restart
#   Commands/macros that ask for confirmation first. Also accepts "gcodes", "macros", "commands" for whole groups.
#pin_status_single_message: true
#   Pin the status message of the current print in the chat. Default: true.
#send_greeting_message: true
#   "Printer online on <IP>" when the bot starts. Default: true.
#progress_update_message: false
#   Extra "Status has been updated" message after every status update (deleted with the next one). Default: false.
#klippy_ready_message: false
#   new! "Klippy changed state to ready" after Klipper recovers from an error or shutdown. Error messages
#   themselves are always sent. Default: false.
#error_logs_hint: false
#   new! "Upload logs to analyzer /logs_upload" and "Send logs to chat /logs" under error messages. The commands
#   themselves are always available. Default: false.
#log_visualizer_hint: false
#   new! Link to the Klipper Log Visualizer (https://sineos.github.io) under error messages and in the /logs reply.
#   It draws graphs from klippy.log in your browser; the log is not uploaded anywhere. Default: false.
#silent_progress: false
#   Progress notifications without sound. Default: false.
#silent_commands: false
#   Replies to commands without sound. Default: false.
#silent_status: false
#   Status changes (error, idle, ...) without sound. Default: false.
#eta_source: slicer
#   Remaining time estimate: slicer or file. Default: slicer.
#include_macros_in_command_list: true
#   Offer macros in the chat command autocomplete (names up to 32 characters). Default: true.
#hidden_macros:
#   Macros to hide from the autocomplete, comma separated. Default: none.
#hidden_bot_commands:
#   Bot commands to hide from the autocomplete, e.g. bot_restart, video. Default: none.
#show_private_macros: false
#   Also offer macros starting with "_". Default: false.
#status_message_m117_update: false
#   Update the status message on M117. Default: false.
```

## [status_message_content]

What the status message (and `/status`) shows. Optional.

```ini
#[status_message_content]
#content: progress, height, filament_length, filament_weight, print_duration, eta, finish_time, m117_status, tgnotify_status, last_update_time
#   Lines of the message, remove the ones you don't need. Default: all of them.
#heaters: extruder, heater_bed
#   Heaters to show, names from the Klipper config. Default: none.
#sensors: mcu
#   Temperature sensors to show. Default: none.
#fans: part_fan
#   Fans to show. Default: none.
#moonraker_devices: light, psu
#   Moonraker power devices to show. Default: none.
```

## G-code commands

All G-code commands of the original bot work as described in
[Interacting with Klipper](https://github.com/nlef/moonraker-telegram-bot/wiki/Interacting-with-klipper)
(`RESPOND PREFIX=tgnotify ...`, `RESPOND PREFIX=timelapse MSG=photo`, runtime settings and so on). Added in the fork:

- **new!** `RESPOND PREFIX=timelapse MSG=final_frame` — take the final time-lapse frame right now, e.g. in your
  end macro after parking. After it no height-based frames and no automatic final frame are taken for this print.
  Needs `[respond]` in `printer.cfg`. An alternative to `final_frame_position` when you prefer to control it from a macro.
