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
