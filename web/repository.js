"use strict";
const REPO = "/fdroid/repo/";

const STRINGS = {
  ru: {language:"Язык",title:"Репозиторий приложений",description:"Оригинальные APK с подписями разработчиков.",connect:"Подключить репозиторий",instructions:"Откройте ссылку в F-Droid или отсканируйте QR-код.",open:"Открыть в F-Droid",address:"Адрес с отпечатком ключа",copy:"Копировать ссылку",loadingAddress:"Загрузка адреса…",client:"Скачать клиент F-Droid",apps:"Приложения",loadingCatalog:"Загрузка каталога…",index:"Индекс F-Droid",source:"Исходный код F-Droid Updater",sourceMaterials:"Исходники зависимостей и лицензии",footer:"APK не переподписываются. Индексы подписаны ключом репозитория.",version:"Версия",mib:"МиБ",versions:"Версий: ",variants:"APK в версии: ",chooseVersion:"Версия",chooseApk:"Вариант APK",selectApk:"Выберите APK",unknownAbi:"Архитектура не указана",downloadOptions:"Версии и APK",zoomQr:"Увеличить QR-код",closeQr:"Закрыть",download:"Скачать APK",count:"Приложений: ",empty:"Пока нет приложений.",copied:"Ссылка скопирована.",manual:"Скопируйте выделенную ссылку вручную.",linkError:"Ссылка подключения недоступна. Проверьте конфигурацию репозитория.",catalogError:"Каталог временно недоступен.",indexError:"Не удалось загрузить данные репозитория.",qr:"QR-код подключения к репозиторию"},
  en: {language:"Language",title:"App repository",description:"Original developer-signed Android APKs.",connect:"Connect repository",instructions:"Open the link in F-Droid or scan the QR code.",open:"Open in F-Droid",address:"Repository URL with fingerprint",copy:"Copy link",loadingAddress:"Loading address…",client:"Download F-Droid",apps:"Apps",loadingCatalog:"Loading catalog…",index:"F-Droid index",source:"F-Droid Updater source code",sourceMaterials:"Dependency sources and licenses",footer:"APKs are not re-signed. Indexes are signed by the repository key.",version:"Version",mib:"MiB",versions:"Versions: ",variants:"APKs in version: ",chooseVersion:"Version",chooseApk:"APK variant",selectApk:"Select APK",unknownAbi:"Architecture not specified",downloadOptions:"Versions and APKs",zoomQr:"Enlarge QR code",closeQr:"Close",download:"Download APK",count:"Apps: ",empty:"No apps yet.",copied:"Link copied.",manual:"Copy the selected link manually.",linkError:"Connection link unavailable. Check the repository configuration.",catalogError:"Catalog temporarily unavailable.",indexError:"Could not load repository data.",qr:"Repository connection QR code"}
};

function chooseLanguage(requested, browser) {
  if (requested === "ru" || requested === "en") return requested;
  return typeof browser === "string" && /^ru(?:-|$)/i.test(browser) ? "ru" : "en";
}

function iconItem(icon, lang = "ru") {
  if (icon && typeof icon === "object" && !icon.name)
    return icon[lang === "ru" ? "ru-RU" : "en-US"] || icon[lang] ||
      icon["en-US"] || Object.values(icon)[0];
  return icon;
}

function safeIcon(icon, lang = "ru") {
  const item = iconItem(icon, lang);
  const name = typeof item === "string" ? item : item?.name;
  if (typeof name !== "string") return null;
  if (/^[A-Za-z0-9][A-Za-z0-9_.+-]*\.png$/.test(name)) return REPO + "icons/" + name;
  return /^\/icons(?:-[0-9]+)?\/[A-Za-z0-9][A-Za-z0-9_.+-]*\.png$/.test(name) ? REPO + name.slice(1) : null;
}

// Use only the already validated same-origin PNG path. Its signed metadata
// supplies a content hash for browser cache invalidation when branding changes.
function faviconUrl(icon, lang = "ru") {
  const path = safeIcon(icon, lang);
  if (!path) return null;
  const digest = iconItem(icon, lang)?.sha256;
  return typeof digest === "string" && /^[0-9a-f]{64}$/.test(digest)
    ? path + "?v=" + digest : path;
}

function localized(value, fallback = "", lang = "ru") {
  if (typeof value === "string") return value;
  if (!value || typeof value !== "object") return fallback;
  for (const locale of (lang === "en" ? ["en-US", "en", "ru-RU", "ru"] : ["ru-RU", "ru", "en-US", "en"])) {
    if (typeof value[locale] === "string") return value[locale];
  }
  return Object.values(value).find(x => typeof x === "string") || fallback;
}

function safeApk(name) {
  return typeof name === "string" && /^\/[A-Za-z0-9][A-Za-z0-9_.+-]*\.apk$/.test(name);
}

function apkGroups(versions) {
  const groups = new Map();
  for (const v of versions) {
    const raw = v.manifest.versionName;
    const named = typeof raw === "string" && raw.trim() !== "";
    const name = named ? raw.trim() : String(v.manifest.versionCode);
    // ABI variants may have different versionCodes for one release.
    // If versionName is absent, do not merge unrelated versionCodes.
    const key = named ? "name:" + name : "code:" + v.manifest.versionCode;
    if (!groups.has(key)) groups.set(key, {key, name, apks: []});
    const abi = Array.isArray(v.manifest.nativecode)
      ? [...new Set(v.manifest.nativecode.filter(x => typeof x === "string" && /^[A-Za-z0-9_-]{1,32}$/.test(x)))].sort()
      : [];
    groups.get(key).apks.push({
      code: v.manifest.versionCode, abi, size: v.file.size,
      filename: v.file.name.slice(1), path: REPO + encodeURIComponent(v.file.name.slice(1))
    });
  }
  return [...groups.values()];
}

function apkLabel(apk, t) {
  return (apk.abi.join(", ") || t.unknownAbi) + " · " +
    (apk.size / 1048576).toFixed(1) + " " + t.mib + " · #" + apk.code + " · " + apk.filename;
}

function catalog(index, lang = "ru") {
  if (!index || !index.packages || typeof index.packages !== "object") {
    throw new Error("Invalid index");
  }
  const items = [];
  for (const [id, entry] of Object.entries(index.packages)) {
    if (!/^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$/.test(id)) continue;
    const versions = Object.values(entry?.versions || {}).filter(v =>
      Number.isSafeInteger(v?.manifest?.versionCode) &&
      v.manifest.versionCode > 0 && safeApk(v?.file?.name) &&
      Number.isSafeInteger(v.file.size) && v.file.size > 0);
    versions.sort((a, b) => b.manifest.versionCode - a.manifest.versionCode);
    if (!versions.length) continue;
    const latest = versions[0];
    const groups = apkGroups(versions);
    items.push({id, name: localized(entry.metadata?.name, id, lang),
      icon: faviconUrl(entry.metadata?.icon, lang),
      version: groups[0].name, code: latest.manifest.versionCode,
      count: groups.length, groups, variantCount: groups[0].apks.length,
      size: latest.file.size, path: REPO + encodeURIComponent(latest.file.name.slice(1))});
  }
  return items.sort((a, b) => a.name.localeCompare(b.name, lang));
}

function connection(raw, address) {
  const url = new URL(raw.trim());
  const base = new URL(address);
  const pin = url.searchParams.get("fingerprint");
  if (url.protocol !== "https:" || url.username || url.password || url.hash ||
      base.protocol !== "https:" || base.username || base.password || base.search || base.hash ||
      url.origin !== base.origin || url.pathname !== base.pathname ||
      !/^[0-9a-f]{64}$/i.test(pin || "") ||
      [...url.searchParams].length !== 1) throw new Error("Invalid repository link");
  return url.href;
}

function node(tag, value, className) {
  const element = document.createElement(tag);
  if (value !== undefined) element.textContent = value;
  if (className) element.className = className;
  return element;
}

function option(value, label) {
  const el = node("option", label);
  el.value = value;
  return el;
}

function renderApp(item, t) {
  const card = node("article", undefined, "app");
  const heading = node("div", undefined, "app-heading");
  const img = node("img", undefined, "app-icon");
  img.alt = "";
  img.width = 36;
  img.height = 36;
  img.loading = "lazy";
  img.addEventListener("error", () => {
    if (img.getAttribute("src") === "/assets/favicon.svg") img.hidden = true;
    else img.src = "/assets/favicon.svg";
  });
  img.src = item.icon || "/assets/favicon.svg";
  heading.append(img);
  const title = node("div", undefined, "app-title");
  title.append(node("h3", item.name), node("p", item.id, "package"));
  heading.append(title);
  card.append(heading);
  const summary = node("p", t.version + " " + item.version + " · " +
    t.versions + item.count + " · " + t.variants + item.variantCount, "app-summary");
  card.append(summary);
  const link = node("a", t.download, "button");
  const size = node("span", "", "muted apk-size");
  const actions = node("div", undefined, "app-actions");
  actions.append(link, size);

  function showApk(apk) {
    link.hidden = !apk;
    if (apk) {
      link.href = apk.path;
      size.textContent = (apk.size / 1048576).toFixed(1) + " " + t.mib;
    } else {
      link.removeAttribute("href");
      size.textContent = "";
    }
  }

  if (item.groups.length === 1 && item.groups[0].apks.length === 1) {
    showApk(item.groups[0].apks[0]);
    card.append(actions);
    return card;
  }
  const details = node("details", undefined, "app-options");
  details.append(node("summary", t.downloadOptions));
  const versionSelect = node("select");
  const versionLabel = node("label", t.chooseVersion);
  versionLabel.append(versionSelect);
  for (const group of item.groups) versionSelect.append(option(group.key, group.name));
  if (item.groups.length > 1) details.append(versionLabel);
  const apkSelect = node("select");
  const apkField = node("label", t.chooseApk);
  apkField.append(apkSelect);
  details.append(apkField, actions);

  function changeVersion() {
    const group = item.groups.find(g => g.key === versionSelect.value) || item.groups[0];
    apkSelect.replaceChildren();
    // Require a deliberate selection if more than one APK exists.
    if (group.apks.length > 1) apkSelect.append(option("", t.selectApk));
    for (const [i, apk] of group.apks.entries()) apkSelect.append(option(String(i), apkLabel(apk, t)));
    apkSelect.onchange = () => showApk(apkSelect.value === "" ? null : group.apks[Number(apkSelect.value)]);
    apkSelect.onchange();
  }
  versionSelect.addEventListener("change", changeVersion);
  changeVersion();
  card.append(details);
  return card;
}

async function start() {
  const $ = id => document.getElementById(id);
  const lang = chooseLanguage(new URL(location.href).searchParams.get("lang"), navigator.language);
  const t = STRINGS[lang];
  document.documentElement.lang = lang;
  document.title = t.title + " — F-Droid";
  $("language").value = lang;
  $("language").addEventListener("change", () => {
    const url = new URL(location.href);
    url.searchParams.set("lang", $("language").value);
    location.assign(url.href);
  });
  document.querySelectorAll("[data-i18n]").forEach(el => { el.textContent = t[el.dataset.i18n]; });
  $("repo-qr").alt = t.qr;
  try {
    const response = await fetch(REPO + "index-v2.json", {cache: "no-store"});
    if (!response.ok) throw new Error("Index unavailable");
    const index = await response.json();
    $("repo-title").textContent = localized(index.repo?.name, "F-Droid", lang);
    $("repo-description").textContent = localized(index.repo?.description, t.description, lang);
    const icon = faviconUrl(index.repo?.icon, lang);
    if (icon) {
      $("repo-icon").addEventListener("load", () => {
        $("repo-icon").hidden = false;
        // Keep the generic favicon if the repository PNG cannot be loaded.
        const favicon = $("repo-favicon");
        favicon.type = "image/png";
        favicon.href = icon;
      }, {once: true});
      $("repo-icon").src = icon;
    }
    const items = catalog(index, lang);
    for (const item of items) $("catalog").append(renderApp(item, t));
    $("catalog-status").textContent = items.length ? t.count + items.length : t.empty;
    try {
      const linkResponse = await fetch(REPO + "repo-link.txt", {cache: "no-store"});
      if (!linkResponse.ok) throw new Error("Connection link unavailable");
      const link = connection(await linkResponse.text(), index.repo.address);
      $("repo-link").value = link;
      $("open-repo").href = link;
      $("connect").hidden = false;
      $("connect-status").hidden = true;
      const qr = $("repo-qr");
      const qrDialog = $("qr-dialog");
      const qrLarge = $("qr-large");
      const qrButton = $("qr-zoom");
      qrLarge.alt = t.qr;
      qrButton.setAttribute("aria-label", t.zoomQr);
      qr.addEventListener("load", () => {
        qr.hidden = false;
        qrButton.hidden = false;
      }, {once: true});
      qrButton.addEventListener("click", () => {
        qrLarge.src = qr.src;
        qrDialog.showModal();
      });
      $("qr-close").addEventListener("click", () => qrDialog.close());
      qrDialog.addEventListener("click", event => {
        if (event.target === qrDialog) {
          const r = qrDialog.getBoundingClientRect();
          if (event.clientX < r.left || event.clientX > r.right ||
              event.clientY < r.top || event.clientY > r.bottom) qrDialog.close();
        }
      });
      qr.src = REPO + "add-repo.png";
      $("copy-link").addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(link);
          $("copy-status").textContent = t.copied;
        } catch {
          $("repo-link").select();
          $("copy-status").textContent = t.manual;
        }
      });
    } catch {
      $("connect-status").textContent = t.linkError;
    }
  } catch {
    $("catalog-status").textContent = t.catalogError;
    $("connect-status").textContent = t.indexError;
  }
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {catalog, apkGroups, apkLabel, renderApp, connection, localized, safeApk, safeIcon, faviconUrl, chooseLanguage, STRINGS};
} else {
  start();
}
