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

const oid = +fs.readFileSync("/tmp/shots/ids2.txt", "utf8");
await send("Page.navigate", { url: "http://127.0.0.1:8099/app" }); await sleep(2500);
await ev(`go('order',{id:${oid}})`); await sleep(2500);
const R = {};
R.hasMap = await ev(`!!document.querySelector('#mapbody iframe')`);
await ev(`window.__f=document.querySelector('#mapbody iframe'); window.__c=document.querySelector('#cbox')`);
await shot("L1_map");
// wait past one poll (10 s): iframe + chat box must be the SAME nodes (no re-render)
await sleep(11500);
R.sameIframe = await ev(`window.__f===document.querySelector('#mapbody iframe')`);
R.sameChatBox = await ev(`window.__c===document.querySelector('#cbox')`);
R.ageText = await ev(`(document.querySelector('#mapage')||{}).textContent`);
// typing survives a poll
await ev(`document.querySelector('#cin').value='typing something'; document.querySelector('#cin').blur()`);
await sleep(11500);
R.typedKept = await ev(`document.querySelector('#cin').value`);
// send a message: appears, input cleared, button re-enabled
await ev(`document.querySelector('#cin').value='Hello rider'; document.querySelector('#csend').click()`);
await sleep(1500);
R.sent = await ev(`[...document.querySelectorAll('.bub')].map(b=>b.firstChild.textContent).slice(-2)`);
R.inputCleared = await ev(`document.querySelector('#cin').value===''`);
R.btnOn = await ev(`!document.querySelector('#csend').disabled`);
// double click only sends once
await ev(`const i=document.querySelector('#cin'); i.value='Once'; const b=document.querySelector('#csend'); b.click(); b.click(); b.click()`);
await sleep(1500);
R.once = await ev(`[...document.querySelectorAll('.bub')].filter(b=>b.firstChild.textContent==='Once').length`);
// failure keeps the text: block the send URL
await send("Network.setBlockedURLs", { urls: ["*telegram.org*", "*chat/send*"] });
await ev(`document.querySelector('#cin').value='Will fail'; document.querySelector('#csend').click()`);
await sleep(1500);
R.failKeepsText = await ev(`document.querySelector('#cin').value`);
R.btnAfterFail = await ev(`!document.querySelector('#csend').disabled`);
await shot("L2_after");
R.errs = await ev(`window.__errs`);
console.log("RESULT", JSON.stringify(R));
process.exit(0);
