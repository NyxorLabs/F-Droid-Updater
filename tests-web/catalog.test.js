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
