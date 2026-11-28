import fs from "fs";
import { spawn } from "child_process";
const out = process.argv[2] || "/tmp/shots";
const init = fs.readFileSync("/tmp/shots/initdata.txt", "utf8");
const chrome = spawn("google-chrome", ["--headless=new", "--no-sandbox", "--disable-gpu", "--remote-debugging-port=9333", "--user-data-dir=/tmp/chr" + Date.now(), "--window-size=390,844", "about:blank"], { stdio: "ignore" });
await new Promise((r) => setTimeout(r, 2500));
const tabs = await (await fetch("http://127.0.0.1:9333/json")).json();
const ws = new WebSocket(tabs.find((t) => t.type === "page").webSocketDebuggerUrl);
await new Promise((r) => (ws.onopen = r));
let id = 0; const pend = new Map();
ws.onmessage = (m) => { const d = JSON.parse(m.data); if (d.id && pend.has(d.id)) { pend.get(d.id)(d); pend.delete(d.id); } };
const send = (method, params = {}) => new Promise((res) => { const i = ++id; pend.set(i, res); ws.send(JSON.stringify({ id: i, method, params })); });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const ev = async (expr) => (await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true })).result?.result?.value;
const shot = async (name) => { const r = await send("Page.captureScreenshot", { format: "png" }); fs.writeFileSync(`${out}/${name}.png`, Buffer.from(r.result.data, "base64")); console.log("shot", name); };
const click = async (sel) => { const r = await ev(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});if(!e)return false;e.click();return true})()`); if (!r) console.log("MISSING", sel); await sleep(900); };
await send("Page.enable"); await send("Network.enable");
await send("Network.setBlockedURLs", { urls: ["*telegram.org*", "*googleapis*", "*gstatic*"] });
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
await send("Page.addScriptToEvaluateOnNewDocument", { source: `
window.Telegram={WebApp:{initData:${JSON.stringify(init)},initDataUnsafe:{},themeParams:{},colorScheme:'light',ready(){},expand(){},close(){},
 BackButton:{show(){},hide(){},onClick(){}},HapticFeedback:{impactOccurred(){}},showConfirm:(m,cb)=>cb(true),onEvent(){},openTelegramLink(){}}};
navigator.geolocation.getCurrentPosition=(ok)=>ok({coords:{latitude:8.756,longitude:38.985}});
try{localStorage.setItem('mg_mode','shop:1')}catch(e){}window.__errs=[];window.addEventListener('error',e=>window.__errs.push(e.message));window.addEventListener('unhandledrejection',e=>window.__errs.push(String(e.reason)));` });

const prof = process.argv[2] || "4g";
const P = { "4g": [150, 1.6e6 / 8, 750e3 / 8, 4], "3g": [400, 400e3 / 8, 400e3 / 8, 4] }[prof];
await send("Network.emulateNetworkConditions", { offline: false, latency: P[0], downloadThroughput: P[1], uploadThroughput: P[2] });
await send("Emulation.setCPUThrottlingRate", { rate: P[3] });
await send("Network.setCacheDisabled", { cacheDisabled: true });
const t0 = Date.now();
await send("Page.navigate", { url: "http://127.0.0.1:8099/app" });
let shown = 0; for (let i = 0; i < 300; i++) { if (await ev(`!!document.querySelector('.shop[data-shop]')`)) { shown = Date.now() - t0; break; } await sleep(100); }
const m = await ev(`JSON.stringify({nodes:document.querySelectorAll('*').length, heap: performance.memory&&Math.round(performance.memory.usedJSHeapSize/1e6), res: performance.getEntriesByType('resource').map(r=>[r.name.split('/').slice(-2).join('/'),Math.round(r.transferSize/1000)+'KB',Math.round(r.duration)+'ms'])})`);
console.log(prof, "first shop list visible after", shown, "ms", m);
process.exit(0);
