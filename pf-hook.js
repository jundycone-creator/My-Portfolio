/* PORTFOLIO - chatbot robot throws a grappling hook at your cursor.
   Replaces the old arm visually. Your original script still handles the
   sad face, the popup messages and the chat itself. */
(() => {
    "use strict";

    const fine = matchMedia("(hover: hover) and (pointer: fine)").matches;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const toggle = document.getElementById("chatbotToggle");
    const face = toggle && toggle.querySelector(".ai-robot-face");
    const chatWindow = document.getElementById("chatbotWindow");

    // Touch screens and reduced-motion users keep the original behaviour
    if (!fine || reduce || !toggle || !face) return;

    document.body.classList.add("pf-hook");

    const CYAN = "34,211,238", RED = "255,57,69";
    const N = 20;                 // rope points
    const IDLE_MS = 1500;         // same pause your old arm waited for
    const HOLD_MS = 1500;         // how long the hook stays caught
    const clamp = (v, a, b) => Math.min(b, Math.max(a, v));

    const cv = document.createElement("canvas");
    cv.id = "pfHookCanvas";
    cv.setAttribute("aria-hidden", "true");
    document.body.appendChild(cv);
    const ctx = cv.getContext("2d");

    let W = 0, H = 0;
    function resize() {
        W = innerWidth; H = innerHeight;
        const dpr = Math.min(devicePixelRatio || 1, 2);
        cv.width = W * dpr; cv.height = H * dpr;
        ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    resize();
    addEventListener("resize", resize);

    let state = "idle";           // idle > flying > attached > reeling > idle
    let t0 = 0, dur = 0.45, ang0 = 0, arc = 0, slack = 1.06;
    let cursor = { x: 0, y: 0 };
    let target = { x: 0, y: 0 };
    let hook = { x: 0, y: 0 };
    let from = { x: 0, y: 0 };
    let pts = [];
    let fx = [];
    let running = false, last = 0, idleTimer;

    /* ---------- geometry ---------- */

    function robotCenter() {
        const r = face.getBoundingClientRect();
        return { x: r.left + r.width / 2, y: r.top + r.height / 2, r: r.width / 2 + 2 };
    }

    function origin() {
        const c = robotCenter();
        return { x: c.x + Math.cos(ang0) * c.r, y: c.y + Math.sin(ang0) * c.r };
    }

    function resetRope(o) {
        pts = Array.from({ length: N }, () => ({ x: o.x, y: o.y, px: o.x, py: o.y }));
    }

    /* ---------- throwing ---------- */

    function throwHook() {
        if (state !== "idle") return;
        if (chatWindow && chatWindow.classList.contains("active")) return;

        const c = robotCenter();
        const dist = Math.hypot(cursor.x - c.x, cursor.y - c.y);
        if (dist < 90) return;                       // cursor is on the robot

        target = { x: cursor.x, y: cursor.y };
        ang0 = Math.atan2(target.y - c.y, target.x - c.x);
        const o = origin();
        resetRope(o);
        hook = { x: o.x, y: o.y };

        dur = clamp(0.28 + dist / 2600, 0.32, 0.62);
        arc = Math.min(70, dist * 0.14);
        slack = 1.05;
        t0 = performance.now() / 1000;
        state = "flying";

        // recoil: the robot leans back as it throws
        face.style.translate = `${(-Math.cos(ang0) * 5).toFixed(1)}px ${(-Math.sin(ang0) * 5).toFixed(1)}px`;
        setTimeout(() => { face.style.translate = "0px 0px"; }, 150);

        fx.push({ type: "ring", x: o.x, y: o.y, t: 0, max: 16, speed: 4 });
        start();
    }

    function reel(fast) {
        if (state === "idle" || state === "reeling") return;
        from = { x: hook.x, y: hook.y };
        dur = fast ? 0.28 : 0.5;
        slack = 1.04;
        t0 = performance.now() / 1000;
        state = "reeling";
    }

    /* ---------- per-frame update ---------- */

    function update(now, dt) {
        const o = origin();

        if (state === "flying") {
            const u = clamp((now - t0) / dur, 0, 1);
            const e = 1 - Math.pow(1 - u, 3);
            let px = -Math.sin(ang0), py = Math.cos(ang0);
            if (py > 0) { px = -px; py = -py; }       // arc bows upward
            const bow = Math.sin(Math.PI * u) * arc;
            hook.x = o.x + (target.x - o.x) * e + px * bow;
            hook.y = o.y + (target.y - o.y) * e + py * bow;
            if (u >= 1) {
                hook.x = target.x; hook.y = target.y;
                state = "attached"; t0 = now;
                fx.push({ type: "ring", x: target.x, y: target.y, t: 0, max: 30, speed: 2.4 });
                for (let i = 0; i < 9; i++) {
                    const a = Math.random() * 6.283, v = 70 + Math.random() * 110;
                    fx.push({ type: "spark", x: target.x, y: target.y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, life: 1, c: i % 3 ? CYAN : RED });
                }
                setTimeout(() => { if (state === "attached") reel(false); }, HOLD_MS);
            }
        } else if (state === "attached") {
            const s = now - t0;
            const wob = Math.exp(-s * 3) * Math.sin(s * 22) * 1.4;
            hook.x = target.x + wob; hook.y = target.y;
            // one firm tug on the rope
            const tug = s > 0.45 && s < 0.68 ? Math.sin(Math.PI * (s - 0.45) / 0.23) : 0;
            slack = 1.075 - 0.075 * tug;
        } else if (state === "reeling") {
            const u = clamp((now - t0) / dur, 0, 1);
            const e = u * u;
            hook.x = from.x + (o.x - from.x) * e;
            hook.y = from.y + (o.y - from.y) * e;
            if (u >= 1) { state = "idle"; pts = []; return; }
        }

        // rope: verlet points pinned to the robot and the hook
        const dist = Math.hypot(hook.x - o.x, hook.y - o.y);
        const rest = (dist / (N - 1)) * slack;
        const g = 0.5 * (dt * 60) * (dt * 60);

        for (let i = 1; i < N - 1; i++) {
            const p = pts[i];
            const vx = (p.x - p.px) * 0.985, vy = (p.y - p.py) * 0.985;
            p.px = p.x; p.py = p.y;
            p.x += vx; p.y += vy + g;
        }
        pts[0].x = o.x; pts[0].y = o.y;
        pts[N - 1].x = hook.x; pts[N - 1].y = hook.y;

        for (let k = 0; k < 10; k++) {
            for (let i = 0; i < N - 1; i++) {
                const a = pts[i], b = pts[i + 1];
                const dx = b.x - a.x, dy = b.y - a.y;
                const d = Math.hypot(dx, dy) || 0.0001;
                const diff = (d - rest) / d / 2;
                const mx = dx * diff, my = dy * diff;
                if (i !== 0) { a.x += mx; a.y += my; }
                if (i + 1 !== N - 1) { b.x -= mx; b.y -= my; }
            }
            pts[0].x = o.x; pts[0].y = o.y;
            pts[N - 1].x = hook.x; pts[N - 1].y = hook.y;
        }
    }

    /* ---------- drawing ---------- */

    function drawRope() {
        ctx.lineCap = "round"; ctx.lineJoin = "round";
        const trace = () => {
            ctx.beginPath();
            ctx.moveTo(pts[0].x, pts[0].y);
            for (let i = 1; i < N - 1; i++) {
                const mx = (pts[i].x + pts[i + 1].x) / 2, my = (pts[i].y + pts[i + 1].y) / 2;
                ctx.quadraticCurveTo(pts[i].x, pts[i].y, mx, my);
            }
            ctx.lineTo(pts[N - 1].x, pts[N - 1].y);
        };
        trace(); ctx.strokeStyle = "rgba(40,22,10,.9)"; ctx.lineWidth = 4; ctx.stroke();
        trace();
        ctx.strokeStyle = "rgb(184,115,51)"; ctx.lineWidth = 2.4;
        ctx.shadowColor = `rgba(${CYAN},.55)`; ctx.shadowBlur = 8; ctx.stroke();
        ctx.shadowBlur = 0;
        trace(); ctx.strokeStyle = "rgba(255,255,255,.45)"; ctx.lineWidth = 1; ctx.setLineDash([2, 5]); ctx.stroke();
        ctx.setLineDash([]);
    }

    function drawHook() {
        const a = pts[N - 2], b = pts[N - 1];
        const moved = Math.hypot(b.x - a.x, b.y - a.y) > 0.5;
        const ang = moved ? Math.atan2(b.y - a.y, b.x - a.x) : ang0;

        ctx.save();
        ctx.translate(hook.x, hook.y);
        ctx.rotate(ang);
        ctx.scale(1.2, 1.2);
        ctx.lineCap = "round";
        ctx.strokeStyle = "#d7dde2"; ctx.lineWidth = 2.8;
        ctx.shadowColor = `rgba(${CYAN},.9)`; ctx.shadowBlur = 10;

        ctx.beginPath(); ctx.arc(0, 0, 3.4, 0, 6.283); ctx.stroke();                    // eye
        ctx.beginPath(); ctx.moveTo(3.4, 0); ctx.lineTo(20, 0); ctx.stroke();           // shank
        ctx.beginPath();                                                                // three claws
        ctx.moveTo(19, 0); ctx.quadraticCurveTo(31, -3, 23, -13);   // claws curve back, like an anchor
        ctx.moveTo(19, 0); ctx.quadraticCurveTo(31, 3, 23, 13);
        ctx.moveTo(19, 0); ctx.lineTo(31, 0);
        ctx.stroke();

        ctx.shadowBlur = 0;
        ctx.fillStyle = `rgb(${CYAN})`;
        [[23, -13], [23, 13], [31, 0]].forEach((t) => {
            ctx.beginPath(); ctx.arc(t[0], t[1], 1.9, 0, 6.283); ctx.fill();
        });
        ctx.restore();
    }

    function drawFx(dt) {
        fx = fx.filter((f) => {
            if (f.type === "ring") {
                f.t += dt * f.speed;
                if (f.t >= 1) return false;
                ctx.strokeStyle = `rgba(${CYAN},${(1 - f.t) * 0.85})`;
                ctx.lineWidth = 2;
                ctx.beginPath(); ctx.arc(f.x, f.y, 4 + f.t * f.max, 0, 6.283); ctx.stroke();
            } else {
                f.life -= dt * 2.2;
                if (f.life <= 0) return false;
                f.x += f.vx * dt; f.y += f.vy * dt;
                f.vx *= 0.94; f.vy = f.vy * 0.94 + 90 * dt;
                ctx.fillStyle = `rgba(${f.c},${f.life})`;
                ctx.beginPath(); ctx.arc(f.x, f.y, 2 * f.life + 0.4, 0, 6.283); ctx.fill();
            }
            return true;
        });
    }

    function frame(ts) {
        const dt = Math.min(0.05, (ts - last) / 1000 || 0.016);
        last = ts;
        ctx.clearRect(0, 0, W, H);
        if (state !== "idle") {
            update(ts / 1000, dt);
            if (state !== "idle") { drawRope(); drawHook(); }
        }
        drawFx(dt);
        if ((state !== "idle" || fx.length) && !document.hidden) requestAnimationFrame(frame);
        else running = false;
    }

    function start() {
        if (running) return;
        running = true;
        last = performance.now();
        requestAnimationFrame(frame);
    }

    /* ---------- cursor: same trigger as the old arm ---------- */

    document.addEventListener("mousemove", (event) => {
        cursor.x = event.clientX; cursor.y = event.clientY;
        clearTimeout(idleTimer);
        if (state === "flying" || state === "attached") reel(true);   // you moved: pull it back
        idleTimer = setTimeout(throwHook, IDLE_MS);
    });

    document.addEventListener("visibilitychange", () => { if (!document.hidden && (state !== "idle" || fx.length)) start(); });
})();
