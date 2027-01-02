// Export SVG previews of BPMN files with bpmn-js in headless Chrome.
// Run from a folder where `npm i bpmn-js@17 puppeteer-core@23` was run:
//   node <repo>/docs/bpmn/render.js <repo>/docs/bpmn/svg <repo>/docs/bpmn/*.bpmn
// Set CHROME to the Chrome binary if it is not in the macOS default place.
const { createRequire } = require('module');
const fs = require('fs'); const path = require('path');
const req = createRequire(path.join(process.cwd(), 'noop.js'));
const puppeteer = req('puppeteer-core');
(async () => {
  const [,, outDir, ...files] = process.argv;
  const browser = await puppeteer.launch({executablePath: process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', headless: true});
  const page = await browser.newPage();
  const base = path.join(process.cwd(), 'node_modules/bpmn-js/dist');
  await page.setContent(`<html><head><link rel="stylesheet" href="file://${base}/assets/bpmn-js.css"></head><body style="margin:0;background:#fff"><div id="c" style="width:6000px;height:1400px"></div></body></html>`);
  await page.addScriptTag({path: path.join(base, 'bpmn-viewer.development.js')});
  const failed = [];
  for (const f of files) {
    const xml = fs.readFileSync(f, 'utf8');
    const res = await page.evaluate(async (xml) => {
      document.getElementById('c').innerHTML = '';
      const v = new BpmnJS({container: '#c'});
      try { const r = await v.importXML(xml); const {svg} = await v.saveSVG(); return {warnings: r.warnings.map(w => w.message), svg}; }
      catch (e) { return {error: e.message}; }
    }, xml);
    if (res.error) { console.error(path.basename(f), 'ERROR', res.error); failed.push(f); continue; }
    console.log(path.basename(f), 'warnings:', res.warnings.length, res.warnings.slice(0,5));
    const svgFile = path.join(outDir, path.basename(f).replace('.bpmn', '.svg'));
    fs.writeFileSync(svgFile, res.svg);
  }
  await browser.close();
  if (failed.length) { console.error(`${failed.length} file(s) failed to render`); process.exitCode = 1; }
})();
