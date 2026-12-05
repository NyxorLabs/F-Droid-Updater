"""Request-local language selection for administration."""
from contextvars import ContextVar
from urllib.parse import parse_qs

LANG = ContextVar("admin_language", default="en")
RU = {
    "All releases (Stable, Alpha, Beta, RC and others)": "Все релизы (Stable, Alpha, Beta, RC и другие)",
    "Select which releases to use for automatic updates. APKs are shown from the newest release in the chosen channel. Fixed release opens the history instead.": "Выберите, какие релизы использовать для автоматического обновления. Будут показаны APK актуального релиза выбранного канала. Для конкретной версии откроется история релизов.",
    "Update channel changed; select APKs again": "Канал обновлений изменился. Выберите APK заново.",
    "Stable releases only": "Только стабильные релизы",
    "Pre-releases only (Pre-release)": "Только предварительные релизы (Pre-release)",
    "All published releases": "Все опубликованные релизы",
    "Fixed release": "Конкретная версия",
    "Update channel": "Канал обновлений",
    "Release tag (fixed version only)": "Тег релиза (для конкретной версии)",
    "Changing the channel never downgrades a published APK.": "Смена канала не понижает уже опубликованную версию APK.",
    "Find releases": "Найти APK / релизы",
    "Release history": "История релизов",
    "Page": "Страница",
    "Previous page": "Предыдущая страница",
    "Next page": "Следующая страница",
    "Pre-release": "Предварительный релиз",
    "Stable release": "Стабильный релиз",
    "No published releases on this page.": "На этой странице нет опубликованных релизов.",
    "Fixed release follows the selected tag. Automatic channels follow new releases; published APKs are never downgraded.": "Конкретная версия закрепляет выбранный тег. Автоматические каналы следят за новыми релизами; понижение опубликованной версии запрещено.",
    "Invalid release channel": "Некорректный канал обновлений",
    "A valid release tag is required for a fixed version": "Укажите корректный тег конкретной версии",
    "Release tag is only allowed for a fixed version": "Тег доступен только для конкретной версии",
    "Invalid release page": "Некорректная страница релизов",
    "Invalid release tag": "Некорректный тег релиза",
    "Invalid GitHub release list": "Некорректный список релизов GitHub",
    "No published release in the selected channel within the search limit": "В пределах поиска нет опубликованного релиза выбранного канала",
    "Only published releases are supported": "Поддерживаются только опубликованные релизы",
    "Release does not match the configured channel or tag": "Релиз не соответствует выбранному каналу или тегу",
    "Administration": "Управление",
    "Public repository": "Публичный репозиторий",
    "Repository status": "Состояние репозитория",
    "Repository settings": "Настройки репозитория",
    "Public HTTPS repository URL": "Публичный HTTPS-адрес репозитория",
    "Public HTTPS server URL": "Публичный HTTPS-адрес сервера",
    "Repository URL": "Адрес репозитория",
    "Enter the HTTPS address of your site. The repository path is added automatically. Existing full repository URLs are also accepted.": "Укажите HTTPS-адрес сайта. Путь репозитория добавляется автоматически. Полные адреса репозиториев также принимаются.",
    "Invalid public HTTPS server URL": "Укажите корректный публичный HTTPS-адрес сайта без параметров, фрагментов и учётных данных.",
    "Name": "Название",
    "Description": "Описание",
    "Update interval (seconds)": "Интервал обновления (секунды)",
    "Save settings": "Сохранить настройки",
    "Source code (GPL-3.0-only)": "Исходный код (GPL-3.0-only)",
    "Release source materials and licenses": "Исходники релиза и лицензии",
    "GitHub sources": "Источники GitHub",
    "No applications configured.": "Приложения не добавлены.",
    "GitHub repository or URL": "Репозиторий или ссылка GitHub",
    "Android package ID": "ID пакета Android",
    "APK filename filter (regular expression)": "Фильтр имени APK (регулярное выражение)",
    "Versions to retain (1–100)": "Количество сохраняемых версий (1–100)",
    "Trusted Android signer SHA-256": "SHA-256 доверенного сертификата Android",
    "Trusted GPG fingerprint (optional)": "Отпечаток доверенного GPG-ключа (необязательно)",
    "Save changes": "Сохранить изменения",
    "Add source": "Добавить источник",
    "removed": "удалено",
    "paused": "приостановлено",
    "APK variant(s)": "вариантов APK",
    "Additional APK filters:": "Дополнительные фильтры APK:",
    "Restore application": "Восстановить приложение",
    "Pause downloads": "Приостановить обновления",
    "Resume downloads": "Возобновить обновления",
    "Remove source": "Удалить источник",
    "Pausing keeps published APKs available.": "Приостановка сохраняет опубликованные APK доступными.",
    "Remove this application and all its APK variants from the next public index.": "Удалить приложение и все его варианты APK из следующего публичного индекса.",
    "Remove from repository": "Удалить из репозитория",
    "Removed from future publications. Signer and version history are retained for restoration.": "Исключено из будущих публикаций. Сертификат и история версий сохранены для восстановления.",
    "Add application": "Добавить приложение",
    "GitHub URL": "Ссылка GitHub",
    "Find APKs": "Найти APK",
    "Advanced: manual source": "Расширенные настройки: ручное добавление",
    "Selected APKs are inspected before saving. First-use trust does not establish developer identity. Optional GPG key import in the browser is pending.": "Выбранные APK проверяются перед сохранением. Доверие при первом добавлении не подтверждает личность разработчика. Импорт GPG-ключей через браузер пока недоступен.",
    "Repository URL and existing Android signer pins are locked; sources and update interval can be managed.": "Адрес репозитория и доверенные сертификаты зафиксированы. Источники и интервал обновления можно менять.",
    "Settings saved. Configure GitHub sources below.": "Настройки сохранены. Добавьте источники GitHub ниже.",
    "Not configured. Save repository settings to get started.": "Репозиторий не настроен. Сохраните настройки для начала работы.",
    "Select APKs. Variants of one package must have distinct Android versionCodes and the same signer.": "Выберите APK. Варианты одного пакета должны иметь разные versionCode и один сертификат подписи.",
    "Versions to retain": "Количество сохраняемых версий",
    "Adding trusts the verified certificate of the first APK (TOFU). Use only GitHub sources you trust.": "При добавлении сохраняется доверенный сертификат первого проверенного APK (TOFU). Используйте только доверенные источники GitHub.",
    "Cancel": "Отмена",
    "Update status": "Состояние обновления",
    "Publication": "Публикация",
    "Snapshots cleaned": "Удалено снимков",
    "Check updates now": "Проверить обновления сейчас",
    "Start automatic updates": "Запустить автоматическое обновление",
    "Refresh this page to see current progress.": "Обновите страницу, чтобы увидеть текущее состояние.",
    "not started": "не запущено",
    "not attempted": "не выполнялась",
    "not_attempted": "не выполнялась",
    "waiting": "ожидание",
    "running": "выполняется",
    "success": "успешно",
    "failed": "ошибка",
    "new": "новая версия",
    "unchanged": "без изменений",
    "published": "опубликовано",
    "known_older": "известная старая версия",
    "Snapshot cleanup failed; retry next cycle": "Ошибка очистки снимков; повтор в следующем цикле",
    "Not found": "Не найдено",
    "Try again later": "Повторите попытку позже",
    "Authentication required": "Требуется авторизация",
    "Invalid persisted settings; recover without overwriting them.": "Сохранённые настройки повреждены; восстановите их без перезаписи.",
    "Method not allowed": "Метод не поддерживается",
    "Unsupported form": "Неподдерживаемый формат формы",
    "Invalid form": "Некорректная форма",
    "Invalid form token": "Недействительный токен формы",
    "Invalid persisted settings": "Некорректные сохранённые настройки",
    "Update worker unavailable": "Загрузчик недоступен",
    "Cannot start update worker": "Не удалось запустить загрузчик",
    "Existing identity must not be reinitialized. Pause published sources instead.": "Нельзя заново инициализировать существующий репозиторий. Приостановите опубликованные источники.",
    "Settings could not be saved": "Не удалось сохранить настройки",
    "Another inspection is running": "Уже выполняется проверка APK",
    "Managed worker unavailable": "Загрузчик недоступен",
    "Inspection storage unavailable": "Хранилище для проверки недоступно",
    "Unexpected settings fields": "Неожиданные поля настроек",
    "Invalid text values": "Некорректные текстовые значения",
    "Interval must be 300 to 604800 seconds": "Интервал должен составлять от 300 до 604800 секунд",
    "Release selection expired; search again": "Срок выбора релиза истёк; выполните поиск заново",
    "Invalid asset selection": "Некорректный выбор файлов",
    "Invalid version retention": "Некорректное количество версий",
    "Repository URL cannot be changed after activation": "После активации адрес репозитория изменить нельзя",
    "Confirm removal from the published repository": "Подтвердите удаление из опубликованного репозитория",
    "Fresh repository URL must be HTTPS with /repo or /fdroid/repo": "Адрес репозитория должен использовать HTTPS и заканчиваться на /repo или /fdroid/repo",
    "Repository name must contain 1 to 100 printable characters": "Название должно содержать от 1 до 100 печатных символов",
    "Repository description must contain 1 to 1000 printable characters": "Описание должно содержать от 1 до 1000 печатных символов",
    "Save repository settings and add at least one APK first": "Сначала сохраните настройки репозитория и добавьте хотя бы один APK",
    "Enter a GitHub repository URL": "Укажите ссылку на репозиторий GitHub",
    "Unexpected source fields": "Неожиданные поля источника",
    "Invalid source field": "Некорректное поле источника",
    "Keep versions must be an integer from 1 to 100": "Количество версий должно быть целым числом от 1 до 100",
    "Independently verified Android signer SHA-256 is required": "Требуется проверенный SHA-256 сертификата Android",
    "Source no longer exists": "Источник больше не существует",
    "Published package ID and signing certificate cannot be changed": "ID опубликованного пакета и сертификат подписи изменить нельзя",
    "Existing APK variants require the same repository and Android signer": "Для вариантов APK необходимы один репозиторий и один сертификат Android",
    "Restore the removed source first": "Сначала восстановите удалённый источник",
    "Cannot derive an unambiguous filename filter": "Не удалось определить однозначный фильтр имени файла",
    "Select up to 8 APKs from the displayed release": "Выберите до 8 APK из показанного релиза",
    "Selected APKs exceed the 2 GiB inspection limit": "Выбранные APK превышают лимит проверки 2 ГиБ",
    "APK changed during inspection": "APK изменился во время проверки",
    "Selected APKs share the same package and versionCode; select only one of those variants": "Выбранные APK имеют одинаковый ID пакета и versionCode; выберите один из этих вариантов",
    "Selected APK variants have different certificates or repositories": "Выбранные варианты имеют разные сертификаты или репозитории",
    "Only stable published releases are supported": "Поддерживаются только опубликованные стабильные релизы",
    "Release has no asset list": "В релизе отсутствует список файлов",
    "No APKs or ambiguous release assets": "APK не найдены или выбор файлов неоднозначен",
    "Invalid GitHub repository": "Некорректный репозиторий GitHub",
    "APK variant filters match the same release asset": "Фильтры вариантов соответствуют одному файлу релиза",
    "APK signer does not match trusted certificate": "Сертификат APK не совпадает с доверенным сертификатом",
    "Android application ID mismatch": "ID приложения Android не совпадает",
    "APK violates retained publication history": "APK нарушает сохранённую историю опубликованных версий",
    "Selected APK variants have conflicting versionCodes; F-Droid requires distinct codes": "Конфликт versionCode выбранных APK; F-Droid требует разные коды",
    "One or more sources failed; last published snapshot preserved": "Ошибка одного или нескольких источников; предыдущий опубликованный снимок сохранён",
    "I/O error": "Ошибка ввода-вывода",
    "APK variant selection is incomplete or ambiguous": "Выбор вариантов APK неполный или неоднозначный",
    "APK downgrade rejected": "Отклонена более старая версия APK",
    "Different APK with previously accepted versionCode": "Другой APK с ранее принятым versionCode",
    "Invalid or oversized APK": "Некорректный APK или превышен лимит размера",
    "Incomplete APK download": "APK скачан не полностью",
    "Current stage": "Текущий этап",
    "Status updates automatically.": "Состояние обновляется автоматически.",
    "identity": "Проверка ключа репозитория",
    "verifying_repository": "Проверка опубликованных APK",
    "checking_releases": "Поиск релизов GitHub",
    "downloading": "Скачивание APK",
    "verifying_apk": "Проверка подписи APK",
    "building_index": "Создание подписанного индекса",
    "publishing": "Публикация репозитория",
    "cleaning": "Очистка хранилища",
    "Select at least one APK": "Выберите хотя бы один APK",
    "Checking selected APKs…": "Проверка выбранных APK…",
    "Searching GitHub…": "Поиск на GitHub…",
    "Processing…": "Выполняется…",
    "Please wait for the operation to finish. Do not submit the form again.": "Операция выполняется. Повторное нажатие не требуется.",
    "If the architectures share a versionCode, select one APK or a universal APK if available.": "Если архитектуры имеют одинаковый versionCode, выберите один APK или универсальный APK, если он доступен."
}

def language(environ):
    query = environ.get("QUERY_STRING", "")
    if environ.get("PATH_INFO") == "/admin/" and environ.get("REQUEST_METHOD") == "GET" and len(query) <= 64:
        selected = parse_qs(query).get("lang", [])
        if len(selected) == 1 and selected[0] in ("ru", "en"):
            return selected[0], True
    for part in environ.get("HTTP_COOKIE", "")[:4096].split(";"):
        key, sep, value = part.strip().partition("=")
        if key == "fdroid_admin_lang" and value in ("ru", "en"):
            return value, False
    choices = []
    for index, item in enumerate(environ.get("HTTP_ACCEPT_LANGUAGE", "")[:2048].split(",")):
        tag, _, parameters = item.strip().partition(";")
        primary = tag.lower().split("-")[0]
        if primary not in ("ru", "en"):
            continue
        try:
            weight = float(parameters.strip()[2:]) if parameters.strip().startswith("q=") else 1.0
        except ValueError:
            continue
        if 0 < weight <= 1:
            choices.append((weight, -index, primary))
    return (max(choices)[2] if choices else "en"), False


def t(message):
    return RU.get(message, message) if LANG.get() == "ru" else message


def error(message):
    if not message or LANG.get() != "ru":
        return message
    return RU.get(message, "Ошибка. Технические подробности: " + message)
