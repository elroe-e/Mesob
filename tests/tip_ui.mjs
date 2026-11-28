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
await send("Network.setBlockedURLs", { urls: ["*telegram.org*"] });
await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
await send("Page.addScriptToEvaluateOnNewDocument", { source: `
window.Telegram={WebApp:{initData:${JSON.stringify(init)},initDataUnsafe:{},themeParams:{},colorScheme:'light',ready(){},expand(){},close(){},
 BackButton:{show(){},hide(){},onClick(){}},HapticFeedback:{impactOccurred(){}},showConfirm:(m,cb)=>cb(true),onEvent(){},openTelegramLink(){}}};
navigator.geolocation.getCurrentPosition=(ok)=>ok({coords:{latitude:8.756,longitude:38.985}});
try{localStorage.setItem('mg_mode','shop:1')}catch(e){}window.__errs=[];window.addEventListener('error',e=>window.__errs.push(e.message));window.addEventListener('unhandledrejection',e=>window.__errs.push(String(e.reason)));` });

await send("Page.navigate", { url: "http://127.0.0.1:8099/app" }); await sleep(2500);
const R = {};
await ev(`S.stack=[{screen:"home",params:{}},{screen:"shop",params:{id:1}}];S.tab="home";render()`); await sleep(1500);
await ev(`document.querySelector('.item,.gc,[data-item]')?.click()`); await sleep(900);
await ev(`document.querySelector('#go')&&document.querySelector('#go').click()`); await sleep(900);
await ev(`go("cart")`); await sleep(1200); await ev(`document.querySelector('#co').click()`); await sleep(1200);
await click('#tipc'); await sleep(500);
await ev(`document.querySelector('#tipv').value='35'`); await click('#tipset'); await sleep(1200);
R.tip = await ev(`CK.tip`); R.val = await ev(`document.querySelector('#tipv')?.value`); R.on = await ev(`document.querySelector('#tipc').className`);
R.tot = await ev(`document.body.innerText.match(/Rider tip[^\n]*\n?[^\n]*/)?.[0]`);
await ev(`document.querySelector('#tipv').scrollIntoView()`); await shot("tip");
R.errs = await ev(`window.__errs`);
console.log("RESULT", JSON.stringify(R));
process.exit(0);
