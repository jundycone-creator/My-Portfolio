/* JUNDY AI ADMIN - visual motion only.
   Does not touch login, data loading, tables or buttons. */
(() => {
    "use strict";

    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const canHover = matchMedia("(hover: hover) and (pointer: fine)").matches;
    const COPPER = "184,115,51", CYAN = "34,211,238", RED = "255,57,69";
    const HEX = "0123456789ABCDEF";
    const rnd = (a, b) => a + Math.random() * (b - a);
    const pick = (a) => a[(Math.random() * a.length) | 0];
    const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

    /* ---------- ambient circuit traces (calm: it sits behind data tables) ---------- */

    const cv = document.createElement("canvas");
    cv.id = "agCanvas";
    cv.setAttribute("aria-hidden", "true");
    document.body.prepend(cv);
    const ctx = cv.getContext("2d");

    let W = 0, H = 0, routes = [], pulses = [], last = 0, running = false;
    const DIRS = [[1, 0], [1, 1], [0, 1], [-1, 1], [-1, 0], [-1, -1], [0, -1], [1, -1]];

    const mkRoute = (pts) => {
        const cum = [0];
        for (let i = 1; i < pts.length; i++) {
            cum.push(cum[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
        }
        return { pts, cum, len: cum[cum.length - 1] };
    };

    const at = (r, d) => {
        d = clamp(d, 0, r.len);
        let i = 1;
        while (i < r.cum.length - 1 && r.cum[i] < d) i++;
        const f = (d - r.cum[i - 1]) / (r.cum[i] - r.cum[i - 1] || 1);
        const a = r.pts[i - 1], b = r.pts[i];
        return [a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f];
    };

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

    function build() {
        W = innerWidth; H = innerHeight;
        const small = W < 700, dpr = Math.min(devicePixelRatio || 1, 1.5);
        cv.width = W * dpr; cv.height = H * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        routes = []; pulses = [];
        const n = small ? 7 : 14;
        for (let i = 0; i < n; i++) {
            const side = i % 4;
            let x, y, d;
            if (side === 0) { x = -10; y = rnd(0, H); d = pick([0, 1, 7]); }
            else if (side === 1) { x = W + 10; y = rnd(0, H); d = pick([4, 3, 5]); }
            else if (side === 2) { x = rnd(0, W); y = -10; d = pick([2, 1, 3]); }
            else { x = rnd(0, W); y = H + 10; d = pick([6, 5, 7]); }
            const r = walk(x, y, d, (rnd(7, 12)) | 0, small ? 30 : 42);
            if (r.len < 1) continue;
            routes.push(r);
            pulses.push({ r, d: rnd(0, r.len), v: rnd(50, 110), c: Math.random() < 0.7 ? CYAN : RED });
        }
    }

    function frame(ts) {
        const dt = Math.min(0.05, (ts - last) / 1000 || 0.016);
        last = ts;
        ctx.clearRect(0, 0, W, H);
        ctx.lineCap = "round"; ctx.lineJoin = "round";

        ctx.globalAlpha = 0.7;
        ctx.strokeStyle = `rgba(${COPPER},.22)`; ctx.lineWidth = 2;
        routes.forEach((r) => {
            ctx.beginPath();
            r.pts.forEach((p, i) => (i ? ctx.lineTo(p[0], p[1]) : ctx.moveTo(p[0], p[1])));
            ctx.stroke();
        });

        pulses.forEach((p) => {
            p.d += p.v * dt;
            if (p.d > p.r.len + 20) p.d = -rnd(0, 80);
            if (p.d < 0) return;
            const L = Math.min(70, p.r.len), n = 6;
            ctx.lineWidth = 2;
            for (let k = n; k >= 1; k--) {
                const a = p.d - (k / n) * L, b = p.d - ((k - 1) / n) * L;
                if (b < 0) continue;
                const pa = at(p.r, a), pb = at(p.r, b);
                ctx.strokeStyle = `rgba(${p.c},${(1 - k / n) * 0.85})`;
                ctx.beginPath(); ctx.moveTo(pa[0], pa[1]); ctx.lineTo(pb[0], pb[1]); ctx.stroke();
            }
            const h = at(p.r, p.d);
            ctx.shadowBlur = 10; ctx.shadowColor = `rgb(${p.c})`; ctx.fillStyle = `rgb(${p.c})`;
            ctx.beginPath(); ctx.arc(h[0], h[1], 2.4, 0, 6.283); ctx.fill();
            ctx.shadowBlur = 0;
        });
        ctx.globalAlpha = 1;

        if (!document.hidden && !reduce) requestAnimationFrame(frame); else running = false;
    }

    function start() {
        if (running) return;
        running = true;
        last = performance.now();
        requestAnimationFrame(frame);
    }

    build();
    start();

    let rt, lastW = innerWidth, lastH = innerHeight;
    addEventListener("resize", () => {
        clearTimeout(rt);
        rt = setTimeout(() => {
            if (innerWidth === lastW && Math.abs(innerHeight - lastH) < 120) return;
            lastW = innerWidth; lastH = innerHeight;
            build(); start();
        }, 200);
    });
    document.addEventListener("visibilitychange", () => { if (!document.hidden) start(); });

    /* ---------- stat cards + login card tilt in 3D ---------- */

    document.querySelectorAll(".stat").forEach((el, i) => el.style.setProperty("--i", i));

    if (!reduce && canHover) {
        document.querySelectorAll(".stat, #loginPanel").forEach((el) => {
            const strength = el.id === "loginPanel" ? 6 : 10;

            el.addEventListener("pointermove", (event) => {
                const rect = el.getBoundingClientRect();
                const x = (event.clientX - rect.left) / rect.width;
                const y = (event.clientY - rect.top) / rect.height;
                el.style.setProperty("--ry", ((x - 0.5) * strength).toFixed(2) + "deg");
                el.style.setProperty("--rx", ((0.5 - y) * strength).toFixed(2) + "deg");
                el.style.setProperty("--mx", (x * 100).toFixed(1) + "%");
                el.style.setProperty("--my", (y * 100).toFixed(1) + "%");
            });

            el.addEventListener("pointerleave", () => {
                el.style.setProperty("--rx", "0deg");
                el.style.setProperty("--ry", "0deg");
            });
        });
    }

    /* ---------- caption decodes from machine code on load ---------- */

    const caption = document.querySelector(".brand-caption");

    if (caption && !reduce && !caption.children.length) {
        const final = caption.textContent.trim();
        const glyphs = "01ABCDEF#<>/_";
        const begin = performance.now(), dur = 1000;
        caption.setAttribute("aria-label", final);
        (function step(now) {
            const p = clamp((now - begin) / dur, 0, 1);
            let out = "";
            for (let i = 0; i < final.length; i++) {
                out += final[i] === " " || i < final.length * p
                    ? final[i] : glyphs[(Math.random() * glyphs.length) | 0];
            }
            caption.textContent = out;
            if (p < 1) requestAnimationFrame(step); else caption.textContent = final;
        })(begin);
    }
})();
