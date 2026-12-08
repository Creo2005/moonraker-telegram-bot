# moonraker-telegram-bot — форк Creo2005

[English](README.md) | **Українська**

Це форк [nlef/moonraker-telegram-bot](https://github.com/nlef/moonraker-telegram-bot), який автор більше не оновлює.
Усе, що описано в [оригінальній вікі](https://github.com/nlef/moonraker-telegram-bot/wiki), працює й тут.
Нижче — тільки те, що змінено або додано у форку.

**Усі параметри `telegram.conf`** — оригінальні й додані у форку (позначені `new!`) — описані в одному місці: [CONFIG.uk.md](CONFIG.uk.md).

## Що змінено

**Повідомлення в Telegram**
- Статус друку — одне повідомлення: фото й текст під ним оновлюються на місці одним запитом.
- Якщо статус-повідомлення видалити, бот надішле нове, а не перестане оновлювати статус.
- Сповіщення про прогрес за висотою (`[progress_notification] height`) працюють і з дробовими значеннями, як-от 0.2 чи 0.5, і нижче 1 мм; в оригінальному боті з такими значеннями вони не надходили взагалі.
- Службові повідомлення за замовчуванням вимкнені, їх можна увімкнути в конфігу (див. нижче):
  - «Klippy changed state to ready»;
  - підказки «Upload logs to analyzer /logs_upload» і «Send logs to chat /logs» у повідомленнях про помилки.
  Самі команди `/logs` і `/logs_upload` доступні завжди.
- Посилання на [Klipper Log Visualizer](https://sineos.github.io) від Sineos під повідомленнями про помилки і у відповіді на `/logs` (вмикається в конфігу).
  Він будує з `klippy.log` графіки (навантаження MCU, трафік, повтори пакетів, помилки CAN, температури, аварійні зупинки)
  і показує конфіг та рядки навколо зупинки. Лог обробляється у вашому браузері й нікуди не завантажується:
  отримайте `klippy.log` командою `/logs` і перетягніть його на сторінку.
- На фото в чаті й на кадрах таймлапсу в правому нижньому куті — дата й час знімка (вимикається, див. нижче).

**Таймлапс**
- Відео збирає ffmpeg напряму з JPEG-кадрів (для MJPEG-камер, тобто crowsnest / ustreamer / mjpg-streamer).
- На комп'ютерах з графікою Intel відео кодується на відеоядрі через VA-API (декодування JPEG, масштабування і H.264).
  Якщо відеоядро недоступне — автоматично на процесорі.
- Час збирання 100 кадрів 2048×1536 на HP Pro Tablet 10 (Atom Z3735F):

  | Як | Час |
  |---|---|
  | Оригінальний бот | 56 с |
  | Форк, процесор, повна роздільність | 16 с |
  | Форк, процесор, `video_width: 1536` | 8 с |
  | Форк, відеоядро, `video_width: 1536` | 4 с |
- Можна зменшити роздільність відео — ще швидше збирання і менший файл.
- Коли друк закінчено, бот чекає, доки завершаться всі рухи з кінцевого G-коду (паркування, опускання столу),
  і знімає ще один кадр — відео закінчується готовою деталлю і запаркованою головою. Раніше останній кадр
  знімався посеред цих рухів, і фінального вигляду у відео не було.
- Кадри й відео більше не накопичуються:
  - видаляються після відправки відео, а також коли відео завелике для Telegram, відправку вимкнено або друк завершився помилкою;
  - якщо зібрати відео не вдалося, кадри лишаються, і під час наступного старту бот запропонує зібрати таймлапс знову;
  - відео лишається тільки якщо воно більше ніде не збереглося (не відправлене і не скопійоване в `copy_finished_timelapse_dir`);
  - залишки після збоїв і вимкнень живлення, які не змінювались понад добу, видаляються при старті бота.
- Якщо відео більше за ліміт Telegram (`max_upload_file_size`, 50 МБ для звичайних ботів), бот перекодовує його
  з меншим бітрейтом, щоб влізло, і надсилає, замість повідомлення «filesize restriction».

**Під капотом**
- python-telegram-bot 22.8, Pillow 13, websockets 17 та інші свіжі залежності на Python 3.11+.
  На Python 3.9 і 3.10 (Debian 11, Ubuntu 22.04) ставляться найновіші версії, які їх ще підтримують.
- Обриви Wi-Fi/DNS пишуться в лог одним рядком замість повного трасування.
- Таймлапси збираються й зі старішим ffmpeg (у Debian 11 / Raspberry Pi OS Bullseye — версія 4.3).
- Усі кадри друку потрапляють в один таймлапс, навіть якщо кінцевий G-код скидає ім'я файлу (`SDCARD_RESET_FILE`) або той самий файл друкується повторно; раніше у відео могли опинитися лише останні кадри.
- `install.sh` працює на Debian 13 / Ubuntu 24.04 (там `libuv1` перейменовано на `libuv1t64`) і на старіших системах.

## Нові параметри `telegram.conf`

Тут коротко; повний опис усіх параметрів — у [CONFIG.uk.md](CONFIG.uk.md).

```ini
[bot]
# Ліміт розміру файлів, які бот надсилає в Telegram, МБ. Більший таймлапс перекодовується, щоб влізти.
# За замовчуванням: 50 для api.telegram.org (ліміт Telegram для ботів), 2000 для власного Bot API сервера (api_url)
max_upload_file_size: 50

[telegram_ui]
# «Klippy changed state to ready» після того, як Klipper оговтався від помилки. За замовчуванням: false
klippy_ready_message: false
# «Upload logs to analyzer /logs_upload» / «Send logs to chat /logs» під повідомленнями про помилки. За замовчуванням: false
error_logs_hint: false
# Посилання на Klipper Log Visualizer (https://sineos.github.io) під повідомленнями про помилки і у відповіді на /logs. За замовчуванням: false
log_visualizer_hint: false

[camera]
# Дата й час знімка на фото в чаті (правий нижній кут). За замовчуванням: true
timestamp: true

[timelapse]
# Максимальна ширина відео таймлапсу в пікселях, висота — пропорційно.
# 0 = як у камери (за замовчуванням). Наприклад 1280 або 1536.
video_width: 1280
# Кодування на відеоядрі Intel (VA-API): auto — якщо доступне, інакше процесор; off — тільки процесор.
# За замовчуванням: auto
hardware_encoding: auto
# Додатковий кадр після закінчення друку, коли голова вже запаркована. За замовчуванням: true
final_frame: true
# X,Y, де знімати фінальний кадр (див. нижче). За замовчуванням: порожньо
final_frame_position:
# Дата й час на кожному кадрі таймлапсу (MJPEG-камери). За замовчуванням: true
timestamp: true
# Видаляти повідомлення про перебіг друку, щойно відео таймлапсу з'явилося в чаті. За замовчуванням: false
delete_status_message: false
# Папка для повнорозмірного відео, якщо воно більше за max_upload_file_size, напр. ~/printer_data/timelapse.
# За замовчуванням: порожньо (не зберігати)
save_oversized_dir:
# Видаляти збережені відео (copy_finished_timelapse_dir, save_oversized_dir), старші за N днів / понад N МБ на папку.
# Найновіше лишається завжди. За замовчуванням: 0 (вимкнено)
saved_videos_keep_days: 0
saved_videos_max_size: 0
```

> **Звідки 50 МБ.** Це ліміт Telegram для ботів, а не для груп чи каналів. Людина може надіслати в групу файл до 2 ГБ
> (з Premium — до 4 ГБ), а бот через офіційний сервер `api.telegram.org` — тільки до 50 МБ: більший файл Telegram відхиляє.
> Тому ставити `max_upload_file_size` більше 50 без власного сервера немає сенсу — бот надішле файл, а Telegram його не прийме.
> Підняти ліміт до 2000 МБ можна лише власним [Telegram Bot API сервером](https://github.com/tdlib/telegram-bot-api)
> (параметр `api_url` у `[bot]`).

### Фінальний кадр у точці паркування

Якщо після паркування кінцевий G-код ще щось робить (наприклад, опускає стіл або знову рухає голову), вкажіть точку паркування.
Коли файл дочитано до кінця, бот стежить за реальним положенням голови і знімає фінальний кадр, щойно голова туди приїде.
Після цього для цього друку кадри більше не знімаються, тож подальші рухи у відео не потрапляють:

```ini
[timelapse]
# X,Y вашого PARK. Порожньо (за замовчуванням) = фінальний кадр, коли принтер повністю зупиниться.
final_frame_position: 10,250
```

Або макрос може сам попросити фінальний кадр: `RESPOND PREFIX=timelapse MSG=final_frame` (потрібна секція `[respond]`).

### Кодування на відеоядрі (Intel, VA-API)

Потрібен драйвер VA-API і доступ користувача, від якого працює бот, до `/dev/dri/renderD128`:

```bash
sudo apt install i965-va-driver   # старі Intel (Atom Bay Trail, Core до 8-го покоління); для новіших — intel-media-va-driver
sudo usermod -aG render $USER
sudo reboot
```

Чи працює — видно в `telegram.log` після першого таймлапсу: `Time-lapse encoded with vaapi`.
`vaapi-encode` означає, що на відеоядрі тільки кодування, а `cpu` — що відеоядро недоступне.

### Raspberry Pi та Orange Pi

Кодування на відеоядрі у форку зараз працює тільки через VA-API, тобто на x86 з графікою Intel (і AMD).
На одноплатниках ARM бот **сам** збирає відео на процесорі — нічого налаштовувати не треба, таймлапс працює як і раніше,
тільки швидше за оригінальний бот (ffmpeg читає JPEG напряму).

Щоб прискорити збирання на одноплатнику, зменште відео — це дає найбільший виграш:

```ini
[timelapse]
video_width: 1280
```

Що з апаратним кодуванням на популярних платах:

| Плата | Апаратний H.264-кодер | У форку |
|---|---|---|
| Raspberry Pi 5 | **немає** — Raspberry Pi 5 кодує H.264 тільки програмно (libx264) | процесор (4 ядра Cortex-A76 справляються добре) |
| Raspberry Pi 4 / 3 / Zero 2 W | є, у ffmpeg це `h264_v4l2m2m` | поки процесор |
| Orange Pi 5 / 5 Plus / 3B та інші на Rockchip (RK3588, RK3566) | є (MPP), але звичайний ffmpeg його не вміє — потрібна збірка [ffmpeg-rockchip](https://github.com/nyanmisaka/ffmpeg-rockchip) з кодером `h264_rkmpp` | поки процесор |
| Orange Pi Zero / 3 та інші на Allwinner (H3, H6, H616, H618) | для ffmpeg практично недоступний | процесор |

Якщо у вас Raspberry Pi 4 або Orange Pi на Rockchip і хочете апаратне кодування — напишіть в Issues,
підтримку `h264_v4l2m2m` / `h264_rkmpp` можна додати, але її треба перевірити на реальній платі.
Подивитися, які кодери є у вашому ffmpeg: `ffmpeg -hide_banner -encoders | grep -E "v4l2m2m|rkmpp|vaapi"`.

Корисні наявні параметри, щоб бот не засмічував чат:

```ini
[bot]
# напряму в Moonraker, без nginx (менше помилок 502/404 у лозі)
server: localhost:7125

[telegram_ui]
# без "Printer online on ..." після старту бота
send_greeting_message: false
# не закріплювати повідомлення зі статусом
pin_status_single_message: false
# без "Status has been updated" після кожного оновлення статусу
progress_update_message: false
```

## Встановлення з нуля

```bash
cd ~
git clone https://github.com/Creo2005/moonraker-telegram-bot.git
./moonraker-telegram-bot/scripts/install.sh
```

Далі налаштування `telegram.conf`: усі параметри описані в [CONFIG.uk.md](CONFIG.uk.md).

## Перехід з оригінального бота на цей форк

```bash
cd ~/moonraker-telegram-bot
git remote set-url origin https://github.com/Creo2005/moonraker-telegram-bot.git
git fetch origin
git reset --hard origin/master
./scripts/switch_to_fork.sh
```

`switch_to_fork.sh` ставить Python-залежності, міняє `origin` у секції `[update_manager moonraker-telegram-bot]`
файлу `~/printer_data/config/moonraker.conf` на цей форк (спершу робить копію файлу) і перезапускає Moonraker та бота.
Якщо `moonraker.conf` лежить деінде, передайте шлях: `./scripts/switch_to_fork.sh /шлях/до/moonraker.conf`.

> Замінити тільки git remote недостатньо: поки в `moonraker.conf` як `origin` вказано оригінальний репозиторій,
> Fluidd/Mainsail показують оригінал, а кнопка «Recover» там повертає бота на оригінальний код.

`git reset --hard` прибирає локальні правки коду бота, налаштування в `~/printer_data/config` не зачіпаються.

## Оновлення через Fluidd / Mainsail

У `moonraker.conf` вкажіть форк як джерело оновлень:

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

Після зміни перезапустіть Moonraker: `sudo systemctl restart moonraker`.

Під час першого старту після оновлення бот один раз доповнює `telegram.conf` описами ваших параметрів і всіма відсутніми параметрами (закоментованими): ваші рядки й коментарі лишаються, а старий файл зберігається як `telegram.conf.bak-<дата>-<час>`. Докладно — в [CONFIG.uk.md](CONFIG.uk.md).

Оригінальний README автора — в [англійській версії](README.md) (внизу, під спойлером).
