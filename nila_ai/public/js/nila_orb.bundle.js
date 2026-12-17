/* Nila AI desk orb. All server calls go through frappe.call, which adds the CSRF token. */
(function () {
	"use strict";
	const SIZE = 84,
		MARGIN = 16;
	const wait = (ms) => new Promise((r) => setTimeout(r, ms));
	const BRAVE_VOICE =
		"Brave blocks the speech service that voice input uses, so I cannot hear you here. Use Chrome or Edge, or type your request.";
	const FACES = {
		idle: "happy",
		listening: "listen",
		thinking: "think",
		speaking: "talk",
		alert: "wide",
		sad: "sad",
	};
	const TEMPLATE = `
<style>
:host{position:fixed;inset:0;pointer-events:none;z-index:2147483000;font:14px/1.45 Inter,system-ui,sans-serif;color:#141922}
*{box-sizing:border-box}
[hidden]{display:none!important}
.orb{position:absolute;width:84px;height:84px;border-radius:50%;border:0;padding:0;background:none;pointer-events:auto;cursor:grab;touch-action:none}
.orb .body{position:absolute;inset:0;border-radius:50%;filter:drop-shadow(0 8px 12px rgba(59,130,246,.38));animation:nila-float 4.6s ease-in-out infinite;transition:transform .2s ease}
.orb img{width:100%;height:100%;display:block;border-radius:50%;pointer-events:none;user-select:none;-webkit-user-drag:none}
.orb:hover .body{transform:scale(1.07)}
.orb .ring{position:absolute;inset:-5px;border-radius:50%;border:2px solid #4a8df0;opacity:0;pointer-events:none}
.orb .ticks{position:absolute;right:-14px;top:-10px;width:25px;height:30px;opacity:0;pointer-events:none;transition:opacity .2s}
.orb[data-state=thinking] .body{animation:nila-think 1.3s ease-in-out infinite}
.orb[data-state=thinking] .ring,.orb[data-state=listening] .ring{animation:nila-ring 1.4s ease-out infinite}
.orb[data-state=speaking] .body{animation:nila-talk .55s ease-in-out infinite}
.orb[data-state=alert] .body{animation:nila-hop 1.7s ease-in-out infinite}
.orb[data-state=alert] .ticks{opacity:1;animation:nila-ticks 1.7s ease-in-out infinite}
.orb.dragging{cursor:grabbing}
.orb.dragging .body{animation:none;transform:scale(1.1) rotate(-5deg)}
@keyframes nila-float{0%,100%{transform:translateY(0)}50%{transform:translateY(-3px)}}
@keyframes nila-think{0%,100%{transform:rotate(-5deg)}50%{transform:rotate(5deg)}}
@keyframes nila-talk{0%,100%{transform:scale(1)}50%{transform:scale(1.06)}}
@keyframes nila-hop{0%,55%,100%{transform:translateY(0)}20%{transform:translateY(-8px)}35%{transform:translateY(0)}45%{transform:translateY(-3px)}}
@keyframes nila-ring{0%{opacity:.8;transform:scale(.92)}100%{opacity:0;transform:scale(1.25)}}
@keyframes nila-ticks{0%,60%,100%{transform:scale(1);opacity:1}20%{transform:scale(1.18);opacity:.75}}
.orb.snap{transition:left .25s ease,top .25s ease}
.orb:focus-visible{outline:3px solid #141922;outline-offset:4px}
.badge{position:absolute;bottom:-2px;right:-2px;min-width:20px;height:20px;border-radius:10px;background:#c9302c;color:#fff;font:600 11px/20px sans-serif;text-align:center;padding:0 5px;box-shadow:0 0 0 2px #fff;z-index:1}
@media (max-width:520px){.orb[aria-expanded=true] .badge{visibility:hidden}}
.caption{position:absolute;max-width:260px;background:#141922;color:#fff;padding:8px 12px;border-radius:12px;font-size:13px;pointer-events:none;box-shadow:0 6px 20px rgba(20,25,34,.25)}
.panel{position:absolute;pointer-events:auto;background:#fff;border:1px solid #dde3ee;border-radius:16px;box-shadow:0 18px 50px rgba(20,25,34,.2);display:flex;flex-direction:column;overflow:hidden}
header{display:flex;align-items:center;justify-content:space-between;padding:12px 14px;border-bottom:1px solid #eef1f6;background:linear-gradient(180deg,#f6f9ff,#fff)}
.role{margin-left:8px;font-size:11px;color:#3b55d9;background:#eef2ff;border-radius:999px;padding:2px 8px}
.x{border:0;background:none;font-size:20px;line-height:1;cursor:pointer;color:#5b6475;border-radius:6px;padding:2px 8px}
.msgs{flex:1;overflow:auto;padding:12px;display:flex;flex-direction:column;gap:8px}
.m{max-width:88%;padding:8px 12px;border-radius:14px;white-space:pre-wrap}
.m.me{align-self:flex-end;background:#3b55d9;color:#fff;border-bottom-right-radius:4px}
.m.nila{align-self:flex-start;background:#f1f4fa;border-bottom-left-radius:4px}
.cards{align-self:stretch;display:grid;gap:6px}
.fc{border:1px solid #e3e7ee;border-radius:10px;padding:8px 10px;background:#fff;display:grid;gap:2px}
.fc .t{font-weight:600}.fc .s{color:#5b6475;font-size:12px}
.sev{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
.sev.high{background:#c9302c}.sev.med{background:#d98a00}.sev.low{background:#17a673}
.fc a{font-size:12px;color:#3b55d9;text-decoration:none}
.pc{border:1px dashed #9fb2ff;background:#f7f9ff}
.fc a.l{font-weight:600}.src{color:#5b6475;font-size:11px;margin-top:2px}.err{color:#a02622}
.btns{display:flex;gap:8px;margin-top:6px}
.btns button{font:inherit;padding:5px 12px;border-radius:8px;border:1px solid #cfd6e3;background:#fff;cursor:pointer}
.btns .go{background:#3b55d9;color:#fff;border-color:#3b55d9}
.chips{display:flex;flex-wrap:wrap;gap:6px;padding:0 12px 8px}
.chips button{font:inherit;font-size:12px;padding:4px 10px;border-radius:999px;border:1px solid #d5dcf0;background:#f7f9ff;cursor:pointer;color:#3b55d9}
form{display:flex;gap:8px;padding:10px 12px;border-top:1px solid #eef1f6}
input{flex:1;font:inherit;padding:8px 10px;border:1px solid #cfd6e3;border-radius:10px;min-width:0}
.mic,.spk,.send{font:inherit;border:1px solid #cfd6e3;background:#fff;border-radius:10px;padding:0 10px;cursor:pointer;display:flex;align-items:center}
.mic:disabled{opacity:.45;cursor:not-allowed}
.mic.on{background:#c9302c;color:#fff;border-color:#c9302c;animation:nila-mic 1s ease-in-out infinite}
.spk[aria-pressed=false]{opacity:.5}
@keyframes nila-mic{0%,100%{box-shadow:0 0 0 0 rgba(201,48,44,.5)}50%{box-shadow:0 0 0 6px rgba(201,48,44,0)}}
.send{background:#3b55d9;color:#fff;border-color:#3b55d9}
button:focus-visible,input:focus-visible,a:focus-visible{outline:2px solid #3b55d9;outline-offset:2px}
.tabs{display:flex;gap:4px;padding:6px 12px 0;border-bottom:1px solid #eef1f6}
.tab{font:inherit;font-size:13px;border:0;background:none;padding:6px 10px;border-bottom:2px solid transparent;cursor:pointer;color:#5b6475}
.tab.on{color:#3b55d9;border-bottom-color:#3b55d9;font-weight:600}
.tab .n{display:inline-block;min-width:18px;padding:0 5px;margin-left:4px;border-radius:9px;background:#c9302c;color:#fff;font-size:11px;line-height:18px;text-align:center}
.finds{flex:1;overflow:auto;padding:12px;display:flex;flex-direction:column;gap:8px}
.finds .empty{color:#5b6475;padding:8px 2px}
.fc .meta{color:#5b6475;font-size:11px}
.evtoggle{font:inherit;font-size:11px;color:#3b55d9;background:none;border:0;padding:2px 0;cursor:pointer;text-decoration:underline}
.ev{border:1px solid #e3e7ee;border-radius:8px;padding:6px 8px;font-size:11px;color:#3a4150;background:#fafbfd;display:grid;gap:2px}
.ev a.l{font-weight:600;color:#3b55d9}
.fc .btns button:disabled{opacity:.6;cursor:default}
.face{position:absolute;inset:0;width:100%;height:100%;pointer-events:none}
.face .look{transform:translate(var(--lx,0px),var(--ly,0px));transition:transform .14s ease-out}
.face .e,.face .m{opacity:0;transition:opacity .09s}
.orb[data-face=happy] .e-arc,.orb[data-face=happy] .m-smile,
.orb[data-face=listen] .e-open,.orb[data-face=listen] .m-smile,
.orb[data-face=think] .e-open,.orb[data-face=think] .m-flat,
.orb[data-face=talk] .e-arc,
.orb[data-face=wide] .e-wide,.orb[data-face=wide] .m-o,
.orb[data-face=sad] .e-open,.orb[data-face=sad] .m-frown{opacity:1}
.orb[data-face=sad] .look{transform:translate(0,5px)}
.orb[data-blink] .e-arc,.orb[data-blink] .e-open,.orb[data-blink] .e-wide{opacity:0}
.orb[data-blink] .e-line{opacity:1}
.orb[data-face=think] .look{animation:nila-scan 2.2s ease-in-out infinite}
.orb[data-face=talk] .m-smile{animation:nila-talk-a .5s steps(1) infinite}
.orb[data-face=talk] .m-open{animation:nila-talk-b .5s steps(1) infinite}
.orb[data-face=wide] .look{animation:nila-startle .3s ease-out}
@keyframes nila-scan{0%,100%{transform:translate(-9px,-3px)}50%{transform:translate(9px,-3px)}}
@keyframes nila-talk-a{0%{opacity:1}50%{opacity:0}}
@keyframes nila-talk-b{0%{opacity:0}50%{opacity:1}}
@keyframes nila-startle{0%{transform:translate(0,-6px) scale(1.12)}100%{transform:translate(0,0) scale(1)}}
@media (prefers-reduced-motion:reduce){.orb[data-face=think] .look,.orb[data-face=talk] .m-smile,.orb[data-face=talk] .m-open,.orb[data-face=wide] .look{animation:none}.orb[data-face=talk] .m-open{opacity:0}.orb[data-face=talk] .m-smile{opacity:1}}
@media (prefers-reduced-motion:reduce){.mic.on{animation:none}.orb.snap{transition:none}.orb .body,.orb .ring,.orb .ticks{animation:none!important;transition:none}}
</style>
<div class="caption" hidden></div>
<button class="orb" type="button" aria-label="Nila assistant" aria-haspopup="dialog" aria-expanded="false" data-state="idle"><span class="ring" aria-hidden="true"></span><span class="body"><img src="/assets/nila_ai/images/nila_orb.png?v=2" srcset="/assets/nila_ai/images/nila_orb.png?v=2 1x, /assets/nila_ai/images/nila_orb@2x.png?v=2 2x" alt="" width="84" height="84" draggable="false"><svg class="face" viewBox="0 0 720 720" aria-hidden="true"><g transform="translate(382.7 329.75) rotate(-7.9)"><g class="look">
<g transform="translate(-82 0)">
<path class="e e-arc" d="M-27 9 Q0 -25 27 9" fill="none" stroke="#7cc0fb" stroke-width="12" stroke-linecap="round"/>
<path class="e e-line" d="M-27 3 L27 3" fill="none" stroke="#7cc0fb" stroke-width="12" stroke-linecap="round"/>
<g class="e e-open"><ellipse rx="17" ry="22" fill="#7cc0fb"/><circle cx="-5" cy="-8" r="5" fill="#e3f3ff"/></g>
<g class="e e-wide"><ellipse rx="21" ry="27" fill="#7cc0fb"/><circle cx="-6" cy="-10" r="6" fill="#e3f3ff"/></g>
</g>
<g transform="translate(82 0)">
<path class="e e-arc" d="M-27 9 Q0 -25 27 9" fill="none" stroke="#7cc0fb" stroke-width="12" stroke-linecap="round"/>
<path class="e e-line" d="M-27 3 L27 3" fill="none" stroke="#7cc0fb" stroke-width="12" stroke-linecap="round"/>
<g class="e e-open"><ellipse rx="17" ry="22" fill="#7cc0fb"/><circle cx="-5" cy="-8" r="5" fill="#e3f3ff"/></g>
<g class="e e-wide"><ellipse rx="21" ry="27" fill="#7cc0fb"/><circle cx="-6" cy="-10" r="6" fill="#e3f3ff"/></g>
</g>
<g transform="translate(1 28.6)">
<path class="m m-smile" d="M-15 0 Q0 13 15 0" fill="none" stroke="#7cc0fb" stroke-width="8" stroke-linecap="round"/>
<path class="m m-flat" d="M-12 4 L12 4" fill="none" stroke="#7cc0fb" stroke-width="8" stroke-linecap="round"/>
<ellipse class="m m-o" rx="10" ry="12" fill="#0f1b38" stroke="#7cc0fb" stroke-width="7"/>
<ellipse class="m m-open" rx="14" ry="10" fill="#0f1b38" stroke="#7cc0fb" stroke-width="7"/>
<path class="m m-frown" d="M-14 10 Q0 -3 14 10" fill="none" stroke="#7cc0fb" stroke-width="8" stroke-linecap="round"/>
</g></g></g></svg></span><svg class="ticks" viewBox="0 0 100 120" aria-hidden="true"><g stroke="#4a8df0" stroke-width="20" stroke-linecap="round"><line x1="22" y1="68" x2="40" y2="28"/><line x1="54" y1="90" x2="86" y2="62"/></g></svg><span class="badge" hidden>0</span></button>
<section class="panel" role="dialog" aria-label="Nila assistant" hidden>
  <header><div><strong>Nila</strong></div><button class="x" type="button" aria-label="Close chat">×</button></header>
  <div class="tabs" role="tablist"><button class="tab on" type="button" role="tab" aria-selected="true" data-tab="chat">Chat</button><button class="tab" type="button" role="tab" aria-selected="false" data-tab="finds">Findings <span class="n" hidden>0</span></button></div>
  <div class="finds" role="tabpanel" aria-live="polite" hidden></div>
  <div class="msgs" aria-live="polite"></div>
  <div class="chips"></div>
  <form>
    <button class="mic" type="button" aria-label="Hold to talk" aria-pressed="false" title="Hold to talk" hidden><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg></button>
    <button class="spk" type="button" aria-label="Spoken replies" aria-pressed="true" title="Spoken replies" hidden><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16 9a4 4 0 0 1 0 6M18.5 6.5a8 8 0 0 1 0 11"/></svg></button>
    <input type="text" placeholder="Type a command" aria-label="Command" autocomplete="off">
    <button class="send" type="submit">Send</button>
  </form>
</section>`;

	class NilaAssistant extends HTMLElement {
		constructor() {
			super();
			this.root = this.attachShadow({ mode: "open" });
			this.root.innerHTML = TEMPLATE;
			const $ = (s) => this.root.querySelector(s);
			this.orb = $(".orb");
			this.faceEl = $(".face");
			this.badge = $(".badge");
			this.cap = $(".caption");
			this.panel = $(".panel");
			this.msgs = $(".msgs");
			this.chips = $(".chips");
			this.input = $("input");
			this.enabled = false;
			this.chipTexts = [];
			this.busy = false;
			this.finds = $(".finds");
			this.tabBtns = this.root.querySelectorAll(".tab");
			this.tabN = $(".tab .n");
			this.formEl = $("form");
			this.micBtn = $(".mic");
			this.spkBtn = $(".spk");
			this.voiceCfg = { enabled: false, lang: "en-IN", name: "" };
			this.SR = null;
			this.rec = null;
			this.awaiting = null; // a spoken draft waiting for yes or no (not the staged-proposals list, which is this.pending)
			this.speaking = false;
			this.muted = false;
			this.tab = "chat";
			this.findings = [];
			this.pending = [];
			this.seen = new Set();
			this.unseen = 0;
			this.firstLoad = true;
			this.sig = "";
			this.state = "idle";
			this.queue = [];
			this.alertIdx = 0;
			this.run = 0;
			this.x = 0;
			this.y = 0;
			this.drag = null;
			this.capTimer = null;
			this.lastMoveT = 0;
			this.vel = { x: 0, y: 0 };
			this.pulse = 0;
		}

		disconnectedCallback() {
			clearTimeout(this.blinkTimer);
			clearTimeout(this.faceTimer);
			clearTimeout(this.sadTimer);
		}

		connectedCallback() {
			this.loadPos();
			this.place();
			this.tabBtns.forEach((b) =>
				b.addEventListener("click", () => this.setTab(b.dataset.tab))
			);
			this.reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
			this.initVoice();
			this.setState("idle");
			this.scheduleBlink();
			let pending = null;
			document.addEventListener("pointermove", (e) => {
				if (pending) return;
				pending = requestAnimationFrame(() => {
					pending = null;
					this.glanceAt(e.clientX, e.clientY);
				});
			});
			const o = this.orb;
			o.addEventListener("pointerdown", (e) => this.onDown(e));
			o.addEventListener("pointermove", (e) => this.onMove(e));
			o.addEventListener("pointerup", (e) => this.onUp(e));
			o.addEventListener("pointercancel", () => {
				this.drag = null;
				o.classList.remove("dragging");
			});
			o.addEventListener("keydown", (e) => this.onKey(e));
			this.root.querySelector(".x").addEventListener("click", () => this.close());
			this.root.querySelector("form").addEventListener("submit", (e) => {
				e.preventDefault();
				const t = this.input.value.trim();
				if (t) this.ask(t);
			});
			document.addEventListener("keydown", (e) => {
				if (e.altKey && e.key.toLowerCase() === "n") {
					e.preventDefault();
					if (this.enabled) this.toggle();
				} else if (e.key === "Escape" && !this.panel.hidden) this.close();
			});
			addEventListener("resize", () => {
				this.loadPos();
				this.place();
			});
		}

		loadPos() {
			let p = null;
			try {
				p = JSON.parse(localStorage.getItem("nila-orb-pos"));
			} catch (e) {
				// storage unavailable: use the default position
			}
			const fx = p && typeof p.fx === "number" ? p.fx : 1,
				fy = p && typeof p.fy === "number" ? p.fy : 0.85;
			this.x = fx * (innerWidth - SIZE);
			this.y = fy * (innerHeight - SIZE);
			this.clamp();
		}
		savePos() {
			try {
				localStorage.setItem(
					"nila-orb-pos",
					JSON.stringify({
						fx: this.x / Math.max(1, innerWidth - SIZE),
						fy: this.y / Math.max(1, innerHeight - SIZE),
					})
				);
			} catch (e) {
				// storage unavailable: position is simply not remembered
			}
		}
		resetPos() {
			try {
				localStorage.removeItem("nila-orb-pos");
			} catch (e) {
				// storage unavailable: position is simply not remembered
			}
			this.orb.classList.add("snap");
			this.loadPos();
			this.place();
			setTimeout(() => this.orb.classList.remove("snap"), 300);
		}
		clamp() {
			this.x = Math.max(8, Math.min(innerWidth - SIZE - 8, this.x));
			this.y = Math.max(8, Math.min(innerHeight - SIZE - 8, this.y));
		}
		place() {
			this.orb.style.left = this.x + "px";
			this.orb.style.top = this.y + "px";
			this.placeCaption();
			if (!this.panel.hidden) this.placePanel();
		}
		snap() {
			const nx = this.x + SIZE / 2 < innerWidth / 2 ? MARGIN : innerWidth - SIZE - MARGIN;
			this.vel.x = (nx - this.x) * 3;
			this.x = nx;
			this.clamp();
			this.orb.classList.add("snap");
			this.place();
			setTimeout(() => this.orb.classList.remove("snap"), 300);
		}
		placeCaption() {
			const c = this.cap;
			if (c.hidden) return;
			const w = c.offsetWidth,
				h = c.offsetHeight;
			let left = this.x + SIZE / 2 - w / 2;
			left = Math.max(8, Math.min(innerWidth - w - 8, left));
			let top = this.y - h - 10;
			if (top < 8) top = this.y + SIZE + 10;
			c.style.left = left + "px";
			c.style.top = top + "px";
		}
		placePanel() {
			const p = this.panel,
				vw = innerWidth,
				vh = innerHeight;
			if (vw < 520) {
				Object.assign(p.style, {
					left: "8px",
					right: "8px",
					top: "auto",
					bottom: "8px",
					width: "auto",
					height: Math.min(560, vh * 0.75) + "px",
				});
				return;
			}
			const w = 380,
				h = Math.min(520, vh - 32);
			let left = this.x + SIZE / 2 > vw / 2 ? this.x - w - 12 : this.x + SIZE + 12;
			left = Math.max(12, Math.min(vw - w - 12, left));
			let top = this.y + SIZE - h;
			top = Math.max(12, Math.min(vh - h - 12, top));
			Object.assign(p.style, {
				left: left + "px",
				top: top + "px",
				right: "auto",
				bottom: "auto",
				width: w + "px",
				height: h + "px",
			});
		}

		onDown(e) {
			if (e.pointerType === "mouse" && e.button !== 0) return;
			this.drag = {
				sx: e.clientX,
				sy: e.clientY,
				ox: this.x,
				oy: this.y,
				moved: false,
				id: e.pointerId,
			};
			this.orb.setPointerCapture(e.pointerId);
			this.pulse = 1;
			this.lastMoveT = e.timeStamp;
		}
		onMove(e) {
			const d = this.drag;
			if (!d || e.pointerId !== d.id) return;
			const dx = e.clientX - d.sx,
				dy = e.clientY - d.sy;
			if (!d.moved && Math.hypot(dx, dy) < 5) return;
			d.moved = true;
			this.orb.classList.add("dragging");
			const nx = d.ox + dx,
				ny = d.oy + dy,
				dtm = Math.max(1, e.timeStamp - this.lastMoveT);
			this.vel.x = this.vel.x * 0.5 + ((nx - this.x) / dtm) * 500;
			this.vel.y = this.vel.y * 0.5 + ((ny - this.y) / dtm) * 500;
			this.lastMoveT = e.timeStamp;
			this.x = nx;
			this.y = ny;
			this.clamp();
			this.place();
		}
		onUp() {
			const d = this.drag;
			if (!d) return;
			this.drag = null;
			this.orb.classList.remove("dragging");
			if (d.moved) {
				this.snap();
				this.savePos();
			} else this.toggle();
		}
		onKey(e) {
			const step = e.shiftKey ? 40 : 10;
			const mv = {
				ArrowLeft: [-step, 0],
				ArrowRight: [step, 0],
				ArrowUp: [0, -step],
				ArrowDown: [0, step],
			}[e.key];
			if (mv) {
				e.preventDefault();
				this.x += mv[0];
				this.y += mv[1];
				this.clamp();
				this.place();
				this.savePos();
			} else if (e.key === "Enter" || e.key === " ") {
				e.preventDefault();
				this.toggle();
			}
		}

		setState(s) {
			if (s === "alert" && this.state === "alert") return; // a refresh must not re-startle the face
			this.state = s;
			this.orb.dataset.state = s;
			clearTimeout(this.faceTimer);
			this.orb.dataset.face = FACES[s] || "happy";
			// An alert startles for a moment, then settles back to a smile while the orb keeps hopping.
			if (s === "alert") {
				this.faceTimer = setTimeout(() => {
					if (this.state === "alert") this.orb.dataset.face = "happy";
				}, 1800);
			}
		}
		/* A short sad face for an error or a refusal, then back to whatever the orb was doing. */
		showSad(ms = 2600) {
			this.setState("sad");
			clearTimeout(this.sadTimer);
			this.sadTimer = setTimeout(() => {
				if (this.state === "sad") this.idleState();
			}, ms);
		}
		/* Blink at random intervals while the face is calm. Reduced motion: never. */
		scheduleBlink() {
			if (this.reduceMotion) return;
			this.blinkTimer = setTimeout(() => {
				const calm = ["happy", "listen", "wide"].includes(this.orb.dataset.face);
				if (calm && !this.orb.hidden) {
					this.orb.dataset.blink = "1";
					setTimeout(() => delete this.orb.dataset.blink, 130);
				}
				this.scheduleBlink();
			}, 2500 + Math.random() * 3500);
		}
		/* The eyes drift toward the pointer, a few pixels at most. */
		glanceAt(x, y) {
			if (this.reduceMotion || this.orb.hidden) return;
			if (["think", "sad"].includes(this.orb.dataset.face)) return;
			const r = this.orb.getBoundingClientRect();
			const nx = Math.max(-1, Math.min(1, (x - (r.left + r.width / 2)) / 320));
			const ny = Math.max(-1, Math.min(1, (y - (r.top + r.height / 2)) / 320));
			this.faceEl.style.setProperty("--lx", (nx * 9).toFixed(1) + "px");
			this.faceEl.style.setProperty("--ly", (ny * 6).toFixed(1) + "px");
		}
		updateBadge() {
			const n = this.findings.filter((f) => f.status === "Open").length;
			this.badge.hidden = !n;
			this.badge.textContent = n;
			this.tabN.hidden = !n;
			this.tabN.textContent = n;
		}
		idleState() {
			if (this.speaking) return this.setState("speaking");
			this.setState(this.unseen > 0 && this.panel.hidden ? "alert" : "idle");
		}
		showCaption(text, ms) {
			if (!this.panel.hidden) return;
			clearTimeout(this.capTimer);
			this.cap.textContent = text;
			this.cap.hidden = false;
			this.placeCaption();
			if (ms)
				this.capTimer = setTimeout(() => {
					this.cap.hidden = true;
				}, ms);
		}
		hideCaption() {
			clearTimeout(this.capTimer);
			this.cap.hidden = true;
		}

		setup(config) {
			this.enabled = !!(config && config.enabled);
			this.chipTexts = (config && config.chips) || [];
			this.orb.hidden = !this.enabled;
			this.chips.textContent = "";
			this.voiceCfg = {
				enabled: !!(config && config.voice),
				lang: (config && config.voice_language) || "en-IN",
				name: (config && config.voice_name) || "",
				server: !!(config && config.voice_server),
			};
			this.SR = window.SpeechRecognition || window.webkitSpeechRecognition || null;
			this.micBtn.hidden = this.spkBtn.hidden = !this.voiceCfg.enabled;
			this.micBtn.disabled = !this.SR;
			this.micBtn.title = this.SR ? "Hold to talk" : "This browser cannot recognise speech";
			this.detectBrave();
			try {
				this.muted = localStorage.getItem("nila-voice-muted") === "1";
			} catch (e) {
				/* storage unavailable: replies are spoken */
			}
			this.spkBtn.setAttribute("aria-pressed", String(!this.muted));
			this.chipTexts.forEach((t) => {
				const b = document.createElement("button");
				b.type = "button";
				b.textContent = t;
				b.addEventListener("click", () => this.ask(t));
				this.chips.appendChild(b);
			});
		}

		/* Brave offers the speech API but blocks the speech service behind it, so every attempt fails. Say so instead of failing. */
		detectBrave() {
			this.brave = false;
			const b = navigator.brave;
			if (!b || typeof b.isBrave !== "function") return;
			Promise.resolve(b.isBrave())
				.then((is) => {
					this.brave = !!is;
					if (this.brave) this.micBtn.title = BRAVE_VOICE;
				})
				.catch(() => {
					/* not Brave, or it would not say: the normal error messages still apply */
				});
		}
		initVoice() {
			const m = this.micBtn;
			m.addEventListener("pointerdown", (e) => {
				e.preventDefault();
				this.startListening();
			});
			["pointerup", "pointerleave", "pointercancel"].forEach((ev) =>
				m.addEventListener(ev, () => this.stopListening())
			);
			m.addEventListener("keydown", (e) => {
				if ((e.key === " " || e.key === "Enter") && !e.repeat) {
					e.preventDefault();
					this.startListening();
				}
			});
			m.addEventListener("keyup", (e) => {
				if (e.key === " " || e.key === "Enter") this.stopListening();
			});
			this.spkBtn.addEventListener("click", () => {
				this.muted = !this.muted;
				this.spkBtn.setAttribute("aria-pressed", String(!this.muted));
				if (this.muted) this.stopSpeech();
				else this.speak("Voice is on.");
				try {
					localStorage.setItem("nila-voice-muted", this.muted ? "1" : "0");
				} catch (e) {
					/* storage unavailable: the choice lasts until the page reloads */
				}
			});
		}
		voiceHint() {
			try {
				if (localStorage.getItem("nila-voice-hint")) return;
				localStorage.setItem("nila-voice-hint", "1");
			} catch (e) {
				/* storage unavailable: show the hint every time */
			}
			this.addMsg(
				"nila",
				"A note on voice: your browser turns your speech into text. In some browsers, such as Chrome and Edge, that audio is processed by the browser's speech service. I only receive the text, and I never store audio."
			);
		}
		startListening() {
			if (!this.SR || this.rec || this.busy) return;
			if (this.brave) {
				this.addMsg("nila", BRAVE_VOICE);
				return;
			}
			this.stopSpeech();
			const rec = new this.SR();
			rec.lang = this.voiceCfg.lang;
			rec.interimResults = true;
			rec.continuous = false;
			rec.maxAlternatives = 1;
			let finalText = "";
			let failed = false;
			rec.onresult = (e) => {
				let interim = "";
				for (let i = e.resultIndex; i < e.results.length; i++) {
					const r = e.results[i];
					if (r.isFinal) finalText += r[0].transcript;
					else interim += r[0].transcript;
				}
				this.input.value = (finalText + interim).trim();
			};
			rec.onerror = (e) => {
				failed = true;
				this.voiceError(e.error);
			};
			rec.onend = () => {
				this.rec = null;
				this.micBtn.classList.remove("on");
				this.micBtn.setAttribute("aria-pressed", "false");
				if (this.state === "listening") this.idleState();
				const heard = (finalText || this.input.value).trim();
				this.input.value = "";
				if (heard) this.heard(heard);
				else if (!failed)
					this.addMsg(
						"nila",
						"I didn't catch that. Hold the microphone button and try again."
					);
			};
			this.rec = rec;
			this.micBtn.classList.add("on");
			this.micBtn.setAttribute("aria-pressed", "true");
			this.setState("listening");
			this.voiceHint();
			try {
				rec.start();
			} catch (e) {
				this.rec = null;
				this.micBtn.classList.remove("on");
				this.idleState();
			}
		}
		stopListening() {
			if (!this.rec) return;
			try {
				this.rec.stop();
			} catch (e) {
				/* it had already stopped */
			}
		}
		voiceError(code) {
			const say = {
				"not-allowed":
					"Microphone access was blocked. Allow it in your browser's site settings and try again.",
				"service-not-allowed": "This browser does not allow speech recognition here.",
				"audio-capture": "I couldn't find a microphone.",
				"no-speech": "I didn't hear anything. Hold the microphone button while you speak.",
				network:
					"This browser could not reach its speech service. Check your connection. Brave and some privacy settings block that service: use Chrome or Edge, or type.",
			};
			this.addMsg(
				"nila",
				say[code] || "Speech recognition stopped unexpectedly. You can still type."
			);
		}
		/* A spoken request. While a draft waits for confirmation, "yes" and "no" answer it. */
		heard(text) {
			const p = this.awaiting;
			if (p) {
				if (
					/^\s*(yes|yeah|yep|confirm|confirmed|stage it|go ahead|do it|ok|okay|sure)\b/i.test(
						text
					)
				)
					return p.confirm();
				if (/^\s*(no|nope|cancel|stop|never\s?mind|don'?t)\b/i.test(text))
					return p.cancel();
				p.cancel(true);
			}
			this.ask(text, { voice: true });
		}
		/* A young, natural-sounding female voice if the browser has one. Voices differ by device, so this is a ranking, not a promise. */
		pickVoice() {
			if (!("speechSynthesis" in window)) return null;
			const voices = speechSynthesis.getVoices() || [];
			if (!voices.length) return null;
			const wanted = (this.voiceCfg.name || "").toLowerCase();
			if (wanted) {
				const hit = voices.find((v) => v.name.toLowerCase().includes(wanted));
				if (hit) return hit;
			}
			const base = (this.voiceCfg.lang || "en").slice(0, 2).toLowerCase();
			const female = [
				"aria",
				"jenny",
				"sonia",
				"neerja",
				"heera",
				"zira",
				"samantha",
				"ava",
				"allison",
				"susan",
				"serena",
				"karen",
				"moira",
				"tessa",
				"veena",
				"natasha",
				"libby",
				"emma",
				"olivia",
				"hazel",
				"female",
			];
			const male =
				/\b(david|mark|james|george|daniel|alex|fred|ravi|hemant|rishi|guy|ryan|brian|thomas|male)\b/;
			const score = (v) => {
				const n = v.name.toLowerCase();
				const lang = v.lang.toLowerCase().replace("_", "-");
				if (!lang.startsWith(base)) return -1;
				let sc = 20;
				if (lang === (this.voiceCfg.lang || "").toLowerCase()) sc += 4;
				const i = female.findIndex((f) => n.includes(f));
				if (i >= 0) sc += 30 - i;
				if (male.test(n)) sc -= 40;
				if (/natural|neural|online/.test(n)) sc += 12;
				if (/espeak|compact/.test(n)) sc -= 10;
				return sc;
			};
			const ranked = voices
				.map((v) => [score(v), v])
				.filter((x) => x[0] >= 0)
				.sort((a, b) => b[0] - a[0]);
			return ranked.length ? ranked[0][1] : null;
		}
		/* Browsers load voices late, so wait briefly for them before deciding there are none. */
		voicesReady() {
			return new Promise((resolve) => {
				const have = () => speechSynthesis.getVoices() || [];
				if (have().length) return resolve(have());
				const finish = () => {
					speechSynthesis.removeEventListener("voiceschanged", finish);
					resolve(have());
				};
				speechSynthesis.addEventListener("voiceschanged", finish);
				setTimeout(finish, 1500);
			});
		}
		/* Stop whatever Nila is saying, from the server voice or the browser's. */
		stopSpeech() {
			if ("speechSynthesis" in window) speechSynthesis.cancel();
			if (this.audioEl) {
				this.audioEl.onended = this.audioEl.onerror = null;
				this.audioEl.pause();
				this.audioEl = null;
				this.speaking = false;
			}
		}
		/* The server voice: audio generated from her reply text, the same in every browser. Returns false to fall back. */
		async speakFromServer(text) {
			try {
				const r = (await this.call("speak", { text })).message;
				if (!r || r.mode !== "server" || !r.audio) return false;
				this.stopSpeech();
				const a = new Audio("data:" + r.mime + ";base64," + r.audio);
				this.audioEl = a;
				const done = () => {
					if (this.audioEl === a) this.audioEl = null;
					this.speaking = false;
					if (this.state === "speaking") this.idleState();
				};
				a.onended = done;
				a.onerror = done;
				this.speaking = true;
				if (this.state !== "listening" && this.state !== "thinking")
					this.setState("speaking");
				await a.play(); // refused before the first click, or on a broken clip: the caller falls back
				return true;
			} catch (e) {
				this.speaking = false;
				return false;
			}
		}
		async speak(text) {
			if (!this.voiceCfg.enabled || this.muted || !text) return;
			if (this.voiceCfg.server && (await this.speakFromServer(text))) return;
			return this.speakInBrowser(text);
		}
		async speakInBrowser(text) {
			if (!("speechSynthesis" in window)) return;
			await this.voicesReady(); // voices load late; with none we still try the browser's default voice
			speechSynthesis.cancel();
			const u = new SpeechSynthesisUtterance(
				String(text).replace(/\s+/g, " ").slice(0, 300)
			);
			const v = this.pickVoice();
			if (v) {
				u.voice = v;
				u.lang = v.lang;
			} else u.lang = this.voiceCfg.lang;
			u.pitch = 1.12; // a little higher and quicker reads as a young woman
			u.rate = 1.04;
			let started = false;
			// If nothing starts, say so once instead of staying silent: it is a browser or device limit.
			const watch = setTimeout(() => {
				if (started || this.warnedNoVoice) return;
				this.warnedNoVoice = true;
				this.addMsg(
					"nila",
					"I can't speak aloud here: this browser did not start any speech. You can still read my answers and use the microphone. On Linux, speech-dispatcher with espeak-ng must be installed; Chrome on Windows or macOS usually has voices built in."
				);
			}, 3000);
			u.onstart = () => {
				started = true;
				clearTimeout(watch);
				this.speaking = true;
				if (this.state !== "listening" && this.state !== "thinking")
					this.setState("speaking");
			};
			const done = () => {
				clearTimeout(watch);
				this.speaking = false;
				if (this.state === "speaking") this.idleState();
			};
			u.onend = done;
			u.onerror = (e) => {
				done();
				const code = e && e.error;
				if (
					code &&
					code !== "canceled" &&
					code !== "interrupted" &&
					!this.warnedSpeakError
				) {
					this.warnedSpeakError = true;
					this.addMsg(
						"nila",
						"I couldn't speak that aloud (" +
							code +
							"). Your browser may be blocking sound until you click the page, or its voice is unavailable."
					);
				}
			};
			speechSynthesis.speak(u);
		}

		/* The read-back: what would be staged, in words, with Confirm and Cancel. Staging is never applying. */
		confirmCard(c) {
			const d = document.createElement("div");
			d.className = "fc pc";
			const t = document.createElement("div");
			t.className = "t";
			t.textContent = "Please confirm";
			const s = document.createElement("div");
			s.className = "s";
			s.textContent = c.text;
			const b = document.createElement("div");
			b.className = "btns";
			const go = document.createElement("button");
			go.type = "button";
			go.className = "go";
			go.textContent = "Confirm";
			const no = document.createElement("button");
			no.type = "button";
			no.textContent = "Cancel";
			const clear = () => {
				if (this.awaiting && this.awaiting.name === c.name) this.awaiting = null;
				clearTimeout(timer);
			};
			const finish = (msg, isErr) => {
				clear();
				b.remove();
				const r = document.createElement("div");
				r.className = "s" + (isErr ? " err" : "");
				r.textContent = msg;
				d.appendChild(r);
			};
			const timer = setTimeout(
				() => finish("That confirmation expired. Ask me again."),
				(c.expires_in || 120) * 1000
			);
			go.addEventListener("click", async () => {
				go.disabled = no.disabled = true;
				try {
					const r = (await this.call("confirm_voice", { name: c.name })).message;
					finish("Staged.");
					if (r.proposal_card) d.appendChild(this.proposalCard(r.proposal_card));
					this.speak(
						r.proposal_card && r.proposal_card.shadow
							? "Done. I've noted it as a suggestion for you."
							: "Done. The draft is ready for you to review and apply."
					);
				} catch (e) {
					finish(this.errText(e), true);
				}
			});
			no.addEventListener("click", async (ev) => {
				const quiet = ev && ev.quiet;
				go.disabled = no.disabled = true;
				try {
					await this.call("cancel_voice", { name: c.name });
					finish("Cancelled. Nothing was staged.");
					if (!quiet) this.speak("Okay, cancelled.");
				} catch (e) {
					finish(this.errText(e), true);
				}
			});
			this.awaiting = {
				name: c.name,
				confirm: () => go.click(),
				cancel: (quiet) => no.dispatchEvent(Object.assign(new Event("click"), { quiet })),
			};
			b.append(go, no);
			d.append(t, s, b);
			return d;
		}

		setTab(name) {
			this.tab = name;
			const finds = name === "finds";
			this.finds.hidden = !finds;
			this.msgs.hidden = finds;
			this.chips.hidden = finds;
			this.formEl.hidden = finds;
			this.tabBtns.forEach((b) => {
				const on = b.dataset.tab === name;
				b.classList.toggle("on", on);
				b.setAttribute("aria-selected", String(on));
			});
			if (finds) {
				this.renderFindings();
				this.markSeen();
			} else this.input.focus();
		}
		markSeen() {
			this.findings.forEach((f) => this.seen.add(f.name));
			this.unseen = 0;
			this.idleState();
		}
		async refreshFindings() {
			try {
				const [f, pr] = await Promise.all([
					this.call("my_findings", {}),
					this.call("my_proposals", {}),
				]);
				const before = new Set(this.findings.map((x) => x.name));
				this.findings = f.message || [];
				this.pending = pr.message || [];
				const sig = JSON.stringify([this.findings, this.pending]);
				const changed = sig !== this.sig;
				this.sig = sig;
				const open = this.findings.filter((x) => x.status === "Open");
				const fresh = open.filter((x) => !this.seen.has(x.name));
				this.unseen = fresh.length;
				if (!this.panel.hidden && this.tab === "finds") this.markSeen();
				this.updateBadge();
				this.idleState();
				if (!this.firstLoad && this.panel.hidden) {
					const added = open.find((x) => !before.has(x.name));
					if (added) this.showCaption("New: " + added.message, 4500);
				}
				this.firstLoad = false;
				// Re-render only when something changed, so buttons never move under the pointer.
				if (this.tab === "finds" && changed) this.renderFindings();
			} catch (e) {
				/* findings are optional: chat keeps working without them */
			}
		}
		findingCard(f) {
			const d = document.createElement("div");
			d.className = "fc";
			const t = document.createElement("div");
			t.className = "t";
			const sev = document.createElement("span");
			const level = { High: "high", Medium: "med", Low: "low" }[f.severity] || "low";
			sev.className = "sev " + level;
			sev.setAttribute("aria-label", f.severity + " severity");
			t.append(sev, f.message);
			const meta = document.createElement("div");
			meta.className = "meta";
			meta.textContent =
				f.status + (f.reopen_count ? " · came back " + f.reopen_count + "x" : "");
			d.append(t, meta);
			if (f.ref_doctype && f.ref_name) {
				const row = document.createElement("div");
				row.className = "s";
				row.appendChild(this.link(f.ref_doctype, f.ref_name));
				d.appendChild(row);
			}
			const out = document.createElement("div");
			out.className = "s";
			const act = async (method, args) => {
				d.querySelectorAll("button").forEach((b) => (b.disabled = true));
				try {
					const r = (await this.call(method, args)).message;
					await this.refreshFindings();
					return r;
				} catch (e) {
					out.className = "s err";
					out.textContent = this.errText(e);
					d.querySelectorAll("button").forEach((b) => (b.disabled = false));
				}
			};
			const staged =
				f.status === "Fix Drafted" && this.pending.find((p) => p.name === f.proposal);
			if (staged)
				d.appendChild(
					this.proposalCard(staged, () => setTimeout(() => this.refreshFindings(), 800))
				);
			else if (f.status === "Fix Drafted") {
				out.textContent =
					"A fix was staged. It stays here until the next check confirms it.";
			}
			const btns = document.createElement("div");
			btns.className = "btns";
			const add = (label, fn, primary) => {
				const b = document.createElement("button");
				b.type = "button";
				b.textContent = label;
				if (primary) b.className = "go";
				b.addEventListener("click", fn);
				btns.appendChild(b);
			};
			if (f.status === "Open")
				add("Acknowledge", () => act("acknowledge_finding", { name: f.name }));
			if (f.status === "Open" || f.status === "Acknowledged")
				add("Snooze 7 days", () => act("snooze_finding", { name: f.name, days: 7 }));
			if (f.can_draft_fix && (f.status === "Open" || f.status === "Acknowledged"))
				add(
					"Draft fix",
					async () => {
						d.querySelectorAll("button").forEach((b) => (b.disabled = true));
						try {
							const r = (await this.call("draft_finding_fix", { name: f.name }))
								.message;
							btns.remove();
							if (r.proposal_card)
								d.appendChild(
									this.proposalCard(r.proposal_card, () =>
										setTimeout(() => this.refreshFindings(), 800)
									)
								);
						} catch (e) {
							out.className = "s err";
							out.textContent = this.errText(e);
							d.querySelectorAll("button").forEach((b) => (b.disabled = false));
						}
					},
					true
				);
			if (btns.children.length) d.appendChild(btns);
			d.appendChild(out);
			return d;
		}
		renderFindings() {
			this.finds.textContent = "";
			const live = this.findings.filter((f) => f.status !== "Resolved");
			if (!live.length) {
				const e = document.createElement("div");
				e.className = "empty";
				e.textContent = "Nothing needs you right now.";
				this.finds.appendChild(e);
				return;
			}
			live.forEach((f) => this.finds.appendChild(this.findingCard(f)));
		}

		toggle() {
			this.panel.hidden ? this.open() : this.close();
		}
		open() {
			this.hideCaption();
			this.panel.hidden = false;
			this.orb.setAttribute("aria-expanded", "true");
			this.placePanel();
			if (!this.msgs.children.length)
				this.addMsg(
					"nila",
					"Hi, I'm Nila. Ask me about your work, or tap a suggestion. I act with your permissions only, and I never submit or approve anything."
				);
			this.refreshFindings();
			if (this.tab === "chat") this.input.focus();
			else this.markSeen();
		}
		close() {
			this.panel.hidden = true;
			this.orb.setAttribute("aria-expanded", "false");
			this.orb.focus();
		}

		addMsg(who, text, nodes) {
			const m = document.createElement("div");
			m.className = "m " + who;
			m.textContent = text;
			this.msgs.appendChild(m);
			if (nodes && nodes.length) {
				const wrap = document.createElement("div");
				wrap.className = "cards";
				nodes.forEach((n) => wrap.appendChild(n));
				this.msgs.appendChild(wrap);
			}
			this.msgs.scrollTop = this.msgs.scrollHeight;
			return m;
		}
		link(doctype, name) {
			const a = document.createElement("a");
			a.className = "l";
			a.textContent = name;
			a.target = "_blank";
			a.rel = "noopener";
			a.href = "/desk/" + frappe.router.slug(doctype) + "/" + encodeURIComponent(name);
			return a;
		}
		/* Rows come from documents the user can read. Everything is set with textContent, never innerHTML. */
		rowCards(rows, source) {
			const out = rows.slice(0, 8).map((r) => {
				const d = document.createElement("div");
				d.className = "fc";
				const t = document.createElement("div");
				t.className = "t";
				t.appendChild(
					source && r.name
						? this.link(source, r.name)
						: document.createTextNode(String(r.name || Object.values(r)[0] || ""))
				);
				const s = document.createElement("div");
				s.className = "s";
				s.textContent = Object.entries(r)
					.filter(
						([k, v]) => k !== "name" && v !== null && v !== "" && typeof v !== "object"
					)
					.slice(0, 5)
					.map(([k, v]) => v)
					.join(" · ");
				d.append(t, s);
				return d;
			});
			if (rows.length > 8) {
				const m = document.createElement("div");
				m.className = "src";
				m.textContent = "…and " + (rows.length - 8) + " more";
				out.push(m);
			}
			return out;
		}
		/* Evidence drawer: where an answer came from, what was asked of the database, and whether any model saw data. */
		evidence(r) {
			const rc = r.receipt;
			if (!rc) return null;
			const steps = (rc.steps || [rc]).filter((st) => st && st.tool && !st.refused);
			if (!steps.length && !rc.sent_to_model) return null;
			const wrap = document.createElement("div");
			const toggle = document.createElement("button");
			toggle.type = "button";
			toggle.className = "evtoggle";
			toggle.textContent = "Evidence";
			toggle.setAttribute("aria-expanded", "false");
			const box = document.createElement("div");
			box.className = "ev";
			box.hidden = true;
			const line = (label, value) => {
				const d = document.createElement("div");
				d.className = "evl";
				const b = document.createElement("b");
				b.textContent = label + " ";
				d.append(b, document.createTextNode(value));
				box.appendChild(d);
				return d;
			};
			line(
				"Model:",
				rc.sent_to_model
					? "A model helped (" +
							[rc.provider, rc.model].filter(Boolean).join(" / ") +
							"), " +
							(rc.tokens_in || 0) +
							" tokens in, " +
							(rc.tokens_out || 0) +
							" out."
					: "None. This was answered straight from your database."
			);
			steps.forEach((st) => {
				line("Tool:", st.title || st.tool);
				const args = Object.entries(st.args || {})
					.map(([k, v]) => k + "=" + v)
					.join(", ");
				if (args) line("Arguments:", args);
				if (st.source)
					line(
						"Source:",
						st.source + (st.row_count != null ? " · " + st.row_count + " row(s)" : "")
					);
				const filters = (st.filters || [])
					.map((f) => (Array.isArray(f) ? f.join(" ") : String(f)))
					.join("; ");
				if (filters) line("Filters:", filters);
				if (st.withheld && st.withheld.length)
					line("Withheld from the model:", st.withheld.join(", "));
			});
			const src = steps.length ? steps[steps.length - 1].source : null;
			const rows = (r.rows || []).filter((x) => x && x.name);
			if (src && src !== "Nila Proposal" && rows.length) {
				const d = line("Records:", "");
				rows.slice(0, 8).forEach((x, i) => {
					if (i) d.append(", ");
					d.appendChild(this.link(src, x.name));
				});
			}
			toggle.addEventListener("click", () => {
				box.hidden = !box.hidden;
				toggle.setAttribute("aria-expanded", String(!box.hidden));
				if (!box.hidden) this.msgs.scrollTop = this.msgs.scrollHeight;
			});
			wrap.append(toggle, box);
			return wrap;
		}
		errText(err) {
			try {
				const body = err.responseJSON || JSON.parse(err.responseText);
				const msgs = JSON.parse(body._server_messages || "[]");
				const t = msgs
					.map((m) => JSON.parse(m).message)
					.join(" ")
					.replace(/<[^>]+>/g, "");
				if (t) return t;
			} catch (e) {
				/* fall through */
			}
			return "That did not work. Please try again.";
		}
		call(method, args) {
			return frappe.call({
				method: "nila_ai.api." + method,
				args,
				type: "POST",
				silent: true,
			});
		}
		proposalCard(p, onDone) {
			const d = document.createElement("div");
			d.className = "fc pc";
			const t = document.createElement("div");
			t.className = "t";
			t.textContent = p.summary;
			const s = document.createElement("div");
			s.className = "s";
			s.textContent = "Staged only. Nothing is saved until you press Apply.";
			if (p.shadow) {
				// Shadow mode: a suggestion to act on yourself. There is nothing to apply, and Nila checks later whether it matched.
				s.textContent =
					"Suggestion only. Apply is off for this tool until an administrator turns it on. Nila will check later whether this matched what you did.";
				d.append(t, s);
				return d;
			}
			const b = document.createElement("div");
			b.className = "btns";
			const go = document.createElement("button");
			go.type = "button";
			go.className = "go";
			go.textContent = "Apply";
			const no = document.createElement("button");
			no.type = "button";
			no.textContent = "Reject";
			const done = (msg, node, isErr) => {
				if (onDone) onDone();
				b.remove();
				const r = document.createElement("div");
				r.className = "s" + (isErr ? " err" : "");
				r.textContent = msg;
				if (node) r.append(" ", node);
				d.appendChild(r);
			};
			go.addEventListener("click", async () => {
				go.disabled = no.disabled = true;
				try {
					const r = (await this.call("apply_proposal", { name: p.name })).message;
					done(
						"Applied as you: draft created. Nothing was submitted.",
						this.link(r.doctype, r.name)
					);
				} catch (e) {
					done(this.errText(e), null, true);
				}
			});
			no.addEventListener("click", async () => {
				go.disabled = no.disabled = true;
				try {
					await this.call("reject_proposal", { name: p.name });
					done("Rejected. Nothing was saved.");
				} catch (e) {
					done(this.errText(e), null, true);
				}
			});
			b.append(go, no);
			d.append(t, s, b);
			return d;
		}

		async ask(text, opts = {}) {
			if (this.busy) return;
			this.busy = true;
			this.addMsg("me", text);
			this.input.value = "";
			this.setState("thinking");
			let sad = false;
			try {
				const r =
					(await this.call("ask", { text, voice: opts.voice ? 1 : 0 })).message || {};
				sad = r.status === "Refused" || r.status === "Error";
				if (r.status === "Confirm" && r.confirmation) {
					this.addMsg("nila", r.confirmation.text, [this.confirmCard(r.confirmation)]);
					this.speak(r.confirmation.text);
				} else {
					const nodes = this.rowCards(r.rows || [], r.receipt && r.receipt.source);
					if (r.proposal_card) nodes.push(this.proposalCard(r.proposal_card));
					const ev = this.evidence(r);
					if (ev) nodes.push(ev);
					this.addMsg("nila", r.text || "I have nothing to add.", nodes);
					this.speak(r.text);
				}
			} catch (e) {
				sad = true;
				this.addMsg("nila", this.errText(e));
			} finally {
				this.busy = false;
				if (sad) this.showSad();
				else this.idleState();
				if (!opts.voice) this.input.focus();
			}
		}
	}
	customElements.define("nila-assistant", NilaAssistant);

	function start() {
		const cfg = window.frappe && frappe.boot && frappe.boot.nila;
		if (
			!cfg ||
			!cfg.enabled ||
			frappe.session.user === "Guest" ||
			document.querySelector("nila-assistant")
		)
			return;
		const el = document.createElement("nila-assistant");
		el.setup(cfg);
		document.body.appendChild(el);
		el.refreshFindings();
		if (frappe.realtime && frappe.realtime.on)
			frappe.realtime.on("nila_findings_changed", () => el.refreshFindings());
	}
	if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
	else start();
})();
