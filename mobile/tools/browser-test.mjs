// 真实浏览器验证：用 Edge 打开 dev server，截图 + 控制台错误检查 + 交互探针
import puppeteer from 'puppeteer-core';

const EDGE = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe';
const URL = process.argv[2] || 'http://127.0.0.1:5173/';
const OUT = process.argv[3] || 'tools/shot';

const browser = await puppeteer.launch({
  executablePath: EDGE, headless: 'new',
  args: ['--no-sandbox', '--disable-gpu', '--window-size=720,1600'],
});
const page = await browser.newPage();
await page.setViewport({ width: 720, height: 1600, deviceScaleFactor: 1, isMobile: true, hasTouch: true });
const errors = [];
page.on('console', m => { if (m.type() === 'error') errors.push('console: ' + m.text()); });
page.on('pageerror', e => errors.push('pageerror: ' + e.message));

await page.goto(URL, { waitUntil: 'networkidle0' });
await new Promise(r => setTimeout(r, 1200));
await page.screenshot({ path: OUT + '_portrait.png' });

// 探针：读取模块暴露的状态
const info = await page.evaluate(() => {
  const w = window.__rwmap;
  return {
    hasApp: !!w,
    canvas: w ? [w.renderer.canvas.width, w.renderer.canvas.height] : null,
    layout: w ? [w.layout.landscape, w.layout.w, w.layout.h, w.layout.rects.size] : null,
    controls: w ? w.layout.all().length : 0,
  };
});
console.log('初始状态:', JSON.stringify(info));

// 横屏
await page.setViewport({ width: 1600, height: 720, deviceScaleFactor: 1, isMobile: true, hasTouch: true });
await new Promise(r => setTimeout(r, 800));
const info2 = await page.evaluate(() => {
  const w = window.__rwmap;
  return { landscape: w?.layout.landscape, rects: w?.layout.rects.size };
});
console.log('横屏状态:', JSON.stringify(info2));
await page.screenshot({ path: OUT + '_landscape.png' });

// 自测页
await page.goto('http://127.0.0.1:5173/tools/selftest.html', { waitUntil: 'networkidle0' });
await new Promise(r => setTimeout(r, 1000));
const selftest = await page.evaluate(() => document.getElementById('out').innerText);
console.log('--- 自测页 ---');
console.log(selftest);

console.log('--- 错误 ---');
console.log(errors.length ? errors.join('\n') : '无');
await browser.close();
process.exit(errors.length ? 1 : 0);
