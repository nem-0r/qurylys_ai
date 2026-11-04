import assert from "node:assert/strict";
const base = process.env.WEB_SMOKE_URL || "http://localhost:3101";
const pages = [
  "/",
  "/projects",
  "/projects/demo-project",
  "/analyzer",
  "/validation",
  "/reviews",
  "/assistant",
  "/research",
  "/settings",
];
await Promise.all(
  pages.map(async (path) => {
    const response = await fetch(`${base}${path}`);
    assert.equal(response.status, 200, path);
    const html = await response.text();
    assert.match(html, /Qurylys AI/, path);
    assert.match(html, /<html[^>]*lang="ru"/, `${path}: deterministic server language`);
    assert.ok(html.includes("qurylys-locale"), `${path}: locale restoration script`);
    assert.ok(html.includes('<option value="kk" lang="kk">Қазақша</option>'), `${path}: Kazakh selector option`);
    console.log(`PASS 200 ${path}`);
  }),
);
const missing = await fetch(`${base}/this-route-does-not-exist`);
assert.equal(missing.status, 404);
console.log("PASS 404 unknown route");
for (const path of [
  "/demo-contract.pdf",
  "/demo-boq.pdf",
  "/pdf.worker.min.mjs",
  "/fonts/noto-sans.woff2",
]) {
  const response = await fetch(`${base}${path}`);
  assert.equal(response.status, 200, path);
  const bytes = new Uint8Array(await response.arrayBuffer());
  assert.ok(bytes.length > 1000, path);
  if (path.endsWith(".pdf"))
    assert.equal(new TextDecoder().decode(bytes.slice(0, 5)), "%PDF-");
  console.log(`PASS 200 ${path} (${bytes.length} bytes)`);
}
console.log("14 HTTP checks passed; browser interactions are not covered.");
