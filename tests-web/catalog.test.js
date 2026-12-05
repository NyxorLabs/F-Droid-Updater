const test = require("node:test");
const assert = require("node:assert/strict");
const {catalog, connection, safeApk, localized} = require("../web/repository.js");

test("catalog uses highest numeric version and excludes generic packages", () => {
  const v = (code, name) => ({manifest:{versionCode:code,versionName:String(code)},file:{name,size:1024}});
  const data = {packages:{
    "com.vangeaux.lagrange":{metadata:{name:{"en-US":"Lagrange Reader"}},versions:{
      a:v(9,"/old.apk"), b:v(10,"/Lagrange-2.2.0.apk"), c:v(99,"/../bad.apk")}},
    ["a".repeat(64)]:{versions:{a:v(0,"/repo-link.txt")}}
  }};
  const result = catalog(data);
  assert.equal(result.length,1);
  assert.equal(result[0].code,10);
  assert.equal(result[0].count,2);
  assert.equal(result[0].path,"/fdroid/repo/Lagrange-2.2.0.apk");
});
test("reject path traversal, external URLs and query fragments", () => {
  for (const name of ["/../x.apk","//evil.test/x.apk","/x.apk?bad","/x%2f.apk","/x.txt"]) {
    assert.equal(safeApk(name),false);
  }
  assert.equal(safeApk("/x-1.apk"),true);
});
test("connection must match exact signed repository address and fingerprint format", () => {
  const base="https://example.invalid/fdroid/repo", pin="a".repeat(64);
  assert.equal(connection(base+"?fingerprint="+pin,base),base+"?fingerprint="+pin);
  for(const link of ["https://evil.invalid/fdroid/repo?fingerprint="+pin,
                     base+"?fingerprint=x",base+"?fingerprint="+pin+"&x=1",
                     base+"?fingerprint="+pin+"#x","javascript:alert(1)"]) {
    assert.throws(()=>connection(link,base));
  }
  assert.equal(localized({"ru-RU":"Книга","en-US":"Book"}),"Книга");
});

test("language selection, translations and safe repository icon", () => {
  const {chooseLanguage,safeIcon,STRINGS} = require("../web/repository.js");
  assert.equal(chooseLanguage(null,"ru-RU"),"ru");
  assert.equal(chooseLanguage(null,"sk-SK"),"en");
  assert.equal(chooseLanguage("en","ru-RU"),"en");
  assert.deepEqual(Object.keys(STRINGS.ru),Object.keys(STRINGS.en));
  assert.equal(localized({"ru-RU":"Книга","en-US":"Book"},"","en"),"Book");
  assert.equal(safeIcon({"en-US":{name:"/icons/icon.png"}},"en"),"/fdroid/repo/icons/icon.png");
  for (const path of ["https://evil.invalid/icon.png","/icons/../icon.png","/icons/icon.png?x","//evil.invalid/icon.png"])
    assert.equal(safeIcon(path),null);
});

test("favicon uses only local PNGs and a validated cache version", () => {
  const {faviconUrl} = require("../web/repository.js");
  const a = "a".repeat(64), b = "b".repeat(64);
  const icons = {
    "ru-RU": {name:"/icons/ru.png",sha256:a},
    "en-US": {name:"/icons/en.png",sha256:b}
  };
  assert.equal(faviconUrl(icons,"ru"),"/fdroid/repo/icons/ru.png?v="+a);
  assert.equal(faviconUrl(icons,"en"),"/fdroid/repo/icons/en.png?v="+b);
  assert.equal(faviconUrl({name:"icon.png",sha256:"&bad=1"}),"/fdroid/repo/icons/icon.png");
  assert.equal(faviconUrl({name:"/icons/icon.png",sha256:a}),"/fdroid/repo/icons/icon.png?v="+a);
  assert.equal(faviconUrl({name:"/icons/icon.png",sha256:b}),"/fdroid/repo/icons/icon.png?v="+b);
  for (const name of ["https://evil.invalid/icon.png","/icons/../icon.png","/icons/icon.png?bad","//evil.invalid/icon.png"])
    assert.equal(faviconUrl({name,sha256:a}),null);
  assert.equal(faviconUrl(null),null);
});

test("transparent repository logo and white QR quiet zone have separate styles", () => {
  const css = require("node:fs").readFileSync(
    require("node:path").join(__dirname, "../web/repository.css"), "utf8");
  const rule = selector => css.match(new RegExp("(?:^|[}\\s])" + selector + "\\{([^}]*)\\}"))?.[1] || "";
  assert.ok(rule("img").includes("object-fit:contain"));
  assert.doesNotMatch(rule("img"), /background|padding/);
  assert.match(rule("#repo-icon"), /background:transparent/);
  assert.match(rule("#repo-qr"), /background:white/);
  assert.match(rule("#repo-qr"), /padding:6px/);
});

test("group ABI variants by versionName, retain historical versions and never guess ABI", () => {
  const {apkLabel, STRINGS} = require("../web/repository.js");
  const v = (code, versionName, nativecode, name, size=1048576) =>
    ({manifest:{versionCode:code,versionName,nativecode},file:{name,size}});
  const data = {packages:{"com.example.app":{
    metadata:{name:"Example",icon:{"en-US":{name:"/icons-640/example.png",sha256:"a".repeat(64)}}},
    versions:{
      arm:v(24501,"2.4.5",["arm64-v8a"],"/arm.apk"),
      x86:v(24502,"2.4.5",["x86"],"/x86.apk",2097152),
      multi:v(24503,"2.4.5",["x86","arm64-v8a","x86"],"/multi.apk"),
      old:v(24401,"2.4.4",["arm64-v8a"],"/old.apk"),
      unknown:v(24301,"",undefined,"/unknown.apk"),
      unknown2:v(24302,"",["bad/abi"],"/unknown2.apk"),
      bad:v(99999,"bad",["x86"],"/../bad.apk")
    }}}};
  const item = catalog(data,"en")[0];
  assert.equal(item.version,"2.4.5");
  assert.equal(item.count,4);
  assert.equal(item.variantCount,3);
  assert.deepEqual(item.groups.map(g=>g.name),["2.4.5","2.4.4","24302","24301"]);
  assert.deepEqual(item.groups[0].apks.map(a=>a.code),[24503,24502,24501]);
  assert.deepEqual(item.groups[0].apks[0].abi,["arm64-v8a","x86"]);
  assert.equal(item.groups[0].apks[1].size,2097152);
  assert.equal(item.groups[0].apks[1].path,"/fdroid/repo/x86.apk");
  assert.deepEqual(item.groups[2].apks[0].abi,[]);
  assert.match(apkLabel(item.groups[2].apks[0],STRINGS.ru),/Архитектура не указана/);
  assert.match(apkLabel(item.groups[0].apks[1],STRINGS.en),/x86 · 2.0 MiB/);
  assert.equal(item.icon,"/fdroid/repo/icons-640/example.png?v="+"a".repeat(64));
  data.packages["com.example.app"].metadata.icon="https://evil.invalid/icon.png";
  assert.equal(catalog(data)[0].icon,null);
});
test("QR enlargement uses a native dialog and same-origin QR image", () => {
  const fs = require("node:fs"), path = require("node:path");
  const html = fs.readFileSync(path.join(__dirname,"../web/index.html"),"utf8");
  const js = fs.readFileSync(path.join(__dirname,"../web/repository.js"),"utf8");
  const css = fs.readFileSync(path.join(__dirname,"../web/repository.css"),"utf8");
  assert.match(html, /<button[^>]+id="qr-zoom"[^>]+aria-haspopup="dialog"/);
  assert.match(html, /<dialog id="qr-dialog" aria-labelledby="qr-title">/);
  assert.match(html, /id="qr-close"[^>]+autofocus/);
  assert.ok(js.includes("qrLarge.src = qr.src"));
  assert.ok(js.includes("qrDialog.showModal()"));
  assert.ok(js.includes("qrDialog.close()"));
  assert.ok(css.includes("#qr-large{"));
});
