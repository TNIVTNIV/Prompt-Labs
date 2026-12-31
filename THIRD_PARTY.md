# Компоненты сторонних разработчиков

[MIT](LICENSE) применяется к собственному коду и документации Prompt Labs. У зависимостей сохраняются их лицензии. В репозитории хранятся исходники приложения и сценарии получения зависимостей. Бинарные пакеты и веса модели в исходный архив не входят.

| Компонент | Для чего нужен | Сведения |
|---|---|---|
| CPython | Среда исполнения | [Python Software Foundation и включённые компоненты](https://docs.python.org/3.13/license.html) |
| Tcl/Tk | Оконный интерфейс через tkinter | [Лицензия Tk](https://github.com/tcltk/tk/blob/core-8-6-branch/license.terms) |
| SQLite | Локальная статистика | [Условия SQLite](https://www.sqlite.org/copyright.html) |
| NumPy | Векторные вычисления | [NumPy 2.3.3](https://github.com/numpy/numpy/blob/v2.3.3/LICENSE.txt). В бинарном пакете есть дополнительные уведомления |
| PyInstaller | Упаковка Windows EXE | [Лицензия и исключение для распространения](https://pyinstaller.org/en/stable/license.html) |
| sergeyzh/rubert-tiny-turbo | Поиск по смыслу | [Модель и лицензия MIT](https://huggingface.co/sergeyzh/rubert-tiny-turbo/tree/93769a3baad2b037e5c2e4312fccf6bcfe082bf1) |

[Пакет сборки](tools/package.py) добавляет в EXE файл `NOTICES.txt`. Список версий инструментов зафиксирован в [requirements-build.txt](requirements-build.txt). Исходные данные модели проходят проверку до преобразования. Сборщик загружает веса и словарь, не исполняет удалённый код модели.
