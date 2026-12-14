/* Salience Protocol — "What is Salience?" scroll-driven 3D story.
   400 messages on a rotating 3D cloud; a context window; overflow when everything is sent;
   a query pulse that scores each message; the latest exchange pinned; only the top messages go in.
   Plain canvas 2D with a hand-rolled perspective projection. No dependencies. */
(() => {
  const track = document.getElementById("storyTrack");
  const cv = document.getElementById("s3d");
  if (!track || !cv) return;
  const ctx = cv.getContext("2d");
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const STEPS = 6, N = 400, TOK = 240, BUDGET = 4000, SLOTS = 16;
  const $ = (id) => document.getElementById(id);
  const steps = [...document.querySelectorAll(".st")];
  const dots = [...document.querySelectorAll(".story-dots button")];

  // ---------- deterministic random ----------
  let seed = 7;
  const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);

  // ---------- the cloud: fibonacci sphere with depth jitter ----------
  const P = [];
  const golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < N; i++) {
    const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), th = golden * i;
    const rad = 0.72 + rnd() * 0.3;
    P.push({ x: Math.cos(th) * r * rad, y: y * rad, z: Math.sin(th) * r * rad, score: 0, sel: false, pin: false, flow: false, ph: rnd() * 6.28 });
  }
  // The "flight" topic: messages near one direction score high, a ring around them medium, the rest low.
  const fc = { x: 0.35, y: -0.25, z: -0.9 };
  const fl = Math.hypot(fc.x, fc.y, fc.z);
  const ang = (p) => Math.acos(Math.max(-1, Math.min(1, (p.x * fc.x + p.y * fc.y + p.z * fc.z) / (Math.hypot(p.x, p.y, p.z) * fl))));
  const order = P.map((p, i) => [ang(p), i]).sort((a, b) => a[0] - b[0]).map((e) => e[1]);
  order.forEach((idx, k) => {
    const p = P[idx];
    if (k < 12) p.score = 0.95 - k * 0.025;
    else if (k < 40) p.score = 0.42 + rnd() * 0.16;
    else p.score = rnd() < 0.06 ? 0.3 + rnd() * 0.15 : 0.03 + rnd() * 0.24;
  });
  order.slice(0, 12).forEach((idx) => (P[idx].sel = true));
  // The latest exchange: two messages, pinned whatever their score.
  const pins = [];
  for (let i = N - 1; pins.length < 2; i--) if (!P[i].sel) { P[i].pin = true; P[i].score = Math.max(P[i].score, 0.2); pins.push(i); }
  // Messages that pile in when "everything" is sent.
  const flowIdx = [];
  for (let i = 0; flowIdx.length < 48; i = (i + 37) % N) if (!P[i].sel && !P[i].pin && !P[i].flow) { P[i].flow = true; flowIdx.push(i); }
  const selIdx = order.slice(0, 12);
  const dropLabel = order[200];

  // ---------- helpers ----------
  const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
  const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const lerp = (a, b, t) => a + (b - a) * t;
  const hex = (h) => [parseInt(h.slice(1, 3), 16), parseInt(h.slice(3, 5), 16), parseInt(h.slice(5, 7), 16)];
  const STOPS = [[0, hex("#575868")], [0.32, hex("#6f7080")], [0.5, hex("#ffb347")], [0.72, hex("#ff7a3d")], [1, hex("#ff4d5e")]];
  function heat(s) {
    for (let i = 1; i < STOPS.length; i++) if (s <= STOPS[i][0]) {
      const [a, ca] = STOPS[i - 1], [b, cb] = STOPS[i], t = (s - a) / (b - a);
      return ca.map((c, j) => Math.round(lerp(c, cb[j], t)));
    }
    return STOPS[STOPS.length - 1][1];
  }
  const NEUTRAL = hex("#a9a8b3"), KEPT = hex("#5ef0cf"), HOT = hex("#ff4d5e");
  const mix = (a, b, t) => a.map((c, j) => Math.round(lerp(c, b[j], t)));
  const rgba = (c, a) => `rgba(${c[0]},${c[1]},${c[2]},${a})`;

  // ---------- layout ----------
  let W = 0, H = 0, dpr = 1, L = {};
  function layout() {
    dpr = Math.min(2, devicePixelRatio || 1);
    W = cv.clientWidth; H = cv.clientHeight;
    cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    if (W > 820) {
      const R = Math.min(H * 0.29, W * 0.17);
      L = { cx: W * 0.585, cy: H * 0.53, R, bx: W * 0.845, by: H * 0.53, bw: Math.min(200, W * 0.13), bh: Math.min(H * 0.5, 420), cols: 2, mobile: false };
    } else {
      const top = 190, bottom = H - 300, mid = (top + bottom) / 2, room = Math.max(120, bottom - top);
      const R = Math.min(W * 0.27, room * 0.42);
      L = { cx: W * 0.34, cy: mid, R, bx: W * 0.79, by: mid, bw: W * 0.3, bh: Math.min(room * 0.92, 300), cols: 2, mobile: true };
    }
    // slot rectangles inside the window (message chips)
    const pad = 12, cols = L.cols, rows = SLOTS / cols;
    const sw = (L.bw - pad * 2 - (cols - 1) * 6) / cols, sh = (L.bh - pad * 2 - 26 - (rows - 1) * 5) / rows;
    L.slots = [];
    for (let k = 0; k < SLOTS; k++) {
      const c = k % cols, r = Math.floor(k / cols);
      L.slots.push({ x: L.bx - L.bw / 2 + pad + c * (sw + 6), y: L.by - L.bh / 2 + pad + 22 + r * (sh + 5), w: sw, h: sh });
    }
  }

  // ---------- projection ----------
  function project(p, a, tilt, scale) {
    const ca = Math.cos(a), sa = Math.sin(a);
    let x = p.x * ca + p.z * sa, z = -p.x * sa + p.z * ca, y = p.y;
    const ct = Math.cos(tilt), st = Math.sin(tilt);
    const y2 = y * ct - z * st, z2 = y * st + z * ct;
    const k = 3.0 / (3.0 + z2 * scale);
    return { x: L.cx + x * L.R * scale * k, y: L.cy + y2 * L.R * scale * k, z: z2, k };
  }

  // ---------- state from scroll ----------
  let target = 0, v = 0, running = false, t0 = performance.now(), lastStep = -1;
  function readScroll() {
    const r = track.getBoundingClientRect();
    const total = r.height - innerHeight;
    target = clamp(-r.top / Math.max(1, total)) * STEPS;
    target = Math.min(target, STEPS - 0.001);
  }

  function chip(x, y, w, h, col, a, glow) {
    ctx.save();
    ctx.globalAlpha = a;
    if (glow) { ctx.shadowColor = rgba(col, 0.8); ctx.shadowBlur = 12; }
    ctx.fillStyle = rgba(col, 0.9);
    const r = Math.min(4, h / 2);
    ctx.beginPath();
    ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath(); ctx.fill();
    ctx.restore();
  }

  function label(x, y, text, col, align = "left", a = 1) {
    ctx.save();
    ctx.globalAlpha = a;
    ctx.font = "500 11px 'IBM Plex Mono', ui-monospace, monospace";
    const w = ctx.measureText(text).width + 14;
    const bx = align === "right" ? x - w : x;
    ctx.fillStyle = "rgba(10,12,18,.88)"; ctx.strokeStyle = rgba(col, 0.55); ctx.lineWidth = 1;
    ctx.beginPath(); ctx.roundRect ? ctx.roundRect(bx, y - 11, w, 22, 6) : ctx.rect(bx, y - 11, w, 22); ctx.fill(); ctx.stroke();
    ctx.fillStyle = rgba(col, 1); ctx.textBaseline = "middle"; ctx.fillText(text, bx + 7, y + 0.5);
    ctx.restore();
  }

  // ---------- frame ----------
  function frame(now) {
    if (!running) return;
    readScroll();
    v = reduce ? target : v + (target - v) * 0.09;
    if (Math.abs(target - v) < 0.0005) v = target;
    const s = Math.floor(v), t = v - s, e = ease(t);
    const time = now - t0;
    ctx.clearRect(0, 0, W, H);

    // copy + dots
    if (s !== lastStep) {
      steps.forEach((el, i) => el.classList.toggle("on", i === s));
      dots.forEach((el, i) => el.classList.toggle("on", i === s));
      lastStep = s;
    }

    const a = (reduce ? 0 : time * 0.00011) + v * 0.35;
    const tilt = 0.32 + Math.sin(time * 0.0002) * (reduce ? 0 : 0.04);
    const reveal = s > 0 ? 1 : ease(clamp(t * 1.15));
    const scale = lerp(0.55, 1, reveal);

    // window (box) visibility and colour
    const boxA = s === 0 ? 0 : s === 1 ? e : 1;
    const flowing = s === 2 ? e : s === 3 ? 1 - ease(clamp(t / 0.3)) : 0;   // everything streams in, then back out
    const pulse = s < 3 ? 0 : s === 3 ? ease(clamp(t / 0.85)) : 1;           // scoring wave
    const pinT = s < 4 ? 0 : s === 4 ? ease(clamp(t / 0.8)) : 1;
    const selT = s < 5 ? 0 : t;                                            // staggered below
    const fade = s < 5 ? 0 : ease(clamp(t / 0.6));

    // ----- cloud -----
    const proj = P.map((p, i) => ({ i, q: project(p, a, tilt, scale) })).sort((m, n) => n.q.z - m.q.z);
    const toBox = new Map();      // i -> {x,y,u,slot,over}
    if (flowing > 0) flowIdx.forEach((i, k) => {
      const d = (k / flowIdx.length) * 0.55, u = ease(clamp((flowing - d) / 0.45));
      if (u > 0) toBox.set(i, { u, slot: k, over: k >= SLOTS });
    });
    if (pinT > 0) pins.forEach((i, k) => toBox.set(i, { u: pinT, slot: k, over: false, pin: true }));
    if (selT > 0) selIdx.forEach((i, k) => {
      const d = (k / selIdx.length) * 0.5, u = ease(clamp((selT - d) / 0.38));
      if (u > 0) toBox.set(i, { u, slot: k + 2, over: false });
    });

    ctx.globalCompositeOperation = "lighter";
    for (const { i, q } of proj) {
      if (i / N > reveal) continue;
      const p = P[i];
      const depth = clamp((1.3 - q.z) / 2.2, 0.15, 1);
      const r = Math.hypot(p.x, p.y, p.z);
      const scored = clamp((pulse * 1.15 - r * 0.95) / 0.12);
      let col = mix(NEUTRAL, heat(p.score), scored);
      if (p.pin && pinT > 0) col = mix(col, KEPT, pinT);
      let alpha = (0.25 + 0.65 * depth) * (s === 1 || s === 2 ? lerp(1, 0.55, boxA) : 1);
      if (scored > 0 && p.score < 0.32) alpha *= lerp(1, 0.55, scored);
      if (fade > 0 && !p.sel && !p.pin) alpha *= lerp(1, 0.3, fade);
      const tb = toBox.get(i);
      if (tb) continue;                                    // drawn with the window below
      const tw = 0.75 + 0.25 * Math.sin(time * 0.002 + p.ph);
      const size = (1.1 + depth * 1.9 + (scored * p.score > 0.6 ? 1.2 : 0)) * (reduce ? 1 : tw * 0.25 + 0.75) * (L.mobile ? 0.85 : 1);
      ctx.fillStyle = rgba(col, alpha);
      ctx.beginPath(); ctx.arc(q.x, q.y, size, 0, 6.283); ctx.fill();
      if (scored > 0.5 && p.score > 0.6) {          // halo on hot messages
        ctx.fillStyle = rgba(col, alpha * 0.18);
        ctx.beginPath(); ctx.arc(q.x, q.y, size * 3.2, 0, 6.283); ctx.fill();
      }
    }
    ctx.globalCompositeOperation = "source-over";

    // ----- query pulse ring + factor orbit (step 4) -----
    if (s === 3 || (s === 4 && t < 0.4)) {
      const ra = s === 3 ? 1 : 1 - t / 0.4;
      const rr = pulse * 1.15 * L.R * scale;
      ctx.save();
      ctx.globalAlpha = ra * (1 - pulse * 0.6);
      ctx.strokeStyle = "#ffb347"; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.ellipse(L.cx, L.cy, rr, rr * 0.92, 0, 0, 6.283); ctx.stroke();
      ctx.restore();
      ctx.save();
      ctx.globalAlpha = ra * clamp(t * 3);
      ctx.strokeStyle = "rgba(255,179,71,.22)"; ctx.setLineDash([2, 5]);
      const ox = L.R * scale * (L.mobile ? 1.05 : 1.14), oy = L.R * scale * 0.4;
      ctx.beginPath(); ctx.ellipse(L.cx, L.cy, ox, oy, -0.12, 0, 6.283); ctx.stroke(); ctx.setLineDash([]);
      const F = ["R", "T", "I", "N", "U", "C"];
      F.forEach((f, k) => {
        const th = (reduce ? 0 : time * 0.0004) + (k / 6) * 6.283;
        const x = L.cx + Math.cos(th) * ox, y = L.cy + Math.sin(th) * oy - Math.cos(th) * ox * Math.sin(-0.12);
        const front = Math.sin(th) > 0;
        ctx.fillStyle = front ? "rgba(10,12,18,.92)" : "rgba(10,12,18,.6)";
        ctx.strokeStyle = front ? "#ffb347" : "rgba(255,179,71,.35)";
        ctx.beginPath(); ctx.arc(x, y, 13, 0, 6.283); ctx.fill(); ctx.stroke();
        ctx.fillStyle = front ? "#ffe3a1" : "rgba(255,227,161,.5)";
        ctx.font = "600 12px 'IBM Plex Mono', monospace"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
        ctx.fillText(f, x, y + 0.5);
      });
      ctx.restore();
    }

    // ----- context window -----
    const overCount = flowing > 0 ? [...toBox.values()].filter((b) => b.over && b.u > 0.9).length : 0;
    const overflow = overCount > 0;
    if (boxA > 0) {
      const { bx, by, bw, bh } = L;
      const x0 = bx - bw / 2, y0 = by - bh / 2, dx = 16, dy = -14;
      const edge = overflow ? HOT : KEPT;
      ctx.save();
      ctx.globalAlpha = boxA;
      // back face + connectors (3D cuboid)
      ctx.strokeStyle = rgba(edge, 0.25); ctx.lineWidth = 1;
      ctx.strokeRect(x0 + dx, y0 + dy, bw, bh);
      [[0, 0], [bw, 0], [0, bh], [bw, bh]].forEach(([ax, ay]) => { ctx.beginPath(); ctx.moveTo(x0 + ax, y0 + ay); ctx.lineTo(x0 + ax + dx, y0 + ay + dy); ctx.stroke(); });
      // glass front
      const g = ctx.createLinearGradient(x0, y0, x0 + bw, y0 + bh);
      g.addColorStop(0, rgba(edge, 0.10)); g.addColorStop(1, rgba(edge, 0.02));
      ctx.fillStyle = g; ctx.fillRect(x0, y0, bw, bh);
      ctx.shadowColor = rgba(edge, 0.6); ctx.shadowBlur = 24;
      ctx.strokeStyle = rgba(edge, 0.85); ctx.lineWidth = 1.4; ctx.strokeRect(x0, y0, bw, bh);
      ctx.shadowBlur = 0;
      ctx.fillStyle = rgba(edge, 0.95);
      ctx.font = "500 10.5px 'IBM Plex Mono', monospace"; ctx.textAlign = "left"; ctx.textBaseline = "alphabetic";
      ctx.fillText(L.mobile ? "CONTEXT" : "CONTEXT WINDOW", x0 + 12, y0 + 18);
      ctx.fillStyle = "rgba(169,168,179,.8)";
      ctx.textAlign = "center";
      ctx.fillText(L.mobile ? "what the model reads" : "what the model reads", bx, y0 + bh + 20);
      // empty slots
      L.slots.forEach((sl) => { ctx.strokeStyle = "rgba(255,255,255,.07)"; ctx.strokeRect(sl.x + 0.5, sl.y + 0.5, sl.w - 1, sl.h - 1); });
      ctx.restore();
    }

    // messages travelling into / sitting in the window
    for (const [i, b] of toBox) {
      if (i / N > reveal) continue;
      const p = P[i];
      const q = project(p, a, tilt, scale);
      let dest;
      if (b.over) {               // spill above the window
        const k = b.slot - SLOTS, col = k % 4, row = Math.floor(k / 4);
        dest = { x: L.bx - L.bw / 2 + 8 + col * (L.bw / 4) + Math.sin(k * 7.1) * 6, y: L.by - L.bh / 2 - 26 - row * 13 + Math.cos(k * 3.3) * 4, w: L.bw / 4 - 10, h: 9 };
      } else dest = L.slots[b.slot];
      const x = lerp(q.x, dest.x + dest.w / 2, b.u), y = lerp(q.y, dest.y + dest.h / 2, b.u);
      const w = lerp(4, dest.w, clamp((b.u - 0.75) / 0.25)), h = lerp(4, dest.h, clamp((b.u - 0.75) / 0.25));
      let col = b.pin ? KEPT : flowing > 0 && !b.pin && !p.sel ? (b.over ? HOT : NEUTRAL) : heat(Math.max(p.score, 0.55));
      chip(x - w / 2, y - h / 2, w, h, col, b.over ? 0.85 : 0.95, b.pin || p.sel);
    }

    // reason labels (final step)
    if (s === 5 && t > 0.55) {
      const la = clamp((t - 0.55) / 0.2);
      const s0 = L.slots[2], s1 = L.slots[3];
      if (!L.mobile) {
        label(L.bx - L.bw / 2 - 14, s0.y + s0.h / 2, "kept · R 0.95 · mentions flight", hex("#ffb347"), "right", la);
        label(L.bx - L.bw / 2 - 14, L.slots[0].y + L.slots[0].h / 2, "pinned · latest exchange", KEPT, "right", la);
        const dq = project(P[dropLabel], a, tilt, scale);
        label(dq.x + 10, dq.y, "dropped · R 0.07 · hotel tips", hex("#8a8a99"), "left", la * 0.9);
      }
    }

    // ----- HUD -----
    const msgs = Math.round(N * reveal);
    let tokens = 0;
    if (s === 2) tokens = Math.round(N * TOK * e);
    else if (s === 3) tokens = Math.round(N * TOK * (1 - ease(clamp(t / 0.3))));
    else if (s === 4) tokens = Math.round(520 * pinT);
    else if (s === 5) tokens = Math.round(520 + 3120 * ease(clamp(selT / 0.9)));
    $("hMsgs").textContent = msgs.toLocaleString();
    $("hTok").textContent = tokens.toLocaleString();
    const pct = tokens / BUDGET;
    const bar = $("hBar"), pc = $("hPct");
    bar.style.width = Math.min(100, pct * 100) + "%";
    bar.classList.toggle("over", pct > 1); pc.classList.toggle("over", pct > 1);
    pc.textContent = pct > 1 ? `${Math.round(pct * 100).toLocaleString()}% · over budget` : `${Math.round(pct * 100)}%`;
    const ansOn = s === 5 && t > 0.72;
    $("storyQ").classList.toggle("on", s >= 3 && !(L.mobile && ansOn));
    $("storyA").classList.toggle("on", ansOn);

    requestAnimationFrame(frame);
  }

  // ---------- wiring ----------
  layout();
  addEventListener("resize", layout);
  new IntersectionObserver(([en]) => {
    const was = running;
    running = en.isIntersecting;
    if (running && !was) { layout(); requestAnimationFrame(frame); }
  }, { rootMargin: "100px" }).observe(track);
  dots.forEach((d, i) => d.addEventListener("click", () => {
    const r = track.getBoundingClientRect();
    const total = r.height - innerHeight;
    const at = (i + (i === STEPS - 1 ? 0.92 : 0.62)) / STEPS;
    scrollTo({ top: scrollY + r.top + at * total, behavior: reduce ? "auto" : "smooth" });
  }));
})();
