# Mini Printer X6h

Печать текста и фотографий на термопринтере X6h через Bluetooth LE в Linux. Ширина печати — 384 точки. Текст рисуется шрифтом на компьютере, поэтому можно печатать кириллицу.

## Установка

Понадобятся Python 3.11+, BlueZ, Bluetooth-адаптер с BLE и шрифт DejaVu Sans. На системах с `busctl` скрипт пытается явно выбрать BLE для устройств, поддерживающих также Bluetooth Classic.

```bash
git clone https://github.com/Xeforo/mini-printer-x6.git
cd mini-printer-x6
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

## Первый запуск

Включите принтер, отключите его от приложения на телефоне и найдите адрес в строке с именем `X6h`:

```bash
bluetoothctl --timeout 10 scan on
```

Замените адрес в примере своим. Сохраните его в локальном файле или передавайте через `--address`. Приоритет: `--address`, затем переменная `X6_ADDRESS`, затем `local/address.txt`.

```bash
mkdir -p local
echo 'AA:BB:CC:DD:EE:FF' > local/address.txt
.venv/bin/python printer.py --status
```

## Печать

```bash
.venv/bin/python printer.py 'Привет, мир!' --size 32
.venv/bin/python printer.py --image photo.jpg --preview preview.png
.venv/bin/python printer.py --image photo.jpg --energy 5000 --delay 10
```

`--preview` сохраняет PNG без подключения к принтеру. Фотографии масштабируются на всю ширину с сохранением пропорций. Для другого шрифта укажите `--font /путь/к/шрифту.ttf`.

| Параметр | Значения | По умолчанию |
| --- | --- | --- |
| `--energy` (E, нагрев) | 4000, 5000, 6000, 8000 | 5000 |
| `--delay` (D, задержка строки) | 10, 15, 30, 60 | 10 |

Для фотографий начните с E=5000. E=8000 — экспериментальная настройка для фото, при длительной печати возможен перегрев. Реальное влияние D зависит от прошивки. При тайм-ауте проверьте бумагу и статус перед повтором: принтер мог уже получить задание.

## Сравнение качества

```bash
.venv/bin/python calibrate.py photo.jpg
```

Скрипт сохраняет шесть полноразмерных PNG в `local/calibration/` и выводит команды для их печати. Сам он бумагу не расходует. В каждой паре 1 — Floyd–Steinberg, 2 — Atkinson. A — базовые настройки, B — меньший нагрев, C — увеличенная задержка. При печати используйте указанные в команде E и D: подпись на PNG сама по себе настройки не меняет.

## Проверка без принтера

```bash
.venv/bin/python -m unittest -v
```

Справка по [протоколу X6h](https://github.com/eigger/hass-catprinter/blob/main/docs/protocol.md). На других модификациях X6 набор команд и характеристики BLE могут отличаться.
