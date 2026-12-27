// Zero-dependency headless Chromium CDP capture for Sundsvall Stenstan Three.js scene.
// Renders frame_001.png, frame_048.png, frame_096.png and stitches threejs_stenstan.mp4 via ffmpeg.
import fs from 'node:fs';
import path from 'node:path';
import http from 'node:http';
import { spawn, execFileSync } from 'node:child_process';
import { once } from 'node:events';

const DIR = path.dirname(new URL(import.meta.url).pathname);
const W = 1280, H = 720, FPS = 24, TOTAL_FRAMES = 96; // 4.0s deterministic clip
const KEY_FRAMES = new Set([1, 48, 96]);
const MIME = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
};

function findChromium() {
  for (const bin of ['chromium', 'google-chrome', 'chromium-browser']) {
    try {
      return execFileSync('which', [bin], { encoding: 'utf8' }).trim();
    } catch {}
  }
  throw new Error('No chromium/chrome binary found on PATH');
}

function startServer() {
  return new Promise((resolve) => {
    const srv = http.createServer((req, res) => {
      const urlPath = (req.url || '/').split('?')[0];
      const file = path.join(DIR, urlPath === '/' ? 'index.html' : urlPath);
      if (!file.startsWith(DIR) || !fs.existsSync(file)) {
        res.writeHead(404).end('not found');
        return;
      }
      res.setHeader('Content-Type', MIME[path.extname(file)] || 'application/octet-stream');
      fs.createReadStream(file).pipe(res);
    });
    srv.listen(0, '127.0.0.1', () => resolve(srv));
  });
}

async function waitJson(url, timeoutMs = 15000) {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    try {
      const r = await fetch(url);
      if (r.ok) return await r.json();
    } catch {}
    await new Promise((r) => setTimeout(r, 150));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

class CDP {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.id = 0;
    this.pending = new Map();
    this.ws.addEventListener('message', (ev) => {
      const msg = JSON.parse(ev.data);
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(msg.error.message));
        else resolve(msg.result);
      } else if (msg.method === 'Runtime.exceptionThrown') {
        console.error('[PAGE ERROR]', msg.params.exceptionDetails?.exception?.description || msg.params.exceptionDetails?.text);
      } else if (msg.method === 'Runtime.consoleAPICalled' && msg.params.type === 'error') {
        console.error('[CONSOLE ERROR]', msg.params.args.map((a) => a.value ?? a.description).join(' '));
      }
    });
  }
  async open() {
    await once(this.ws, 'open');
  }
  send(method, params = {}) {
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }
  async eval(expression, awaitPromise = false) {
    const res = await this.send('Runtime.evaluate', {
      expression,
      returnByValue: true,
      awaitPromise,
    });
    if (res.exceptionDetails) {
      throw new Error(res.exceptionDetails.exception?.description || res.exceptionDetails.text);
    }
    return res.result?.value;
  }
  close() {
    this.ws.close();
  }
}

async function main() {
  const onlyStills = process.argv.includes('--stills');
  const chromeExe = findChromium();
  const srv = await startServer();
  const port = srv.address().port;
  const pageUrl = `http://127.0.0.1:${port}/index.html?capture=1&preset=dolly`;

  const tmpProfile = fs.mkdtempSync('/tmp/stenstan-chrome-');
  const chrome = spawn(chromeExe, [
    '--headless=new',
    '--no-sandbox',
    '--disable-gpu-sandbox',
    '--disable-dev-shm-usage',
    '--ignore-gpu-blocklist',
    '--enable-webgl',
    '--use-gl=angle',
    '--use-angle=swiftshader',
    '--enable-unsafe-swiftshader',
    `--window-size=${W},${H}`,
    `--user-data-dir=${tmpProfile}`,
    '--remote-debugging-port=0',
    'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe'] });

  let debugPort = null;
  const stderrPromise = new Promise((resolve, reject) => {
    let buf = '';
    const timer = setTimeout(() => reject(new Error('Chromium DevTools port timeout')), 15000);
    chrome.stderr.on('data', (chunk) => {
      buf += chunk.toString();
      const m = buf.match(/ws:\/\/127\.0\.0\.1:(\d+)\//);
      if (m) {
        debugPort = Number(m[1]);
        clearTimeout(timer);
        resolve();
      }
    });
  });

  try {
    await stderrPromise;
    const targets = await waitJson(`http://127.0.0.1:${debugPort}/json/list`);
    const pageTarget = targets.find((t) => t.type === 'page');
    if (!pageTarget) throw new Error('No Chromium page target found');

    const cdp = new CDP(pageTarget.webSocketDebuggerUrl);
    await cdp.open();
    await cdp.send('Runtime.enable');
    await cdp.send('Page.enable');
    await cdp.send('Emulation.setDeviceMetricsOverride', {
      width: W, height: H, deviceScaleFactor: 1, mobile: false,
    });
    await cdp.send('Page.navigate', { url: pageUrl });

    // Wait for window.__sceneReady
    const readyStart = Date.now();
    let ready = false;
    while (Date.now() - readyStart < 30000) {
      try {
        if (await cdp.eval('Boolean(window.__sceneReady)')) {
          ready = true;
          break;
        }
      } catch {}
      await new Promise((r) => setTimeout(r, 200));
    }
    if (!ready) throw new Error('Timed out waiting for window.__sceneReady');

    const outDir = path.join(DIR, 'out');
    fs.mkdirSync(outDir, { recursive: true });
    const framesDir = path.join(outDir, 'frames');
    fs.mkdirSync(framesDir, { recursive: true });

    const framesToRender = onlyStills
      ? Array.from(KEY_FRAMES)
      : Array.from({ length: TOTAL_FRAMES }, (_, i) => i + 1);

    const t0 = Date.now();
    for (const f of framesToRender) {
      const tSec = ((f - 1) / TOTAL_FRAMES) * 8.0; // sweep full 8s dolly across clip
      await cdp.eval(`window.__renderFrame(${tSec.toFixed(6)})`);
      const shot = await cdp.send('Page.captureScreenshot', { format: 'png' });
      const buf = Buffer.from(shot.data, 'base64');
      const padded = String(f).padStart(3, '0');
      const framePath = path.join(framesDir, `seq_${padded}.png`);
      if (!onlyStills) fs.writeFileSync(framePath, buf);
      if (KEY_FRAMES.has(f)) {
        const keyPath = path.join(outDir, `frame_${padded}.png`);
        fs.writeFileSync(keyPath, buf);
        console.log(`saved ${keyPath} (${buf.length} bytes, t=${tSec.toFixed(2)}s)`);
      }
      if (!onlyStills && (f % 24 === 0 || f === TOTAL_FRAMES)) {
        const elapsed = (Date.now() - t0) / 1000;
        console.log(`rendered ${f}/${TOTAL_FRAMES} frames (${elapsed.toFixed(1)}s, ${(elapsed * 1000 / f).toFixed(0)} ms/frame)`);
      }
    }

    if (!onlyStills) {
      const mp4Path = path.join(outDir, 'threejs_stenstan.mp4');
      execFileSync('ffmpeg', [
        '-v', 'error', '-y',
        '-framerate', String(FPS),
        '-i', path.join(framesDir, 'seq_%03d.png'),
        '-c:v', 'libx264',
        '-pix_fmt', 'yuv420p',
        '-preset', 'fast',
        '-crf', '18',
        '-movflags', '+faststart',
        mp4Path,
      ], { stdio: 'inherit' });
      fs.rmSync(framesDir, { recursive: true, force: true });
      const totalSec = (Date.now() - t0) / 1000;
      console.log(`done: ${mp4Path} (${TOTAL_FRAMES} frames in ${totalSec.toFixed(1)}s, ${(totalSec * 1000 / TOTAL_FRAMES).toFixed(0)} ms/frame avg)`);
    }

    cdp.close();
  } finally {
    chrome.kill('SIGKILL');
    srv.close();
    fs.rmSync(tmpProfile, { recursive: true, force: true });
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
