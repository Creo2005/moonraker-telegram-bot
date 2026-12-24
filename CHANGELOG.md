# Changelog

Releases of the [Creo2005 fork](https://github.com/Creo2005/moonraker-telegram-bot). Since 2.2.0 this file is written
automatically from [Conventional Commits](https://www.conventionalcommits.org/); changes of the original bot up to 2.1.0
are in [changes.md](changes.md).

## [2.5.1](https://github.com/Creo2005/moonraker-telegram-bot/compare/v2.5.0...v2.5.1) (2026-12-24)


### Bug Fixes

* **timelapse:** take the final frame at final_frame_position in time ([075eea3](https://github.com/Creo2005/moonraker-telegram-bot/commit/075eea38cf2cb0dddaf282b815d7c9ef76fc2b54))

## [2.5.0](https://github.com/Creo2005/moonraker-telegram-bot/compare/v2.4.0...v2.5.0) (2026-12-08)


### Features

* **timelapse:** delete old saved videos by age or folder size ([1df86dd](https://github.com/Creo2005/moonraker-telegram-bot/commit/1df86dd4de42136e9da8e7d2ee230f96149e5b26))

## [2.4.0](https://github.com/Creo2005/moonraker-telegram-bot/compare/v2.3.0...v2.4.0) (2026-12-08)


### Features

* **timelapse:** keep the full-size video on the host when it is too big for Telegram ([2116e16](https://github.com/Creo2005/moonraker-telegram-bot/commit/2116e16e9ab201bd0872a6d2bf7abe3d948ed346))

## [2.3.0](https://github.com/Creo2005/moonraker-telegram-bot/compare/v2.2.0...v2.3.0) (2026-12-08)


### Features

* **timelapse:** delete the print status message after the time-lapse is sent ([1b9ac92](https://github.com/Creo2005/moonraker-telegram-bot/commit/1b9ac928617a6fb214df96c87a7ebb6070f9be53))

## [2.2.0](https://github.com/Creo2005/moonraker-telegram-bot/compare/v2.1.0...v2.2.0) (2026-12-04)

First release of the fork. All options are described in [CONFIG.md](CONFIG.md).

### Features

* **telegram:** python-telegram-bot 22.8, Pillow 13, websockets 17; the status photo and text are updated with one request, and a deleted status message is sent again
* **camera:** date and time of the shot in the bottom right corner of chat photos (`[camera] timestamp`)
* **timelapse:** date and time on every time-lapse frame (`[timelapse] timestamp`), placed correctly with rotate/flip
* **timelapse:** faster build with ffmpeg, encoding on Intel GPU via VA-API with CPU fallback (`hardware_encoding`)
* **timelapse:** `video_width` to scale the video down; videos bigger than the Telegram limit are re-encoded to fit (`[bot] max_upload_file_size`)
* **timelapse:** final frame after the end-gcode moves (`final_frame`), at the park position (`final_frame_position`) or from a macro (`RESPOND PREFIX=timelapse MSG=final_frame`)
* **timelapse:** no leftover frames or videos on disk; frames are kept if building the video fails, and the bot offers to build it again
* **telegram_ui:** service messages are options, off by default (`klippy_ready_message`, `error_logs_hint`), optional link to the Klipper Log Visualizer (`log_visualizer_hint`)
* **config:** on the first start telegram.conf gets the description of every option and the missing options commented out; the user's lines and comments are kept
* **install:** `scripts/switch_to_fork.sh` switches an existing install, including the `origin` in moonraker.conf

### Bug Fixes

* **notifications:** progress by height works with fractional steps such as 0.2 and below 1 mm
* **notifications:** status edits run in order; the percent shown is the one that triggered the update
* **timelapse:** all frames of a print go into one video, even if the file is reset (`SDCARD_RESET_FILE`, "Reset file" in Fluidd) or the same file is printed again
* **timelapse:** works with ffmpeg older than 5.1 (Debian 11 / Raspberry Pi OS Bullseye)
* **install:** works on Debian 13 / Ubuntu 24.04 (`libuv1t64`), on Python 3.9 and 3.10, and on a fresh system without a bot service

### Documentation

* README in English and Ukrainian, full option reference in CONFIG.md / CONFIG.uk.md
