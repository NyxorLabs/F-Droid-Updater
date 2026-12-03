# F-Droid Updater 2.0.0 Stable

## Русский

F-Droid Updater — независимое приложение для автоматического обновления собственного репозитория Android-приложений, совместимого с клиентами F-Droid.

- Автоматическое получение APK из настроенных источников с сохранением оригинальных подписей разработчиков.
- Проверка обновлений и подписей, в том числе опциональная проверка OpenPGP.
- Формирование подписанного репозитория, атомарная публикация, хранение версий и контролируемая очистка.
- Веб-каталог на русском и английском языках, оформление репозитория, QR-код и ссылка для подключения.
- Docker Compose и миграция существующего репозитория с сохранением ключей подписи.

### Установка

Исходный код и сборочные файлы доступны для версии 2.0.0. Готовые контейнеры Stable ещё не опубликованы; команды установки по digest будут добавлены после публикации проверенных образов. Не заменяйте существующие ключи и данные при миграции.

### Лицензия и исходники

Собственный код проекта — GPL-3.0-only. Сторонние компоненты сохраняют свои лицензии. Инструкция получения исходников и лицензионные материалы находятся во вложениях этого релиза: SOURCE-ACCESS-2.0.0.md.

## English

F-Droid Updater is an independent application for automatically maintaining an Android app repository compatible with F-Droid clients.

- Automated APK retrieval from configured sources, preserving original developer signatures.
- Update and signature verification, including optional OpenPGP verification.
- Signed repository indexes, atomic publication, retention and guarded cleanup.
- Russian and English web catalog, repository branding, QR code and connection link.
- Docker Compose and migration of an existing repository while preserving signing keys.

### Installation

The 2.0.0 project source and build files are available. Stable container images have not yet been published; digest-pinned installation instructions will follow promotion of the tested images. Preserve your existing signing keys and repository data during migration.

### License and source

Project-owned code is GPL-3.0-only. Third-party components retain their own licenses. See SOURCE-ACCESS-2.0.0.md and the attached source and notice materials.

## Build and security information / Сборка и безопасность

Tested revision: [71d28f7459d967338d031c47e01bea6c703181a1](https://github.com/NyxorLabs/F-Droid-Updater/tree/71d28f7459d967338d031c47e01bea6c703181a1).
[Stable CI](https://github.com/NyxorLabs/F-Droid-Updater/actions/runs/47112717242) passed. The recorded security scan reported 197 HIGH and 15 CRITICAL updater findings; the available-fix gate passed at build time. This does not imply a vulnerability-free image.

F-Droid Updater is an independent project, not an official F-Droid service. Operators are responsible for the rights and applicable license terms of any mirrored APKs.
