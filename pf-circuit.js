/* PORTFOLIO - circuit board background.
   Six scenes that morph as you scroll: BOOT > CPU > BUS > I/O > MEM > TX.
   Visual only: does not touch your chatbot, search, lightbox or resume code. */
(() => {
    "use strict";

    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const ids = ["home", "about", "experience", "skills", "hobbies", "contact"];
    const names = ["BOOT", "CPU", "BUS", "I/O", "MEM", "TX"];
    const secs = ids.map((id) => document.getElementById(id)).filter(Boolean);
    if (!secs.length) return;

    const COPPER = "184,115,51", CYAN = "34,211,238", RED = "255,57,69";
    const HEX = "0123456789ABCDEF";
    const rnd = (a, b) => a + Math.random() * (b - a);
    const pick = (arr) => arr[(Math.random() * arr.length) | 0];
    const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
    const smooth = (t) => t * t * (3 - 2 * t);
    const label = () => Math.random() < 0.5
        ? "0x" + HEX[(Math.random() * 16) | 0] + HEX[(Math.random() * 16) | 0]
        : Array.from({ length: 6 }, () => (Math.random() < 0.5 ? "0" : "1")).join("");

    const cv = document.createElement("canvas");
    cv.id = "pcbCanvas";
    cv.setAttribute("aria-hidden", "true");
    document.body.prepend(cv);
    const ctx = cv.getContext("2d");

    let W = 0, H = 0, dpr = 1, small = false;
    let scenes = [], cur = 0, tg = 0, t = 0, last = 0, running = false;

    /* ---------- path helpers ---------- */

    function mkRoute(pts) {
        const cum = [0];
        for (let i = 1; i < pts.length; i++) {
            cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
        }
        return { pts, cum, len: cum[cum.length - 1] };
    }

    function at(r, d) {
        d = clamp(d, 0, r.len);
        let i = 1;
        while (i < r.cum.length - 1 && r.cum[i] < d) i++;
        const seg = r.cum[i] - r.cum[i - 1] || 1;
        const f = (d - r.cum[i - 1]) / seg;
        const a = r.pts[i - 1], b = r.pts[i];
        return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
    }

    const DIRS = [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]];

    function walk(x, y, d, steps, g) {
        const pts = [[x, y]];
        for (let s = 0; s < steps; s++) {
            if (Math.random() < 0.45) d = (d + pick([-1, 1]) + 8) % 8;
            const L = g * (1 + ((Math.random() * 3) | 0));
            x += DIRS[d][0] * L;
            y += DIRS[d][1] * L;
            pts.push([x, y]);
            if (x < -40 || x > W + 40 || y < -40 || y > H + 40) break;
        }
        return mkRoute(pts);
    }

    function addPulses(sc, per) {
        sc.pulses = [];
        sc.routes = sc.routes.filter((r) => r.len >= 1);
        sc.routes.forEach((r) => {
            for (let k = 0; k < per; k++) {
                sc.pulses.push({
                    r, d: rnd(0, r.len), v: rnd(60, 140) * (small ? 0.8 : 1),
                    c: Math.random() < 0.65 ? CYAN : RED,
                    lab: Math.random() < 0.18 ? label() : ""
                });
            }
        });
    }

    /* ---------- scenes ---------- */

    function sceneBoot() {
        const sc = { routes: [], pads: [] };
        const n = small ? 9 : 18, g = small ? 30 : 40;
        for (let i = 0; i < n; i++) {
            const side = i % 4;
            let x, y, d;
            if (side === 0) { x = -10; y = rnd(0, H); d = pick([0, 1, 7]); }
            else if (side === 1) { x = W + 10; y = rnd(0, H); d = pick([4, 3, 5]); }
            else if (side === 2) { x = rnd(0, W); y = -10; d = pick([2, 1, 3]); }
            else { x = rnd(0, W); y = H + 10; d = pick([6, 5, 7]); }
            const r = walk(x, y, d, (rnd(7, 12)) | 0, g);
            sc.routes.push(r);
            sc.pads.push(r.pts[r.pts.length - 1]);
        }
        addPulses(sc, 1);
        return sc;
    }

    function sceneChip() {
        const sc = { routes: [], pads: [], square: true, glow: 0 };
        const cw = small ? 120 : 220, ch = small ? 90 : 160;
        const cx = small ? W * 0.5 : W * 0.74, cy = H * 0.5;
        const pins = small ? 4 : 7;
        sc.chip = { x: cx - cw / 2, y: cy - ch / 2, w: cw, h: ch };
        [[0, -1], [0, 1], [-1, 0], [1, 0]].forEach((s) => {
            for (let i = 0; i < pins; i++) {
                const f = (i + 1) / (pins + 1);
                const px = s[0] === 0 ? cx - cw / 2 + cw * f : cx + s[0] * cw / 2;
                const py = s[1] === 0 ? cy - ch / 2 + ch * f : cy + s[1] * ch / 2;
                const o = (small ? 40 : 60) + i * 8, q = i % 2 ? 1 : -1, L = rnd(40, 110);
                const p1 = [px + s[0] * o, py + s[1] * o];
                const p2 = s[0] ? [p1[0] + s[0] * L, p1[1] + q * L] : [p1[0] + q * L, p1[1] + s[1] * L];
                const p3 = [p2[0] + s[0] * W, p2[1] + s[1] * H];
                sc.routes.push(mkRoute([p3, p2, p1, [px, py]]));
                sc.pads.push([px, py]);
            }
        });
        addPulses(sc, 1);
        sc.hit = () => { sc.glow = 1; };
        return sc;
    }

    function sceneBus() {
        const sc = { routes: [], pulses: [] };
        const n = small ? 8 : 14, sp = small ? 11 : 13;
        const y0 = H * 0.22, xa = W * 0.18, dy = H * 0.34;
        for (let i = 0; i < n; i++) {
            const y = y0 + i * sp;
            sc.routes.push(mkRoute([[-20, y], [xa + i * sp, y], [xa + i * sp + dy, y + dy], [W + 20, y + dy]]));
        }
        for (let w = 0; w < 3; w++) {
            sc.routes.forEach((r, i) => {
                sc.pulses.push({ r, d: -w * r.len / 3 - i * 6, v: 110, c: w === 1 ? RED : CYAN, lab: "" });
            });
        }
        return sc;
    }

    function sceneGrid() {
        const sc = { routes: [], nodes: [], edges: [] };
        const g = small ? 90 : 120;
        const cols = Math.ceil(W / g) + 1, rows = Math.ceil(H / g) + 1;
        const ox = (W % g) / 2, oy = (H % g) / 2;
        for (let c = 0; c < cols; c++) {
            for (let r = 0; r < rows; r++) {
                const x = ox + c * g, y = oy + r * g;
                if (c < cols - 1 && Math.random() < 0.55) sc.edges.push([x, y, x + g, y]);
                if (r < rows - 1 && Math.random() < 0.55) sc.edges.push([x, y, x, y + g]);
                sc.nodes.push([x, y, Math.random() < 0.18]);
            }
        }
        const n = small ? 8 : 16;
        for (let i = 0; i < n; i++) {
            let c = (Math.random() * cols) | 0, r = (Math.random() * rows) | 0;
            const pts = [[ox + c * g, oy + r * g]];
            for (let s = 0; s < 9; s++) {
                const dir = pick([[1, 0], [-1, 0], [0, 1], [0, -1]]);
                c = clamp(c + dir[0], 0, cols - 1);
                r = clamp(r + dir[1], 0, rows - 1);
                pts.push([ox + c * g, oy + r * g]);
            }
            sc.routes.push(mkRoute(pts));
        }
        addPulses(sc, 1);
        return sc;
    }

    function sceneHex() {
        const sc = { cols: [], routes: [], pulses: [] };
        const gap = small ? 30 : 24, n = Math.ceil(W / gap);
        for (let i = 0; i < n; i++) {
            sc.cols.push({
                x: i * gap + 8, y: rnd(-H, H), v: rnd(30, 90),
                len: (small ? 8 : 12) + ((Math.random() * 6) | 0),
                red: i % 3 === 0,
                chars: Array.from({ length: 20 }, () => HEX[(Math.random() * 16) | 0])
            });
        }
        return sc;
    }

    function sceneTx() {
        const sc = { routes: [], ping: 0 };
        const bx = W / 2, by = H * 0.9;
        sc.b = [bx, by];
        const n = small ? 6 : 10;
        for (let i = 0; i < n; i++) {
            const left = i % 2 === 0, y = rnd(H * 0.1, H * 0.75);
            const x0 = left ? -20 : W + 20;
            const xm = left ? W * rnd(0.1, 0.3) : W * rnd(0.7, 0.9);
            const dx = bx - xm, dy = by - y;
            const diag = Math.min(Math.abs(dx), dy);
            sc.routes.push(mkRoute([[x0, y], [xm, y], [xm + Math.sign(dx) * diag, y + diag], [bx, by]]));
        }
        addPulses(sc, 1);
        sc.hit = () => { sc.ping = 1; };
        return sc;
    }

    function build() {
        W = innerWidth; H = innerHeight; small = W < 700;
        dpr = Math.min(devicePixelRatio || 1, small ? 1.25 : 1.5);
        cv.width = W * dpr; cv.height = H * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        scenes = [sceneBoot(), sceneChip(), sceneBus(), sceneGrid(), sceneHex(), sceneTx()];
    }

    /* ---------- drawing ---------- */

    function traces(sc) {
        ctx.lineCap = "round"; ctx.lineJoin = "round";
        if (sc.edges) {
            ctx.strokeStyle = `rgba(${COPPER},.12)`; ctx.lineWidth = 1.5;
            ctx.beginPath();
            sc.edges.forEach((e) => { ctx.moveTo(e[0], e[1]); ctx.lineTo(e[2], e[3]); });
            ctx.stroke();
        }
        ctx.strokeStyle = `rgba(${COPPER},.3)`; ctx.lineWidth = 2;
        sc.routes.forEach((r) => {
            ctx.beginPath();
            r.pts.forEach((p, i) => (i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])));
            ctx.stroke();
        });
        if (sc.pads) {
            ctx.strokeStyle = `rgba(${COPPER},.55)`; ctx.fillStyle = "rgba(8,5,6,.9)";
            sc.pads.forEach((p) => {
                ctx.beginPath();
                if (sc.square) ctx.rect(p[0] - 3, p[1] - 3, 6, 6); else ctx.arc(p[0], p[1], 4, 0, 6.283);
                ctx.fill(); ctx.stroke();
            });
        }
        if (sc.nodes) {
            ctx.strokeStyle = `rgba(${COPPER},.5)`; ctx.fillStyle = "rgba(8,5,6,.9)";
            sc.nodes.forEach((n) => {
                ctx.beginPath();
                if (n[2]) { ctx.rect(n[0] - 8, n[1] - 8, 16, 16); } else { ctx.arc(n[0], n[1], 3.5, 0, 6.283); }
                ctx.fill(); ctx.stroke();
            });
        }
    }

    function chip(sc, dt) {
        const c = sc.chip, g = sc.glow;
        ctx.fillStyle = "rgba(12,8,10,.88)"; ctx.strokeStyle = `rgba(${COPPER},.6)`; ctx.lineWidth = 2;
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(c.x, c.y, c.w, c.h, 10); else ctx.rect(c.x, c.y, c.w, c.h);
        ctx.fill(); ctx.stroke();
        ctx.strokeStyle = `rgba(${CYAN},${0.25 + 0.55 * g})`;
        ctx.fillStyle = `rgba(${CYAN},${0.04 + 0.2 * g})`;
        ctx.fillRect(c.x + c.w * 0.2, c.y + c.h * 0.2, c.w * 0.6, c.h * 0.6);
        ctx.strokeRect(c.x + c.w * 0.2, c.y + c.h * 0.2, c.w * 0.6, c.h * 0.6);
        ctx.fillStyle = `rgba(${CYAN},.75)`; ctx.font = "11px monospace"; ctx.textAlign = "center";
        ctx.fillText("JUNDY-CPU", c.x + c.w / 2, c.y + c.h / 2 + 4);
        ctx.beginPath(); ctx.arc(c.x + 10, c.y + 10, 3, 0, 6.283); ctx.stroke();
        sc.glow = Math.max(0, g - dt * 1.5);
    }

    function pulses(sc, dt) {
        if (!sc.pulses) return;
        sc.pulses.forEach((p) => {
            p.d += p.v * dt;
            if (p.d > p.r.len + 20) {
                p.d = -rnd(0, 60);
                p.lab = Math.random() < 0.18 ? label() : "";
                if (sc.hit) sc.hit(p);
            }
            if (p.d < 0) return;
            const L = Math.min(80, p.r.len), n = 7;
            ctx.lineWidth = 2.2;
            for (let k = n; k >= 1; k--) {
                const a = p.d - (k / n) * L, b = p.d - ((k - 1) / n) * L;
                if (b < 0) continue;
                const pa = at(p.r, a), pb = at(p.r, b);
                ctx.strokeStyle = `rgba(${p.c},${(1 - k / n) * 0.9})`;
                ctx.beginPath(); ctx.moveTo(pa[0], pa[1]); ctx.lineTo(pb[0], pb[1]); ctx.stroke();
            }
            const h = at(p.r, p.d);
            ctx.shadowBlur = 12; ctx.shadowColor = `rgb(${p.c})`; ctx.fillStyle = `rgb(${p.c})`;
            ctx.beginPath(); ctx.arc(h[0], h[1], 2.6, 0, 6.283); ctx.fill();
            ctx.shadowBlur = 0;
            if (p.lab) {
                ctx.font = "10px monospace"; ctx.textAlign = "left";
                ctx.fillStyle = `rgba(${p.c},.75)`; ctx.fillText(p.lab, h[0] + 8, h[1] - 8);
            }
        });
    }

    function hexRain(sc, dt) {
        ctx.font = "13px monospace"; ctx.textAlign = "center";
        sc.cols.forEach((col) => {
            col.y += col.v * dt;
            if (col.y - col.len * 16 > H) col.y = rnd(-200, 0);
            for (let k = 0; k < col.len; k++) {
                if (Math.random() < 0.02) col.chars[k] = HEX[(Math.random() * 16) | 0];
                const a = 1 - k / col.len;
                ctx.fillStyle = k === 0 ? `rgba(${CYAN},.95)` : `rgba(${col.red ? RED : CYAN},${a * 0.5})`;
                ctx.fillText(col.chars[k], col.x, col.y - k * 16);
            }
        });
    }

    function waves(sc, dt) {
        const [bx, by] = sc.b;
        ctx.lineWidth = 2; ctx.lineCap = "round";
        ctx.strokeStyle = `rgba(${COPPER},.7)`;
        ctx.beginPath(); ctx.moveTo(bx, by); ctx.lineTo(bx, by - 34); ctx.stroke();
        ctx.fillStyle = `rgb(${CYAN})`; ctx.shadowBlur = 14; ctx.shadowColor = `rgb(${CYAN})`;
        ctx.beginPath(); ctx.arc(bx, by - 36, 4, 0, 6.283); ctx.fill(); ctx.shadowBlur = 0;
        const max = Math.min(H * 0.7, 460);
        for (let k = 0; k < 4; k++) {
            const r = (t * 70 + k * (max / 4)) % max;
            ctx.strokeStyle = `rgba(${CYAN},${(1 - r / max) * 0.6})`;
            ctx.beginPath(); ctx.arc(bx, by - 36, r, Math.PI * 1.15, Math.PI * 1.85); ctx.stroke();
        }
        if (sc.ping > 0) {
            const r = (1 - sc.ping) * max * 0.9;
            ctx.strokeStyle = `rgba(${RED},${sc.ping * 0.7})`;
            ctx.beginPath(); ctx.arc(bx, by - 36, r, Math.PI * 1.1, Math.PI * 1.9); ctx.stroke();
            sc.ping = Math.max(0, sc.ping - dt * 0.8);
        }
    }

    function drawScene(sc, i, a, dt) {
        ctx.globalAlpha = a * 0.85;
        if (i === 4) { hexRain(sc, dt); ctx.globalAlpha = 1; return; }
        traces(sc);
        if (i === 1) chip(sc, dt);
        pulses(sc, dt);
        if (i === 5) waves(sc, dt);
        ctx.globalAlpha = 1;
    }

    /* ---------- scroll target + HUD rail ---------- */

    function target() {
        const probe = innerHeight * 0.45;
        const tops = secs.map((s) => s.getBoundingClientRect().top);
        let i = 0;
        for (let k = 0; k < secs.length; k++) if (tops[k] <= probe) i = k;
        if (i >= secs.length - 1) return secs.length - 1;
        const frac = (probe - tops[i]) / (tops[i + 1] - tops[i] || 1);
        return i + smooth(clamp((frac - 0.55) / 0.45, 0, 1));
    }

    const rail = document.createElement("div");
    rail.className = "pf-rail";
    rail.setAttribute("aria-hidden", "true");
    rail.innerHTML = secs.map((_, i) =>
        `<span class="pf-node"><i></i><b>0x0${i} ${names[i]}</b></span>`).join("") +
        '<span class="pf-rail-pulse"></span>';
    document.body.appendChild(rail);
    const nodes = rail.querySelectorAll(".pf-node");
    let activeNode = -1;

    function updateRail() {
        const idx = clamp(Math.round(cur), 0, secs.length - 1);
        if (idx !== activeNode) {
            nodes.forEach((n, i) => n.classList.toggle("on", i === idx));
            activeNode = idx;
        }
        const max = document.documentElement.scrollHeight - innerHeight;
        rail.style.setProperty("--p", max > 0 ? clamp(scrollY / max, 0, 1).toFixed(4) : 0);
    }

    /* ---------- loop ---------- */

    function frame(ts) {
        const dt = Math.min(0.05, (ts - last) / 1000 || 0.016);
        last = ts;
        tg = target();
        cur += (tg - cur) * Math.min(1, dt * 5);
        t += dt;
        ctx.clearRect(0, 0, W, H);
        scenes.forEach((sc, i) => {
            const a = 1 - Math.abs(cur - i);
            if (a > 0.02) drawScene(sc, i, a, dt);
        });
        updateRail();
        if (!document.hidden && !reduce) requestAnimationFrame(frame); else running = false;
    }

    function start() {
        if (running) return;
        running = true;
        last = performance.now();
        requestAnimationFrame(frame);
    }

    build();
    cur = tg = target();
    start();

    let rt;
    let lastW = innerWidth, lastH = innerHeight;
    addEventListener("resize", () => {
        clearTimeout(rt);
        rt = setTimeout(() => {
            // ignore small height changes (mobile address bar) to avoid rebuild flicker
            if (innerWidth === lastW && Math.abs(innerHeight - lastH) < 120) return;
            lastW = innerWidth; lastH = innerHeight;
            build(); cur = tg = target(); start();
        }, 200);
    });

    document.addEventListener("visibilitychange", () => { if (!document.hidden) start(); });
    if (reduce) addEventListener("scroll", () => { running = false; start(); }, { passive: true });

    /* ---------- section transitions: direction changes per section ---------- */

    const fx = {
        about: ["-70px", "0px"], experience: ["70px", "0px"], skills: ["0px", "70px"],
        hobbies: ["-70px", "0px"], contact: ["0px", "70px"]
    };
    Object.keys(fx).forEach((id) => {
        const el = document.getElementById(id);
        if (!el) return;
        el.style.setProperty("--tx", fx[id][0]);
        el.style.setProperty("--ty", fx[id][1]);
    });

    /* ---------- titles decode from machine code ---------- */

    if (!reduce && "IntersectionObserver" in window) {
        const glyphs = "01ABCDEF#<>/_";
        const decode = (el) => {
            const final = el.textContent;
            el.setAttribute("aria-label", final);
            const start = performance.now(), dur = 800;
            (function step(now) {
                const p = clamp((now - start) / dur, 0, 1);
                let out = "";
                for (let i = 0; i < final.length; i++) {
                    out += final[i] === " " || i < final.length * p
                        ? final[i] : glyphs[(Math.random() * glyphs.length) | 0];
                }
                el.textContent = out;
                if (p < 1) requestAnimationFrame(step); else el.textContent = final;
            })(start);
        };
        const io = new IntersectionObserver((entries) => {
            entries.forEach((e) => {
                if (!e.isIntersecting) return;
                io.unobserve(e.target);
                decode(e.target);
            });
        }, { threshold: 0.9 });
        document.querySelectorAll(".content-section h2, .section-title").forEach((el) => {
            if (!el.children.length) io.observe(el);
        });
    }
})();
