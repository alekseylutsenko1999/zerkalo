# ZERKALO на Linux VPS (xrdp + XFCE)

Проверено на Ubuntu 24.04.5, Python 3.12.3, xrdp 0.9.24, xfce4-session 4.18.
Основная платформа проекта — Windows 10/11; Linux-сессия нужна для запуска на сервере через удалённый рабочий стол.

## Быстрый путь

```bash
sudo apt-get update
sudo apt-get install -y python3-venv xvfb libxcb-cursor0 libxcb-icccm4 \
  libxcb-image0 libxcb-keysyms1 libxcb-randr0 libxcb-render-util0 \
  libxcb-shape0 libxcb-xinerama0 libxcb-xkb1 libxkbcommon-x11-0 libegl1 libgl1
sudo mkdir -p /opt/zerkalo
tar -xzf zerkalo.tar.gz -C /opt/zerkalo
cd /opt/zerkalo
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip setuptools wheel
.venv/bin/pip install -r requirements.txt
.venv/bin/python download_models.py
```

Модели `whisper-tiny` + `whisper-base` + `whisper-small` занимают около 680 МБ; venv — ещё около 1 ГБ. Это только диск, не ОЗУ.

## Запуск только со значка (без постоянного процесса)

`/opt/zerkalo/start-zerkalo.sh`:

```sh
#!/bin/sh
cd /opt/zerkalo || exit 1
exec /opt/zerkalo/.venv/bin/python /opt/zerkalo/main.py >/opt/zerkalo/data/desktop-start.log 2>&1
```

`~/Desktop/zerkalo.desktop`:

```ini
[Desktop Entry]
Version=1.0
Type=Application
Name=ZERKALO
Name[ru]=ZERKALO — переводчик
Comment=AI-переводчик экрана и созвонов
Exec=/opt/zerkalo/start-zerkalo.sh
Path=/opt/zerkalo
Icon=/opt/zerkalo/assets/zerkalo.ico
Terminal=false
StartupNotify=true
Categories=Utility;Office;
```

```bash
chmod 755 /root/Desktop/zerkalo.desktop /opt/zerkalo/start-zerkalo.sh
gio set /root/Desktop/zerkalo.desktop metadata::trusted true   # если есть gio
```

**Нет systemd-службы и нет autostart-файла.** Пока значок не нажат, процесса ZERKALO нет и он не занимает ОЗУ. Закрытие окна завершает приложение (закрываются воркеры Whisper и захват звука). Для работы native-значка нужна XFCE-сессия по xrdp (порт 3389); скопируйте тот же `.desktop` в `/root/.local/share/applications` для меню. `xdg-user-dir DESKTOP` для root должен быть `/root/Desktop`.

## Экранный перевод на Linux

На Windows окна приложения скрыты от собственного захвата через `WDA_EXCLUDEFROMCAPTURE`. В X11 этого атрибута нет, поэтому `ScreenPage` при `sys.platform != "win32"` использует хуки `ScreenEngine.set_capture_hooks`: перед `capture_monitor()` hover-overlay скрывается в GUI-потоке, а после снимка возвращается. Проверено на Xvfb: скриншот без overlay, затем `overlay.isVisible() == True`.

## Звук xrdp

Для микрофона и loopback нужен рабочий PulseAudio-совместимый сервер. В Ubuntu 24.04 ставятся `pipewire`, `pipewire-pulse`, `wireplumber` и уже имеющийся `pipewire-module-xrdp`; автозагрузка `/etc/xdg/autostart/pipewire-xrdp.desktop` подключает `xrdp-sink` и `xrdp-source`. В xrdp-сессии клиент должен разрешить **Remote audio → Microphone**.

У Ubuntu user-юниты PipeWire имеют `ConditionUser=!root`; для входа под root по xrdp они не стартуют. Для root-сессии сделайте личные копии юнитов без этой строки:

```bash
for u in pipewire.service pipewire.socket pipewire-pulse.service pipewire-pulse.socket wireplumber.service; do
  sed "/^ConditionUser=/d" /usr/lib/systemd/user/$u > /root/.config/systemd/user/$u
done
systemctl --user daemon-reload
systemctl --user start wireplumber.service pipewire.socket pipewire-pulse.socket
```

После подключения по RDP проверьте: `pactl list short sinks` → `xrdp-sink`, `pactl list short sources` → `xrdp-source`; `soundcard` покажет как loopback/микрофон. Вне живой xrdp-сессии может быть только `auto_null`.

## Отличия от Windows

- Глобальные `Ctrl+Alt+Z/C` зарегистрированы только на Windows (`hotkeys.py` проверяет `sys.platform`); на Linux UI не обещает эти клавиши. Остановить перевод можно кнопкой в главном окне.
- Трей зависит от панели XFCE (`QSystemTrayIcon.isSystemTrayAvailable()`). Если трея нет, приложение всё равно работает, а закрытие окна завершает процесс.
- На Linux используется X11 (xrdp/Xorg), не Wayland; Xvfb-тест подтверждает `mss` capture и создание окна.

## Проверка

```bash
cd /opt/zerkalo
QT_QPA_PLATFORM=offscreen .venv/bin/python -m unittest discover -s tests -p "test_*.py"
QT_QPA_PLATFORM=offscreen .venv/bin/python tests/smoke_core.py
xvfb-run -a -s "-screen 0 1280x1024x24" .venv/bin/python -c "from PySide6.QtWidgets import QApplication; from app.ui.main_window import MainWindow; a=QApplication([]); w=MainWindow(); w.show(); print("ok")"
```

Результат на VPS: 38 тестов OK (1 Windows-hotkey тест skipped), smoke OK (OCR/Whisper), реальный `main.py` через launcher дошёл до `app.window_shown`.