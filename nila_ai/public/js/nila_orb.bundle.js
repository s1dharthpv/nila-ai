/* Nila AI desk orb. This file is the UI source; the static design reference is NilaAI/mock/index.html.
   No build step. All server calls go through frappe.call, which adds the CSRF token. */
(function () {
	"use strict";
	const SIZE = 72,
		MARGIN = 16,
		CV = 88;
	const wait = (ms) => new Promise((r) => setTimeout(r, ms));
	const STATE_P = {
		idle: { amp: 1, spd: 1, swirl: 0.25 },
		listening: { amp: 1.4, spd: 1.7, swirl: 0.5 },
		thinking: { amp: 1.1, spd: 2.8, swirl: 1.5 },
		speaking: { amp: 1.5, spd: 2.1, swirl: 0.7 },
		alert: { amp: 1.35, spd: 1.7, swirl: 0.45 },
	};
	/* Frappe Espresso light palette, 500 tones, read from frappe/public/css/espresso/colors.css */
	const FR = {
		cyan: [59, 189, 229],
		blue: [13, 142, 248],
		violet: [119, 87, 238],
		purple: [156, 69, 227],
		pink: [227, 74, 166],
		orange: [232, 108, 19],
		yellow: [237, 186, 19],
		green: [67, 172, 121],
		red: [224, 52, 52],
	};
	const RING = [FR.cyan, FR.blue, FR.violet, FR.purple, FR.pink, FR.orange, FR.yellow, FR.green];
	const WARM = [FR.pink, FR.red, FR.orange, FR.yellow, FR.orange, FR.red];
	const lerpC = (a, b, u) => [
		a[0] + (b[0] - a[0]) * u,
		a[1] + (b[1] - a[1]) * u,
		a[2] + (b[2] - a[2]) * u,
	];
	const ringAt = (arr, q) => {
		const n = arr.length;
		q = ((q % n) + n) % n;
		const i = Math.floor(q);
		return lerpC(arr[i], arr[(i + 1) % n], q - i);
	};
	const css = (c, a = 1) => `rgba(${c[0] | 0},${c[1] | 0},${c[2] | 0},${a})`;

	const TEMPLATE = `
<style>
:host{position:fixed;inset:0;pointer-events:none;z-index:2147483000;font:14px/1.45 Inter,system-ui,sans-serif;color:#141922}
*{box-sizing:border-box}
[hidden]{display:none!important}
.orb{--g:rgba(111,140,255,.45);position:absolute;width:72px;height:72px;border-radius:50%;border:0;padding:0;background:none;pointer-events:auto;cursor:grab;touch-action:none}
.orb canvas{position:absolute;left:-8px;top:-8px;width:88px;height:88px;pointer-events:none;filter:drop-shadow(0 8px 12px var(--g))}
.orb.dragging{cursor:grabbing}
.orb.snap{transition:left .25s ease,top .25s ease}
.orb:focus-visible{outline:3px solid #141922;outline-offset:4px}
.badge{position:absolute;top:-4px;right:-4px;min-width:20px;height:20px;border-radius:10px;background:#c9302c;color:#fff;font:600 11px/20px sans-serif;text-align:center;padding:0 5px;box-shadow:0 0 0 2px #fff;z-index:1}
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
.mic,.send{font:inherit;border:1px solid #cfd6e3;background:#fff;border-radius:10px;padding:0 10px;cursor:pointer;display:flex;align-items:center}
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
@media (prefers-reduced-motion:reduce){.orb.snap{transition:none}}
</style>
<div class="caption" hidden></div>
<button class="orb" type="button" aria-label="Nila assistant" aria-haspopup="dialog" data-state="idle"><canvas aria-hidden="true"></canvas><span class="badge" hidden>0</span></button>
<section class="panel" role="dialog" aria-label="Nila assistant" hidden>
  <header><div><strong>Nila</strong></div><button class="x" type="button" aria-label="Close chat">×</button></header>
  <div class="tabs" role="tablist"><button class="tab on" type="button" role="tab" aria-selected="true" data-tab="chat">Chat</button><button class="tab" type="button" role="tab" aria-selected="false" data-tab="finds">Findings <span class="n" hidden>0</span></button></div>
  <div class="finds" role="tabpanel" aria-live="polite" hidden></div>
  <div class="msgs" aria-live="polite"></div>
  <div class="chips"></div>
  <form>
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
		}

		connectedCallback() {
			this.loadPos();
			this.place();
			this.initOrb();
			this.tabBtns.forEach((b) =>
				b.addEventListener("click", () => this.setTab(b.dataset.tab))
			);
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

		/* ---------- position ---------- */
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

		/* ---------- pointer / keyboard ---------- */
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

		/* ---------- amoeba orb (canvas) ---------- */
		initOrb() {
			this.cv = this.orb.querySelector("canvas");
			this.g = this.cv.getContext("2d");
			const dpr = Math.min(2, devicePixelRatio || 1);
			this.cv.width = CV * dpr;
			this.cv.height = CV * dpr;
			this.g.setTransform(dpr, 0, 0, dpr, 0, 0);
			this.t = Math.random() * 100;
			this.last = performance.now();
			this.lv = 0;
			this.pulse = 0;
			this.vel = { x: 0, y: 0 };
			this.hover = { a: 0, w: 0, tw: 0 };
			this.cur = { amp: 1, spd: 1, swirl: 0.25 };
			this.phase = Math.random() * 8;
			this.warm = 0;
			this.reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
			this.orb.addEventListener("pointermove", (e) => {
				if (this.drag) return;
				const r = this.orb.getBoundingClientRect();
				this.hover.a = Math.atan2(
					e.clientY - (r.top + r.height / 2),
					e.clientX - (r.left + r.width / 2)
				);
				this.hover.tw = 1;
			});
			this.orb.addEventListener("pointerleave", () => {
				this.hover.tw = 0;
			});
			this.raf = requestAnimationFrame((n) => this.frame(n));
		}
		disconnectedCallback() {
			cancelAnimationFrame(this.raf);
		}
		frame(now) {
			this.raf = requestAnimationFrame((n) => this.frame(n));
			const dt = Math.min(0.05, (now - this.last) / 1000 || 0.016);
			this.last = now;
			if (this.orb.hidden) return;
			const P = STATE_P[this.state] || STATE_P.idle,
				cur = this.cur;
			const k = Math.min(1, dt * 4);
			cur.amp += (P.amp - cur.amp) * k;
			cur.spd += (P.spd - cur.spd) * k;
			cur.swirl += (P.swirl - cur.swirl) * k;
			if (!this.reduce) {
				this.t += dt;
				this.phase += dt * (0.28 + 0.12 * cur.spd);
			}
			this.warm += ((this.state === "alert" ? 1 : 0) - this.warm) * Math.min(1, dt * 3);
			const ph = this.phase,
				tint = (q) => {
					const a = ringAt(RING, q);
					return this.warm > 0.01 ? lerpC(a, ringAt(WARM, q * 0.75), this.warm) : a;
				};
			this.orb.style.setProperty("--g", css(tint(ph + 4), 0.5));
			const t = this.t,
				st = this.state,
				spd = cur.spd;
			const want =
				st === "listening"
					? 0.45 + 0.45 * Math.abs(Math.sin(t * 5.3) * Math.sin(t * 2.1 + 1))
					: st === "speaking"
					? 0.4 + 0.4 * Math.abs(Math.sin(t * 6.5))
					: st === "thinking"
					? 0.12
					: 0;
			this.lv += (want - this.lv) * Math.min(1, dt * 8);
			this.pulse = Math.max(0, this.pulse - dt * 2.5);
			const dec = Math.pow(0.002, dt);
			this.vel.x *= dec;
			this.vel.y *= dec;
			const sp = Math.hypot(this.vel.x, this.vel.y),
				stretch = Math.min(5, sp * 0.006),
				va = Math.atan2(this.vel.y, this.vel.x);
			this.hover.w += (this.hover.tw - this.hover.w) * Math.min(1, dt * 6);

			const R = 24,
				N = 72,
				A = cur.amp * (this.reduce ? 0.25 : 1) + this.pulse * 0.8,
				rot = t * cur.swirl,
				c0 = CV / 2,
				pts = [];
			for (let i = 0; i < N; i++) {
				const th = (i / N) * Math.PI * 2,
					u = th + rot;
				let f =
					0.045 * Math.sin(2 * u + t * 0.7 * spd + 0.9) +
					0.06 * Math.sin(3 * u + t * 1.1 * spd - 1.2) +
					0.035 * Math.sin(4 * u + t * 1.7 * spd + 0.4) +
					0.025 * Math.sin(5 * u - t * 1.3 * spd + 2);
				f =
					f * A +
					this.lv *
						(0.03 * Math.sin(7 * th + t * 9) + 0.022 * Math.sin(11 * th - t * 12));
				let r = R * (1 + f);
				r += stretch * (0.7 * Math.cos(2 * (th - va)) - 0.5 * Math.cos(th - va));
				r += this.hover.w * 3.5 * Math.pow(Math.max(0, Math.cos(th - this.hover.a)), 3);
				pts.push([c0 + Math.cos(th) * r, c0 + Math.sin(th) * r]);
			}
			const g = this.g,
				mid = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
			g.clearRect(0, 0, CV, CV);
			g.beginPath();
			const m0 = mid(pts[N - 1], pts[0]);
			g.moveTo(m0[0], m0[1]);
			for (let i = 0; i < N; i++) {
				const p = pts[i],
					m = mid(p, pts[(i + 1) % N]);
				g.quadraticCurveTo(p[0], p[1], m[0], m[1]);
			}
			g.closePath();
			g.save();
			g.clip();
			g.fillStyle = css(lerpC(tint(ph + 1), [255, 255, 255], 0.86));
			g.fillRect(0, 0, CV, CV);
			if (g.createConicGradient) {
				/* slowly turning colour wheel built from Frappe's own tones */
				const cg = g.createConicGradient(t * 0.35, c0, c0);
				for (let j = 0; j <= 8; j++) cg.addColorStop(j / 8, css(tint(ph + j), 0.6));
				g.fillStyle = cg;
				g.fillRect(0, 0, CV, CV);
			}
			[
				[0, 0.9, 1.3, 0],
				[2.7, 1.1, 0.8, 2.1],
				[5.3, 0.7, 1.6, 4.2],
			].forEach(([off, sx, sy, seed]) => {
				const bx = c0 + Math.cos(t * 0.3 * sx * spd + seed) * 12,
					by = c0 + Math.sin(t * 0.25 * sy * spd + seed * 1.3) * 12;
				const col = tint(ph + off),
					rg = g.createRadialGradient(bx, by, 0, bx, by, 21);
				rg.addColorStop(0, css(col, 0.8));
				rg.addColorStop(1, css(col, 0));
				g.fillStyle = rg;
				g.fillRect(0, 0, CV, CV);
			});
			const hx = c0 - 8 + Math.sin(t * 0.6) * 2,
				hy = c0 - 9 + Math.cos(t * 0.5) * 2;
			const hg = g.createRadialGradient(hx, hy, 0, hx, hy, 15);
			hg.addColorStop(0, "rgba(255,255,255,.95)");
			hg.addColorStop(1, "rgba(255,255,255,0)");
			g.fillStyle = hg;
			g.fillRect(0, 0, CV, CV);
			g.restore();
			g.lineWidth = 1.6;
			if (g.createConicGradient) {
				/* iridescent rim */
				const rm = g.createConicGradient(-t * 0.5, c0, c0);
				for (let j = 0; j <= 8; j++)
					rm.addColorStop(
						j / 8,
						css(lerpC(tint(ph + j + 3), [255, 255, 255], 0.25), 0.95)
					);
				g.strokeStyle = rm;
			} else g.strokeStyle = "rgba(255,255,255,.75)";
			g.stroke();
		}

		/* ---------- state ---------- */
		setState(s) {
			this.state = s;
			this.orb.dataset.state = s;
		}
		updateBadge() {
			const n = this.findings.filter((f) => f.status === "Open").length;
			this.badge.hidden = !n;
			this.badge.textContent = n;
			this.tabN.hidden = !n;
			this.tabN.textContent = n;
		}
		idleState() {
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

		/* ---------- setup ---------- */
		setup(config) {
			this.enabled = !!(config && config.enabled);
			this.chipTexts = (config && config.chips) || [];
			this.orb.hidden = !this.enabled;
			this.chips.textContent = "";
			this.chipTexts.forEach((t) => {
				const b = document.createElement("button");
				b.type = "button";
				b.textContent = t;
				b.addEventListener("click", () => this.ask(t));
				this.chips.appendChild(b);
			});
		}

		/* ---------- findings ---------- */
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

		/* ---------- chat ---------- */
		toggle() {
			this.panel.hidden ? this.open() : this.close();
		}
		open() {
			this.hideCaption();
			this.panel.hidden = false;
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

		async ask(text) {
			if (this.busy) return;
			this.busy = true;
			this.addMsg("me", text);
			this.input.value = "";
			this.setState("thinking");
			try {
				const r = (await this.call("ask", { text })).message || {};
				const nodes = this.rowCards(r.rows || [], r.receipt && r.receipt.source);
				if (r.proposal_card) nodes.push(this.proposalCard(r.proposal_card));
				const ev = this.evidence(r);
				if (ev) nodes.push(ev);
				this.addMsg("nila", r.text || "I have nothing to add.", nodes);
			} catch (e) {
				this.addMsg("nila", this.errText(e));
			} finally {
				this.busy = false;
				this.idleState();
				this.input.focus();
			}
		}
	}
	customElements.define("nila-assistant", NilaAssistant);

	/* ---------- mount: only when the server says this user may use Nila ---------- */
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
