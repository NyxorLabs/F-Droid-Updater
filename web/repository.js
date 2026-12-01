"use strict";
const REPO = "/fdroid/repo/";

function localized(value, fallback = "") {
  if (typeof value === "string") return value;
  if (!value || typeof value !== "object") return fallback;
  for (const locale of ["ru-RU", "ru", "en-US", "en"]) {
    if (typeof value[locale] === "string") return value[locale];
  }
  return Object.values(value).find(x => typeof x === "string") || fallback;
}

function safeApk(name) {
  return typeof name === "string" && /^\/[A-Za-z0-9][A-Za-z0-9_.+-]*\.apk$/.test(name);
}

function catalog(index) {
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
    items.push({id, name: localized(entry.metadata?.name, id),
      version: String(latest.manifest.versionName || latest.manifest.versionCode),
      code: latest.manifest.versionCode, count: versions.length,
      size: latest.file.size, path: REPO + encodeURIComponent(latest.file.name.slice(1))});
  }
  return items.sort((a, b) => a.name.localeCompare(b.name, "ru"));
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

async function start() {
  const $ = id => document.getElementById(id);
  try {
    const response = await fetch(REPO + "index-v2.json", {cache: "no-store"});
    if (!response.ok) throw new Error("Index unavailable");
    const index = await response.json();
    $("repo-title").textContent = localized(index.repo?.name, "F-Droid");
    // Use fixed accurate copy; legacy descriptions may claim every app has GPG.
    $("repo-description").textContent = "Оригинальные APK с подписями разработчиков.";
    const items = catalog(index);
    for (const item of items) {
      const card = node("article", undefined, "app");
      card.append(node("h3", item.name), node("p", item.id, "package"),
        node("p", "Версия " + item.version + " · " + (item.size / 1048576).toFixed(1) + " МиБ"),
        node("p", "Доступно версий: " + item.count, "muted"));
      const link = node("a", "Скачать APK", "button");
      link.href = item.path;
      card.append(link);
      $("catalog").append(card);
    }
    $("catalog-status").textContent = items.length ? "Приложений: " + items.length : "Пока нет приложений.";
    try {
      const linkResponse = await fetch(REPO + "repo-link.txt", {cache: "no-store"});
      if (!linkResponse.ok) throw new Error("Connection link unavailable");
      const link = connection(await linkResponse.text(), index.repo.address);
      $("repo-link").value = link;
      $("open-repo").href = link;
      $("connect").hidden = false;
      $("connect-status").hidden = true;
      $("repo-qr").addEventListener("load", () => { $("repo-qr").hidden = false; });
      $("repo-qr").src = REPO + "add-repo.png";
      $("copy-link").addEventListener("click", async () => {
        try {
          await navigator.clipboard.writeText(link);
          $("copy-status").textContent = "Ссылка скопирована.";
        } catch {
          $("repo-link").select();
          $("copy-status").textContent = "Скопируйте выделенную ссылку вручную.";
        }
      });
    } catch {
      $("connect-status").textContent = "Ссылка подключения недоступна. Проверьте конфигурацию репозитория.";
    }
  } catch {
    $("catalog-status").textContent = "Каталог временно недоступен.";
    $("connect-status").textContent = "Не удалось загрузить данные репозитория.";
  }
}

if (typeof module !== "undefined" && module.exports) {
  module.exports = {catalog, connection, localized, safeApk};
} else {
  start();
}
