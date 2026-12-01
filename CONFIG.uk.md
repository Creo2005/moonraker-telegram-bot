# telegram.conf — повний опис налаштувань

[English](CONFIG.md) | **Українська**

Тут описані всі параметри, які розуміє бот, зі значеннями за замовчуванням. Позначка **`new!`** — параметр додано
у форку, **`changed!`** — працює інакше, ніж в оригінальному боті. Решта працює так само, як в
[оригінальному боті](https://github.com/nlef/moonraker-telegram-bot).

Файл лежить у папці конфігів Klipper (зазвичай `~/printer_data/config/telegram.conf`). Для параметрів, яких
у файлі немає, діють значення за замовчуванням. Блоки нижче можна копіювати у файл як є; щоб задати параметр,
приберіть `#` перед ним.

**Оновлення наявного конфігу.** Під час першого старту після оновлення бот один раз переписує `telegram.conf`,
щоб у ньому були всі параметри з цієї сторінки:
- старий файл лишається поруч як `telegram.conf.bak-<дата>-<час>`;
- усі параметри, які ви задавали, переносяться зі своїми значеннями, решта — закоментовані, зі значенням
  за замовчуванням і описом, тож нові параметри (`new!`) видно прямо у файлі;
- параметри, яких бот не знає, переносяться як є; секції `[include ...]` і самі підключені файли не змінюються;
- бот надсилає в чат повідомлення з назвою бекапу і списком нових параметрів.

Файл переписується лише раз (у ньому з'являється рядок `# layout: full-v1`), далі ваші правки ніхто не чіпає.
Коментарі зі старого файлу лишаються тільки в бекапі. Опис параметрів у новому файлі англійською; щоб отримати
його українською (або переписати файл ще раз), виконайте:

```bash
~/moonraker-telegram-bot-env/bin/python ~/moonraker-telegram-bot/bot/config_upgrade.py -c ~/printer_data/config/telegram.conf --lang uk --force
sudo systemctl restart moonraker-telegram-bot
```

## Що нового або зміненого у форку

| Секція | Параметр | |
|---|---|---|
| `[bot]` | [`max_upload_file_size`](#bot) | **new!** ліміт Telegram; більший таймлапс перекодовується, щоб влізти |
| `[camera]` | [`timestamp`](#camera) | **new!** дата й час на фото в чаті |
| `[timelapse]` | [`video_width`](#timelapse) | **new!** зменшення відео таймлапсу |
| `[timelapse]` | [`hardware_encoding`](#timelapse) | **new!** кодування на відеоядрі Intel (VA-API) |
| `[timelapse]` | [`final_frame`](#timelapse) | **new!** додатковий кадр після друку із запаркованою головою |
| `[timelapse]` | [`final_frame_position`](#timelapse) | **new!** фінальний кадр, щойно голова в точці паркування |
| `[timelapse]` | [`cleanup`](#timelapse) | **changed!** прибирає й після завеликого відео та помилки друку; якщо збирання не вдалося, кадри лишаються |
| `[telegram_ui]` | [`klippy_ready_message`](#telegram_ui) | **new!** «Klippy changed state to ready» — за замовчуванням вимкнено |
| `[telegram_ui]` | [`error_logs_hint`](#telegram_ui) | **new!** підказки `/logs_upload` і `/logs` під помилками — вимкнено |
| `[telegram_ui]` | [`log_visualizer_hint`](#telegram_ui) | **new!** посилання на Klipper Log Visualizer — вимкнено |
| G-код | [`RESPOND PREFIX=timelapse MSG=final_frame`](#g-код-команди) | **new!** фінальний кадр таймлапсу з макросу |

## Зміст

- [`[bot]`](#bot) — з'єднання з Moonraker і Telegram
- [`[secrets]`](#secrets) — облікові дані в окремому файлі
- [`[camera]`](#camera) — камера, фото й відео
- [`[progress_notification]`](#progress_notification) — сповіщення про прогрес друку
- [`[timelapse]`](#timelapse) — таймлапс
- [`[telegram_ui]`](#telegram_ui) — поведінка в чаті, кнопки й повідомлення
- [`[status_message_content]`](#status_message_content) — що показує статус-повідомлення
- [G-код команди](#g-код-команди)

## [bot]

```ini
[bot]
server: localhost
#   Адреса Moonraker. Зазвичай "localhost". Можна з портом: "localhost:7125" — напряму в Moonraker, без nginx
#   (рекомендовано, менше помилок 502/404 у лозі), "192.168.0.19:7125" — якщо бот на іншій машині.
#port: 80
#   Порт Moonraker, якщо в "server" порт не вказано. За замовчуванням: 80.
bot_token: xxxxxxxxxx:xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
#   Токен бота від @BotFather. Тримайте в секреті. Можна винести в окремий файл, див. [secrets].
chat_id: 0
#   ID чату, з яким працює бот; тільки з цього чату можна керувати принтером. Можна винести в окремий файл.
#ssl: false
#   З'єднання з Moonraker через https/wss. За замовчуванням: false.
#ssl_verify: true
#   Перевіряти сертифікат Moonraker, якщо ssl увімкнено. За замовчуванням: true.
#user:
#password:
#   Логін і пароль Moonraker, якщо в ньому увімкнена авторизація. Можна винести в окремий файл.
#api_token:
#   API-ключ Moonraker замість логіна й пароля. Можна винести в окремий файл.
#api_url: https://api.telegram.org/bot
#   Сервер Telegram Bot API. Міняти лише для власного Bot API сервера (дозволяє файли до 2000 МБ).
#socks_proxy:
#   SOCKS5-проксі для Telegram, напр. 192.168.0.22:1080. За замовчуванням: без проксі.
#max_upload_file_size: 50
#   new! Максимальний розмір файлів, які бот надсилає в Telegram, МБ. Більший таймлапс перекодовується з меншим
#   бітрейтом, щоб влізти. За замовчуванням: 50 з api.telegram.org (ліміт Telegram для ботів, більше ставити марно),
#   2000 з власним api_url.
#light_device:
#   Пристрій живлення Moonraker, що вмикає світло принтера/камери. Бот вмикає його для фото, відео й кадрів
#   таймлапсу. За замовчуванням: немає.
#power_device:
#   Пристрій живлення Moonraker для принтера — для команди /power і кнопки живлення. За замовчуванням: немає.
#services: klipper, moonraker
#   Служби в команді /services, які можна перезапустити. За замовчуванням: klipper, moonraker.
#upload_path:
#   Папка (відносно папки gcodes), куди зберігаються G-код файли, надіслані боту. За замовчуванням: папка gcodes.
#debug: false
#   Детальний лог для пошуку проблем. За замовчуванням: false.
#log_parser: false
#   Приймається для сумісності, зараз ні на що не впливає.
```

## [secrets]

Дозволяє тримати облікові дані окремо від `telegram.conf`, наприклад якщо робите бекап або публікуєте конфіг.
Необов'язкова.

```ini
#[secrets]
#secrets_path: ~/printer_data/config/secrets.conf
#   Шлях до файлу з секретами або до папки, де лежить secrets.conf.
```

Сам файл секретів містить секцію `[secrets]` з будь-якими з `bot_token`, `chat_id`, `user`, `password`, `api_token`
(описані в [`[bot]`](#bot)). Якщо файл секретів знайдено, ці параметри в `[bot]` ігноруються.

## [camera]

```ini
[camera]
host: http://localhost:8080/?action=stream
#   Адреса потоку камери, така сама, як у веб-інтерфейсі. Без неї немає фото, відео й таймлапсів.
#type: mjpeg
#   Як читати потік: mjpeg (crowsnest / ustreamer / mjpg-streamer, рекомендовано), ffmpeg або opencv.
#   За замовчуванням: mjpeg.
#host_snapshot:
#   Адреса знімка для type mjpeg. За замовчуванням: "host", де "stream" замінено на "snapshot".
#timestamp: true
#   new! Дата й час знімка в правому нижньому куті фото, які бот надсилає в чат (не на кадрах таймлапсу).
#   За замовчуванням: true.
#fps:
#   Частота кадрів потоку, для команди /video. За замовчуванням: не задано (для mjpeg береться 15).
#flip_vertically: false
#flip_horizontally: false
#   Віддзеркалити зображення. За замовчуванням: false.
#rotate:
#   Повернути зображення: 90_cw, 90_ccw або 180. За замовчуванням: без повороту.
#fourcc: h264
#   Кодек для відео й таймлапсів: h264 або mpeg4. За замовчуванням: h264.
#threads: 2
#   Потоки для обробки зображень (типи opencv/ffmpeg). За замовчуванням: 2.
#video_duration: 5
#   Тривалість відео за командою /video, секунд. За замовчуванням: 5.
#video_buffer_size: 2
#   Буфер кадрів для /video з типами opencv/ffmpeg. Збільште, якщо відео коротші за video_duration і є вільна
#   пам'ять. За замовчуванням: 2.
#light_control_timeout: 0
#   Скільки секунд чекати після ввімкнення світла перед знімком, щоб камера підлаштувалась. За замовчуванням: 0.
#picture_quality: high
#   Якість JPEG фото: high (95) або low (65). За замовчуванням: high.
```

## [progress_notification]

Сповіщення з фото про прогрес друку. Необов'язкова; можна міняти й під час друку з G-коду
(див. [Interacting with Klipper](https://github.com/nlef/moonraker-telegram-bot/wiki/Interacting-with-klipper)).

```ini
#[progress_notification]
#percent: 0
#   Кожні N відсотків прогресу. За замовчуванням: 0 (вимкнено).
#height: 0
#   Кожні N мм висоти друку. За замовчуванням: 0 (вимкнено).
#time: 0
#   Кожні N секунд друку (рекомендовано; приходять і під час паузи). За замовчуванням: 0 (вимкнено).
#groups:
#   Telegram-групи, які теж отримують сповіщення, напр. -1001234567890, -1009876543210:12 (":12" — тема/гілка).
#   Групи лише отримують сповіщення, керувати принтером з них не можна. За замовчуванням: немає.
#group_only: false
#   Надсилати сповіщення тільки в групи, не в особистий чат. За замовчуванням: false.
```

## [timelapse]

Необов'язкова; без цієї секції таймлапсів немає. Можна міняти й під час друку з G-коду.

```ini
#[timelapse]
#basedir: ~/moonraker-telegram-bot-timelapse
#   Де лежать кадри й відео під час збирання. /tmp/timelapse тримає їх в оперативній пам'яті й береже SD-карту.
#copy_finished_timelapse_dir:
#   Папка, куди копіювати готові відео (наприклад, мережева). За замовчуванням: не копіювати.
#cleanup: true
#   changed! Видаляти кадри й відео, коли вони більше не потрібні. У форку це відбувається й тоді, коли відео
#   завелике для Telegram, відправку вимкнено або друк закінчився помилкою; відео лишається, тільки якщо воно
#   більше ніде не збереглося (не надіслане і не скопійоване). Якщо зібрати відео не вдалося, кадри лишаються,
#   і під час наступного старту бот запропонує зібрати його знову. Залишки, які не змінювались понад добу,
#   видаляються при старті бота. false — нічого не видаляти. За замовчуванням: true.
#height: 0
#   Кадр кожні N мм висоти Z. За замовчуванням: 0 (вимкнено).
#time: 0
#   Кадр кожні N секунд. За замовчуванням: 0 (вимкнено).
#target_fps: 15
#   Кадрів за секунду у відео. За замовчуванням: 15.
#limit_fps: false
#   Пропускати кадри замість підвищення fps вище target_fps, коли досягнуто max_lapse_duration. За замовчуванням: false.
#min_lapse_duration: 0
#max_lapse_duration: 0
#   Бажана мінімальна/максимальна тривалість відео, секунд (без last_frame_duration); fps підлаштовується.
#   За замовчуванням: 0 (вимкнено).
#last_frame_duration: 5
#   Скільки секунд показувати останній кадр у кінці відео. За замовчуванням: 5.
#video_width: 0
#   new! Максимальна ширина відео в пікселях, висота пропорційно. 0 = як у камери. Менше — швидше збирання
#   і менший файл, напр. 1280 або 1536. За замовчуванням: 0.
#hardware_encoding: auto
#   new! Кодування на відеоядрі Intel через VA-API: auto — якщо доступне, інакше процесор; off — тільки процесор.
#   Потрібен драйвер VA-API і доступ до /dev/dri/renderD128, див. README. За замовчуванням: auto.
#final_frame: true
#   new! Коли друк закінчено, дочекатися завершення всіх рухів кінцевого G-коду і зняти ще один кадр — відео
#   закінчується готовою деталлю і запаркованою головою. За замовчуванням: true.
#final_frame_position:
#   new! X,Y вашої точки паркування, напр. 10,250. Якщо задано (і final_frame: true), фінальний кадр знімається,
#   щойно голова туди приїде, до подальших рухів кінцевого G-коду (наприклад, опускання столу). Після цього кадри
#   для цього друку більше не знімаються. За замовчуванням: порожньо (кадр, коли принтер повністю зупиниться).
#send_finished_lapse: true
#   Надсилати готове відео в чат. За замовчуванням: true.
#after_lapse_gcode:
#   Макрос або G-код після збирання відео. За замовчуванням: немає.
#manual_mode: false
#   Таймлапсом керують лише G-код команди (start/stop/pause/create). За замовчуванням: false.
#after_photo_gcode:
#   Макрос або G-код після команди "photo_and_gcode". За замовчуванням: немає.
#save_lapse_photos_as_images: false
#   Тільки для типу opencv: зберігати кадри ще й файлами-зображеннями. За замовчуванням: false.
#raw_compressed:
#   Приймається для сумісності, зараз ні на що не впливає.
```

## [telegram_ui]

```ini
#[telegram_ui]
#buttons: [status,pause,cancel,resume],[files,emergency,macros,shutdown]
#   Кнопки клавіатури, кожен [...] — рядок. Команди бота і ваші макроси (/НАЗВА_МАКРОСУ, великими, до 54 символів).
#   За замовчуванням: [pause,cancel,resume],[status,files,macros],[fw_restart,emergency,shutdown,services].
#require_confirmation: logs, logs_upload, shutdown, restart, cancel, fw_restart, emergency, reboot, power, bot_restart
#   Команди/макроси, які спершу питають підтвердження. Також можна "gcodes", "macros", "commands" для цілих груп.
#pin_status_single_message: true
#   Закріплювати в чаті статус-повідомлення поточного друку. За замовчуванням: true.
#send_greeting_message: true
#   «Printer online on <IP>» при старті бота. За замовчуванням: true.
#progress_update_message: false
#   Додаткове «Status has been updated» після кожного оновлення статусу (видаляється з наступним). За замовчуванням: false.
#klippy_ready_message: false
#   new! «Klippy changed state to ready» після того, як Klipper оговтався від помилки чи зупинки. Самі повідомлення
#   про помилки надсилаються завжди. За замовчуванням: false.
#error_logs_hint: false
#   new! «Upload logs to analyzer /logs_upload» і «Send logs to chat /logs» під повідомленнями про помилки. Самі
#   команди доступні завжди. За замовчуванням: false.
#log_visualizer_hint: false
#   new! Посилання на Klipper Log Visualizer (https://sineos.github.io) під помилками і у відповіді на /logs.
#   Він малює графіки з klippy.log у вашому браузері; лог нікуди не завантажується. За замовчуванням: false.
#silent_progress: false
#   Сповіщення про прогрес без звуку. За замовчуванням: false.
#silent_commands: false
#   Відповіді на команди без звуку. За замовчуванням: false.
#silent_status: false
#   Зміни стану (помилка, простій тощо) без звуку. За замовчуванням: false.
#eta_source: slicer
#   Оцінка часу, що лишився: slicer або file. За замовчуванням: slicer.
#include_macros_in_command_list: true
#   Пропонувати макроси в підказках команд чату (назви до 32 символів). За замовчуванням: true.
#hidden_macros:
#   Макроси, які не показувати в підказках, через кому. За замовчуванням: немає.
#hidden_bot_commands:
#   Команди бота, які не показувати в підказках, напр. bot_restart, video. За замовчуванням: немає.
#show_private_macros: false
#   Показувати й макроси, що починаються з "_". За замовчуванням: false.
#status_message_m117_update: false
#   Оновлювати статус-повідомлення по M117. За замовчуванням: false.
```

## [status_message_content]

Що показує статус-повідомлення (і `/status`). Необов'язкова.

```ini
#[status_message_content]
#content: progress, height, filament_length, filament_weight, print_duration, eta, finish_time, m117_status, tgnotify_status, last_update_time
#   Рядки повідомлення, приберіть зайві. За замовчуванням: усі.
#heaters: extruder, heater_bed
#   Нагрівачі, назви з конфігу Klipper. За замовчуванням: немає.
#sensors: mcu
#   Датчики температури. За замовчуванням: немає.
#fans: part_fan
#   Вентилятори. За замовчуванням: немає.
#moonraker_devices: light, psu
#   Пристрої живлення Moonraker. За замовчуванням: немає.
```

## G-код команди

Усі G-код команди оригінального бота працюють, як описано в
[Interacting with Klipper](https://github.com/nlef/moonraker-telegram-bot/wiki/Interacting-with-klipper)
(`RESPOND PREFIX=tgnotify ...`, `RESPOND PREFIX=timelapse MSG=photo`, зміна налаштувань під час друку тощо).
Додано у форку:

- **new!** `RESPOND PREFIX=timelapse MSG=final_frame` — зняти фінальний кадр таймлапсу зараз, наприклад у кінцевому
  макросі після паркування. Після нього для цього друку не знімаються ні кадри за висотою, ні автоматичний фінальний
  кадр. Потрібна секція `[respond]` у `printer.cfg`. Альтернатива `final_frame_position`, якщо зручніше керувати з макросу.
