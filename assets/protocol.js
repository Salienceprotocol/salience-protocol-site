/* Salience Protocol — motion + interactive pieces. No dependencies. */
(() => {
  const $ = (s, r = document) => r.querySelector(s);
  const $$ = (s, r = document) => [...r.querySelectorAll(s)];
  const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const DPR = Math.min(2, window.devicePixelRatio || 1);
  const fmt = (n) => n >= 1e9 ? (n / 1e9).toFixed(1) + "B" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "k" : String(Math.round(n));

  /* ---------- nav ---------- */
  const nav = $("#nav");
  const onScroll = () => nav && nav.classList.toggle("solid", scrollY > 30);
  addEventListener("scroll", onScroll, { passive: true }); onScroll();

  /* ---------- word split + reveal ---------- */
  $$("[data-words]").forEach((el) => {
    let i = 0;
    const walk = (node) => {
      [...node.childNodes].forEach((n) => {
        if (n.nodeType === 3) {
          const frag = document.createDocumentFragment();
          n.textContent.split(/(\s+)/).forEach((part) => {
            if (!part) return;
            if (/^\s+$/.test(part)) { frag.appendChild(document.createTextNode(" ")); return; }
            const w = document.createElement("span"); w.className = "w";
            const inner = document.createElement("span"); inner.textContent = part; inner.style.setProperty("--i", i++);
            w.appendChild(inner); frag.appendChild(w);
          });
          n.replaceWith(frag);
        } else if (n.nodeType === 1) {
          // wrap the element itself (e.g. <em>) as one word group
          const w = document.createElement("span"); w.className = "w";
          const inner = document.createElement("span"); inner.style.setProperty("--i", i++);
          n.replaceWith(w); inner.appendChild(n); w.appendChild(inner);
        }
      });
    };
    walk(el);
  });
  const io = new IntersectionObserver((es) => es.forEach((e) => {
    if (!e.isIntersecting) return;
    e.target.classList.add("in");
    e.target.dispatchEvent(new CustomEvent("reveal"));
    io.unobserve(e.target);
  }), { threshold: 0.18, rootMargin: "0px 0px -8% 0px" });
  $$(".rv,[data-words],.factor,.road").forEach((el) => io.observe(el));

  /* ---------- odometers ---------- */
  $$("[data-odo]").forEach((el) => {
    const val = el.dataset.odo;
    el.innerHTML = "";
    [...val].forEach((ch, k) => {
      if (!/\d/.test(ch)) { const s = document.createElement("span"); s.textContent = ch; el.appendChild(s); return; }
      const col = document.createElement("span"); col.className = "col"; col.style.setProperty("--d", k * 140 + "ms");
      for (let r = 0; r < 3; r++) for (let d = 0; d < 10; d++) { const s = document.createElement("span"); s.textContent = d; col.appendChild(s); }
      col.dataset.t = 20 + +ch; el.appendChild(col);
    });
    const go = () => $$(".col", el).forEach((c) => c.style.transform = `translateY(-${c.dataset.t}em)`);
    const host = el.closest(".rv") || el;
    if (reduce) go(); else host.addEventListener("reveal", go, { once: true });
    if (host.classList.contains("in")) go();
  });

  /* ---------- canvas helper ---------- */
  function fit(cv) {
    const r = cv.getBoundingClientRect();
    cv.width = Math.max(1, r.width * DPR); cv.height = Math.max(1, r.height * DPR);
    const ctx = cv.getContext("2d"); ctx.setTransform(DPR, 0, 0, DPR, 0, 0);
    return { ctx, w: r.width, h: r.height };
  }
  function visibleLoop(cv, draw) {
    let on = false, raf = 0;
    const tick = (t) => { draw(t); if (on) raf = requestAnimationFrame(tick); };
    new IntersectionObserver(([e]) => {
      on = e.isIntersecting;
      if (on && !raf) raf = requestAnimationFrame(tick);
      if (!on) { cancelAnimationFrame(raf); raf = 0; }
    }).observe(cv);
  }

  /* ---------- 00 hero field: tokens drift; salient ones flow into the window ---------- */
  (function hero() {
    const cv = $("#field"); if (!cv) return;
    let S, P = [], mouse = { x: -1e4, y: -1e4 }, ax, ay, aw, ah, epoch = 0;
    function init() {
      S = fit(cv);
      const n = Math.round(Math.min(1100, S.w * S.h / 1500));
      ax = S.w * (S.w > 900 ? 0.78 : 0.5); ay = S.h * 0.5; aw = Math.min(120, S.w * 0.08); ah = S.h * 0.34;
      P = Array.from({ length: n }, () => ({ x: Math.random() * S.w, y: Math.random() * S.h, vx: 0, vy: 0, s: Math.random() ** 3, ph: Math.random() * 6.28, sel: false, slot: 0 }));
      rescore();
    }
    function rescore() {
      epoch++;
      P.forEach((p) => { p.s = Math.random() ** 3; p.sel = false; });
      const top = [...P].sort((a, b) => b.s - a.s).slice(0, Math.round(P.length * 0.07));
      top.forEach((p, i) => { p.sel = true; p.slot = i / top.length; });
    }
    addEventListener("resize", () => { clearTimeout(init.t); init.t = setTimeout(init, 150); });
    cv.parentElement.addEventListener("pointermove", (e) => { const r = cv.getBoundingClientRect(); mouse.x = e.clientX - r.left; mouse.y = e.clientY - r.top; });
    cv.parentElement.addEventListener("pointerleave", () => { mouse.x = mouse.y = -1e4; });
    init();
    setInterval(rescore, 5200);
    visibleLoop(cv, (t) => {
      const { ctx, w, h } = S, tt = t / 1000;
      ctx.clearRect(0, 0, w, h);
      // the window (aperture): only on wide screens, where it sits beside the hero text
      if (w > 1100) {
      ctx.save(); ctx.translate(ax, ay);
      for (let k = 0; k < 4; k++) {
        ctx.beginPath(); ctx.ellipse(0, 0, aw + k * 26, ah + k * 22, 0, 0, Math.PI * 2);
        ctx.setLineDash(k === 1 ? [2, 10] : k === 3 ? [60, 30, 4, 30] : []);
        ctx.lineDashOffset = (k % 2 ? 1 : -1) * tt * 18;
        ctx.strokeStyle = k === 0 ? "rgba(255,179,71,.5)" : `rgba(255,255,255,${0.09 - k * 0.015})`;
        ctx.lineWidth = 1; ctx.stroke();
      }
      const g = ctx.createRadialGradient(0, 0, 0, 0, 0, ah);
      g.addColorStop(0, "rgba(255,122,61,.10)"); g.addColorStop(1, "rgba(255,122,61,0)");
      ctx.fillStyle = g; ctx.beginPath(); ctx.ellipse(0, 0, aw, ah, 0, 0, Math.PI * 2); ctx.fill();
      ctx.setLineDash([]); ctx.font = "11px 'IBM Plex Mono', monospace"; ctx.fillStyle = "rgba(255,227,161,.75)";
      ctx.fillText("CONTEXT WINDOW · 16k", -aw - 10, -ah - 34);
      ctx.restore();
      }
      // particles
      ctx.globalCompositeOperation = "lighter";
      for (const p of P) {
        const dx = p.x - mouse.x, dy = p.y - mouse.y, md = dx * dx + dy * dy;
        const lit = md < 26000 ? 1 - md / 26000 : 0;
        if (p.sel) {
          const tx = ax + Math.sin(p.slot * 40 + tt * 0.6) * aw * 0.55, ty = ay - ah * 0.85 + p.slot * ah * 1.7;
          p.vx += (tx - p.x) * 0.004; p.vy += (ty - p.y) * 0.004;
          p.vx *= 0.9; p.vy *= 0.9;
        } else {
          const a = Math.sin(p.y * 0.006 + tt * 0.3) + Math.cos(p.x * 0.004 - tt * 0.2);
          p.vx += Math.cos(a) * 0.02 - 0.004; p.vy += Math.sin(a) * 0.02;
          const ex = p.x - ax, ey = p.y - ay; // stay out of the window
          const inside = (ex * ex) / ((aw + 30) ** 2) + (ey * ey) / ((ah + 30) ** 2);
          if (inside < 1) { p.vx += ex * 0.0009; p.vy += ey * 0.0009; }
          if (lit) { p.vx += dx * 0.00025 * lit; p.vy += dy * 0.00025 * lit; }
          p.vx *= 0.96; p.vy *= 0.96;
        }
        p.x += p.vx; p.y += p.vy;
        if (p.x < -10) p.x = w + 10; if (p.x > w + 10) p.x = -10; if (p.y < -10) p.y = h + 10; if (p.y > h + 10) p.y = -10;
        const tw = 0.6 + 0.4 * Math.sin(tt * 2 + p.ph);
        if (p.sel) {
          ctx.fillStyle = `rgba(255,${140 + p.slot * 90 | 0},${70 + p.slot * 60 | 0},${0.18 * tw})`;
          ctx.beginPath(); ctx.arc(p.x, p.y, 6, 0, 6.283); ctx.fill();
          ctx.fillStyle = `rgba(255,227,161,${0.9 * tw})`; ctx.fillRect(p.x - 1.2, p.y - 1.2, 2.4, 2.4);
        } else {
          const al = 0.07 + p.s * 0.35 + lit * 0.5;
          ctx.fillStyle = lit ? `rgba(255,${180 + lit * 50 | 0},120,${al})` : `rgba(210,215,235,${al})`;
          ctx.fillRect(p.x, p.y, 1.4, 1.4);
        }
      }
      ctx.globalCompositeOperation = "source-over";
    });
  })();

  /* ---------- 01 growth chart ---------- */
  (function growth() {
    const cv = $("#growth"); if (!cv) return;
    let S, start = 0, done = false;
    const N = 84, OV = 30000, TH = 120000, HB = 16000;
    let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
    const base = [], sal = []; let b = OV, s = OV;
    for (let i = 0; i < N; i++) {
      const d = 800 + rnd() * 5200 + (rnd() < 0.08 ? 18000 : 0);
      b += d; s += d;
      if (b > 190000) b = OV + 22000; // the agent's own compaction
      if (s > TH) s = OV + HB + d;     // fresh start with memory
      base.push(b); sal.push(s);
    }
    const totA = base.reduce((a, c) => a + c, 0), totB = sal.reduce((a, c) => a + c, 0);
    const resize = () => { S = fit(cv); };
    addEventListener("resize", resize); resize();
    cv.closest(".rv").addEventListener("reveal", () => { start = performance.now(); });
    visibleLoop(cv, (t) => {
      const { ctx, w, h } = S; if (!start) return;
      const p = reduce ? 1 : Math.min(1, (t - start) / 3200), n = Math.max(1, Math.round(p * N));
      ctx.clearRect(0, 0, w, h);
      const pad = 34, top = 18, bw = (w - pad - 12) / N, Y = (v) => h - 26 - (v / 210000) * (h - 26 - top);
      ctx.font = "10px 'IBM Plex Mono', monospace"; ctx.fillStyle = "rgba(255,255,255,.3)"; ctx.strokeStyle = "rgba(255,255,255,.06)";
      [50000, 100000, 150000, 200000].forEach((v) => { ctx.beginPath(); ctx.moveTo(pad, Y(v)); ctx.lineTo(w - 8, Y(v)); ctx.stroke(); ctx.fillText(v / 1000 + "k", 2, Y(v) + 3); });
      ctx.setLineDash([4, 4]); ctx.strokeStyle = "rgba(255,179,71,.45)"; ctx.beginPath(); ctx.moveTo(pad, Y(TH)); ctx.lineTo(w - 8, Y(TH)); ctx.stroke(); ctx.setLineDash([]);
      ctx.fillStyle = "rgba(255,179,71,.7)"; ctx.fillText("fresh-start threshold", w - 150, Y(TH) - 6);
      for (let i = 0; i < n; i++) {
        const x = pad + i * bw;
        ctx.fillStyle = "rgba(255,255,255,.13)"; ctx.fillRect(x, Y(base[i]), bw - 1.5, h - 26 - Y(base[i]));
      }
      const gr = ctx.createLinearGradient(pad, 0, w, 0); gr.addColorStop(0, "#ff4d5e"); gr.addColorStop(.5, "#ff7a3d"); gr.addColorStop(1, "#ffb347");
      ctx.strokeStyle = gr; ctx.lineWidth = 2; ctx.beginPath();
      for (let i = 0; i < n; i++) { const x = pad + i * bw + bw / 2; i ? ctx.lineTo(x, Y(sal[i])) : ctx.moveTo(x, Y(sal[i])); }
      ctx.stroke(); ctx.lineWidth = 1;
      ctx.fillStyle = "rgba(255,255,255,.3)"; ctx.fillText("call 1", pad, h - 8); ctx.fillText("call " + N, w - 52, h - 8);
      const ra = base.slice(0, n).reduce((a, c) => a + c, 0), rb = sal.slice(0, n).reduce((a, c) => a + c, 0);
      $("#gA").textContent = fmt(ra); $("#gB").textContent = fmt(rb); $("#gS").textContent = Math.round((1 - rb / ra) * 100) + "%";
      if (p >= 1 && !done) { done = true; $("#gS").textContent = Math.round((1 - totB / totA) * 100) + "%"; }
    });
  })();

  /* ---------- 02 protocol pipeline ---------- */
  (function pipe() {
    const cv = $("#pipe"); if (!cv) return;
    let S; const resize = () => { S = fit(cv); }; addEventListener("resize", resize); resize();
    const parts = []; let last = 0, kind = 0;
    const stages = $$("#stages .stage");
    const xs = () => [S.w * 0.1, S.w * 0.37, S.w * 0.58, S.w * 0.86];
    visibleLoop(cv, (t) => {
      const { ctx, w, h } = S, X = xs(), mid = h * 0.56, laneP = h * 0.2;
      if (t - last > 150) {
        last = t; kind++;
        const pin = kind % 9 === 0;
        parts.push({ x: X[0] - 40, y: mid + (Math.random() - .5) * 60, s: Math.random() ** 1.6, pin, v: 2.6 + Math.random() * 1.2, st: 0, a: 1, vy: 0 });
      }
      ctx.clearRect(0, 0, w, h);
      // rails
      ctx.strokeStyle = "rgba(255,255,255,.07)"; ctx.beginPath(); ctx.moveTo(X[0] - 40, mid); ctx.lineTo(X[3], mid); ctx.stroke();
      ctx.strokeStyle = "rgba(94,240,207,.22)"; ctx.setLineDash([3, 6]); ctx.beginPath();
      ctx.moveTo(X[0] + 30, mid); ctx.bezierCurveTo(X[1], laneP - 10, X[2], laneP - 10, X[3] - 40, mid - 40); ctx.stroke(); ctx.setLineDash([]);
      // stage markers
      const labels = ["SPLIT", "SCORE", "PIN", "SELECT"];
      ctx.font = "11px 'IBM Plex Mono', monospace";
      X.forEach((x, i) => {
        ctx.fillStyle = "rgba(255,255,255,.45)"; ctx.fillText("0" + (i + 1) + " " + labels[i], x - 26, h - 18);
        if (i === 1) { // scoring gate with scan line
          ctx.strokeStyle = "rgba(255,179,71,.5)"; ctx.strokeRect(x - 2, mid - 90, 4, 180);
          const sy = mid - 90 + ((t / 8) % 180); ctx.fillStyle = "rgba(255,227,161,.9)"; ctx.fillRect(x - 14, sy, 28, 1.5);
        }
        if (i === 2) { ctx.fillStyle = "rgba(94,240,207,.7)"; ctx.fillText("latest exchange", x - 46, laneP - 22); }
      });
      // window
      const wx = X[3] - 30, ww = Math.min(150, w * 0.13), wh = 210;
      ctx.strokeStyle = "rgba(255,179,71,.55)"; ctx.strokeRect(wx, mid - wh / 2, ww, wh);
      ctx.fillStyle = "rgba(255,122,61,.06)"; ctx.fillRect(wx, mid - wh / 2, ww, wh);
      ctx.fillStyle = "rgba(255,227,161,.8)"; ctx.fillText("WINDOW · budget", wx, mid - wh / 2 - 10);
      // particles
      for (let i = parts.length - 1; i >= 0; i--) {
        const p = parts[i];
        if (p.pin) {
          const u = Math.min(1, (p.x - X[0]) / (X[3] - X[0] - 40));
          p.x += p.v * 1.1; const q = Math.max(0, u);
          p.y = (1 - q) ** 3 * mid + 3 * (1 - q) ** 2 * q * (laneP - 10) + 3 * (1 - q) * q * q * (laneP - 10) + q ** 3 * (mid - 40);
          if (p.x > wx + 10) { p.st = 2; }
        } else {
          p.x += p.v;
          if (p.st === 0 && p.x > X[1]) p.st = p.s > 0.5 ? 2 : 1;
          if (p.st === 1) { p.vy += 0.08; p.y += p.vy; p.a -= 0.012; }
          else p.y += (mid + (p.s - .75) * 160 - p.y) * (p.x > X[1] ? 0.04 : 0.02);
        }
        if (p.x > wx + ww * (0.25 + 0.6 * (p.s || 0.5))) { p.x = wx + ww * (0.25 + 0.6 * (p.s || 0.5)); p.a -= 0.008; }
        if (p.a <= 0 || p.y > h + 20) { parts.splice(i, 1); continue; }
        const scored = p.st > 0 || p.pin;
        const col = p.pin ? `rgba(94,240,207,${p.a})` : !scored ? `rgba(220,220,235,${0.55 * p.a})`
          : p.st === 2 ? `rgba(255,${120 + p.s * 110 | 0},${60 + p.s * 80 | 0},${p.a})` : `rgba(255,77,94,${0.5 * p.a})`;
        ctx.fillStyle = col;
        const sz = p.pin ? 11 : 8;
        ctx.fillRect(p.x - sz / 2, p.y - sz / 2, sz + (scored && !p.pin ? p.s * 10 : 0), sz * 0.7);
      }
      // stage highlight follows time
      const k = Math.floor(t / 1600) % 4; stages.forEach((s, i) => s.classList.toggle("lit", i <= k));
    });
  })();

  /* ---------- 04 live chamber ---------- */
  (function chamber() {
    const board = $("#board"); if (!board) return;
    const H = [
      ["user", "Set up a FastAPI service for payment webhooks with a Postgres orders table."],
      ["assistant", "Created app/main.py with POST /webhooks/payments. Orders table: id uuid, customer_id, amount_cents, currency, status (pending | paid | refunded), created_at. Migration in db/001_orders.sql."],
      ["tool", "[Write] db/001_orders.sql  CREATE TABLE orders (id uuid primary key, customer_id text not null, amount_cents int, currency char(3), status text, created_at timestamptz default now());"],
      ["tool", "$ alembic upgrade head\nINFO  Running upgrade -> 001_orders\nINFO  Context impl PostgresqlImpl. Will assume transactional DDL. " + "INFO  ... ".repeat(30), 1],
      ["user", "Add signature verification for incoming webhooks."],
      ["assistant", "Added verify_signature() in app/security.py: HMAC-SHA256 over the raw body with WEBHOOK_SECRET. Requests whose timestamp is older than 5 minutes are rejected with 400."],
      ["tool", "$ pytest tests/test_security.py\n..F\nFAILED test_rejects_old_timestamp - AssertionError: 200 != 400\n" + "  File app/security.py, line 31 ... ".repeat(8)],
      ["assistant", "The old-timestamp auth test failed because the tolerance check compared seconds with milliseconds. Fixed: the header timestamp is divided by 1000 before comparing. All 14 tests pass."],
      ["user", "Make the dashboard sidebar collapsible."],
      ["assistant", "Sidebar now collapses below 900px; the state is saved in localStorage under 'sb-collapsed'."],
      ["tool", "[Edit] web/src/Sidebar.tsx  + const [collapsed, setCollapsed] = useLocalStorage('sb-collapsed', false)"],
      ["tool", "$ npm run build\n> vite build\n" + "transforming (412) src/components/... ".repeat(26), 1],
      ["user", "Why is CI so slow?"],
      ["assistant", "CI re-installs node_modules on every run. Added actions/cache keyed on package-lock.json: the build went from 6 minutes to 2."],
      ["tool", "CI run #212  ✓ install (cache hit)  ✓ lint  ✓ test  ✓ build  " + "step log ... ".repeat(30), 1],
      ["user", "Idempotency: what happens if the same event arrives twice?"],
      ["assistant", "Decision: processed event ids go in a processed_events table with a unique key. A duplicate returns 200 and has no side effects: no second charge, refund or email."],
      ["tool", "[Write] db/002_processed_events.sql  CREATE TABLE processed_events (event_id text primary key, received_at timestamptz default now());"],
      ["user", "Add a /health endpoint."],
      ["assistant", "GET /health returns {status: 'ok', db: true}; it checks the database with SELECT 1."],
      ["tool", "$ curl localhost:8000/health\n{\"status\":\"ok\",\"db\":true}"],
      ["user", "Should we rate limit the webhook endpoint?"],
      ["assistant", "Proposal (not built yet): a token bucket of 50 requests per second per source IP, stored in Redis, returning 429 when empty. Waiting for your go-ahead."],
      ["user", "Later. First the refund flow."],
      ["assistant", "Refunds: POST /refunds sets the order status to refunded and emits payment.refunded. The amount must not exceed amount_cents; partial refunds are allowed."],
      ["tool", "$ pytest -q\n" + ".".repeat(120) + "\n38 passed in 4.1s", 1],
      ["user", "The provider retries failed webhooks. How should we retry our own calls to the fulfilment service?"],
      ["assistant", "Three ways: 1) fixed delay, every 30 s, 5 tries. 2) exponential backoff with jitter: 1 s, 2 s, 4 s … up to 6 tries, then alert. 3) an outbox table plus a worker that retries until it succeeds. I'd start with 2 and move to 3 when volume grows."],
      ["tool", "$ pytest -q\n" + ".".repeat(140) + "\n41 passed in 4.4s", 1],
      ["tool", "[Read] app/fulfilment.py  def send_to_fulfilment(order): resp = requests.post(FULFIL_URL, json=order.payload(), timeout=5); resp.raise_for_status()"],
      ["tool", "$ ruff check .\nAll checks passed! " + "checked file ... ".repeat(24), 1],
      ["tool", "$ git diff --stat\n app/main.py | 12 ++-\n app/refunds.py | 48 +++++\n " + "tests/... | 3 + ".repeat(14), 1],
    ].map(([r, t, noise], i) => ({ i, r, t, noise: !!noise, tok: Math.max(18, Math.round(t.length / 4)) }));
    const Q = [
      { q: "ok, go with option 2", need: [27, 29], note: "A short follow-up. Its words match almost nothing, so only pinning the latest reply keeps what 'option 2' means." },
      { q: "The old-timestamp auth test fails again. What did we do last time?", need: [5, 6, 7], note: "The fix is far back in the history. Relevance finds it; 'most recent' cannot." },
      { q: "Write a query for paid orders per customer.", need: [1, 2], note: "Needs the schema from the first minutes of the session." },
      { q: "Ok, add the rate limit now.", need: [21, 22], note: "Refers to a proposal from mid-session, not to the latest reply." },
      { q: "Can a duplicate event trigger a second refund?", need: [16, 17, 24], note: "Needs two decisions made at different times." },
    ];
    const STOP = new Set("a an the and or of to in on for with is are was be it this that we our you your i me my what why how can should do did does at by as from not now ok go again last time".split(" "));
    const stem = (w) => w.replace(/(ing|ed|es|s)$/, "");
    const toks = (s) => (s.toLowerCase().match(/[a-z0-9_]+/g) || []).filter((w) => w.length > 1 && !STOP.has(w)).map(stem);
    const docs = H.map((h) => toks(h.t)), N = docs.length, avg = docs.reduce((a, d) => a + d.length, 0) / N;
    const df = {}; docs.forEach((d) => new Set(d).forEach((w) => df[w] = (df[w] || 0) + 1));
    const bm25 = (q, d) => { let s = 0; const tf = {}; d.forEach((w) => tf[w] = (tf[w] || 0) + 1);
      q.forEach((w) => { if (!tf[w]) return; const idf = Math.log(1 + (N - df[w] + .5) / (df[w] + .5)); s += idf * tf[w] * 2.2 / (tf[w] + 1.2 * (.25 + .75 * d.length / avg)); }); return s; };
    const IMP = /decision|fail|error|must|not exceed|unique|proposal|table|schema|reject|fixed/i, ACT = /\[write\]|\[edit\]|app\/|db\/|def |create table|post |get /i;
    let qi = 0, mode = "sal", budget = 1100, last = null;
    const total = H.reduce((a, h) => a + h.tok, 0);

    function run() {
      const q = toks(Q[qi].q), raw = docs.map((d) => bm25(q, d)), mx = Math.max(...raw) || 1;
      const rel = raw.map((v) => v / mx);
      const adj = rel.map((v, i) => Math.max(v, 0.4 * Math.max(rel[i - 1] || 0, H[i].r === "user" ? rel[i + 1] || 0 : 0)));
      const sc = H.map((h, i) => {
        const imp = IMP.test(h.t) ? 1 : 0.3, act = ACT.test(h.t) ? 1 : 0.2, rec = i / N, nov = h.noise ? 0.1 : 0.7;
        const v = h.noise ? 0.25 * adj[i] : 0.75 * adj[i] + 0.077 * imp + 0.058 * act + 0.04 * rec + 0.04 * nov;
        return { v, rel: adj[i], imp, act, rec };
      });
      const keep = new Map(); let used = 0;
      if (mode === "rec") {
        for (let i = N - 1; i >= 0 && used + H[i].tok <= budget; i--) { keep.set(i, "kept"); used += H[i].tok; }
      } else if (mode === "kw") {
        [...H.keys()].filter((i) => raw[i] > 0).sort((a, b) => raw[b] - raw[a]).forEach((i) => { if (used + H[i].tok <= budget) { keep.set(i, "kept"); used += H[i].tok; } });
      } else {
        let lu = -1; for (let i = N - 1; i >= 0; i--) if (H[i].r === "user") { lu = i; break; }
        [lu, lu + 1].forEach((i) => { if (H[i] && (H[i].r === "user" || H[i].r === "assistant") && used + H[i].tok <= budget) { keep.set(i, "pin"); used += H[i].tok; } });
        [...H.keys()].filter((i) => !keep.has(i) && sc[i].v > 0.12).sort((a, b) => sc[b].v / Math.sqrt(H[b].tok) - sc[a].v / Math.sqrt(H[a].tok))
          .forEach((i) => { if (used + H[i].tok <= budget) { keep.set(i, "kept"); used += H[i].tok; } });
      }
      last = { sc, raw, keep };
      board.innerHTML = "";
      H.forEach((h, i) => {
        const st = keep.get(i), d = document.createElement("div");
        d.className = "tile" + (st === "pin" ? " pin" : st ? " kept" : "") + (Q[qi].need.includes(i) ? " now" : "");
        const s = mode === "kw" ? raw[i] / (Math.max(...raw) || 1) : mode === "rec" ? i / N : sc[i].v;
        d.innerHTML = `<div class="r"><span>${h.r} · ${h.tok}t</span><span class="sc">${st === "pin" ? "PIN" : s.toFixed(2)}</span></div><span class="t">${esc(h.t)}</span><span class="heat" style="width:${Math.round(Math.min(1, s) * 100)}%"></span>`;
        d.title = h.t; d.onclick = () => explain(i);
        board.appendChild(d);
      });
      const bc = $("#bcount"); if (bc) bc.textContent = `${keep.size} of ${N} sent`;
      const need = Q[qi].need, hit = need.filter((i) => keep.has(i)).length;
      $("#rTok").textContent = used.toLocaleString(); $("#rPct").textContent = Math.round(used / total * 100) + "%";
      $("#rPrev").textContent = keep.has(27) ? "kept ✓" : "dropped ✗"; $("#rPrev").style.color = !need.includes(27) ? "var(--text-3)" : keep.has(27) ? "var(--kept)" : "var(--hot)";
      $("#rHit").textContent = `${hit} of ${need.length}`; $("#rHit").style.color = hit === need.length ? "var(--kept)" : hit ? "var(--amber)" : "var(--hot)";
      $("#budV").textContent = budget.toLocaleString() + " tokens";
      $("#why").textContent = Q[qi].note;
    }
    function explain(i) {
      const { sc, raw, keep } = last, h = H[i], st = keep.get(i);
      const verdict = st === "pin" ? "PINNED: part of the latest exchange, always kept." : st ? "KEPT" : "DROPPED";
      const detail = mode === "kw" ? `keyword score ${raw[i].toFixed(2)}${raw[i] ? "" : " (no shared words, never retrieved)"}`
        : mode === "rec" ? "most recent: kept only if it fits, counting back from the newest"
        : `score ${sc[i].v.toFixed(2)} = relevance ${sc[i].rel.toFixed(2)}×0.75 + importance ${sc[i].imp}·0.077 + actionability ${sc[i].act}·0.058 + recency, novelty${h.noise ? " · log noise, down-weighted" : ""}`;
      $("#why").textContent = `#${i} ${h.r} · ${h.tok} tokens · ${verdict}. ${detail}.`;
    }
    const esc = (s) => s.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" }[c]));
    const qs = $("#qs");
    Q.forEach((q, i) => { const b = document.createElement("button"); b.textContent = q.q; b.onclick = () => { qi = i; $$("button", qs).forEach((x, k) => x.classList.toggle("on", k === i)); run(); }; qs.appendChild(b); });
    qs.firstChild.classList.add("on");
    $$("#mode button").forEach((b) => b.onclick = () => { mode = b.dataset.m; $$("#mode button").forEach((x) => x.classList.toggle("on", x === b)); run(); });
    $("#bud").addEventListener("input", (e) => { budget = +e.target.value; run(); });
    run();
  })();

  /* ---------- 06 savings calculator (same cost model as the docs) ---------- */
  (function calc() {
    const form = $("#calc"); if (!form) return;
    const usd = (n) => "$" + (n >= 1000 ? Math.round(n).toLocaleString() : n.toFixed(2));
    const cost = (tok, price, hit) => tok * price / 1e6 * (hit * 0.1 + (1 - hit) * 1.25);
    function run() {
      const v = (id) => +$("#" + id).value;
      const ctx = v("ctx"), ov = v("ov"), calls = v("calls"), budget = v("budget"), hitA = v("hitA") / 100, hitB = v("hitB") / 100, price = v("price") || 0;
      $("#ctxV").textContent = fmt(ctx) + " tokens"; $("#ovV").textContent = fmt(ov) + " tokens"; $("#callsV").textContent = calls.toLocaleString();
      $("#budgetV").textContent = fmt(budget) + " tokens"; $("#hitAV").textContent = Math.round(hitA * 100) + "%"; $("#hitBV").textContent = Math.round(hitB * 100) + "%";
      const perA = ov + ctx, perB = ov + Math.min(budget, ctx), tokA = perA * calls * 30, tokB = perB * calls * 30;
      const usdA = cost(perA, price, hitA) * calls * 30, usdB = cost(perB, price, hitB) * calls * 30;
      const ts = tokA ? 1 - tokB / tokA : 0, us = usdA ? 1 - usdB / usdA : 0, um = Math.max(usdA, usdB) || 1, tm = Math.max(tokA, tokB) || 1;
      $("#tA").style.width = tokA / tm * 100 + "%"; $("#tB").style.width = tokB / tm * 100 + "%";
      $("#uA").style.width = usdA / um * 100 + "%"; $("#uB").style.width = usdB / um * 100 + "%";
      $("#tAv").textContent = fmt(tokA); $("#tBv").textContent = fmt(tokB); $("#uAv").textContent = usd(usdA); $("#uBv").textContent = usd(usdB);
      $("#tokSave").textContent = Math.round(ts * 100) + "%";
      $("#usdSave").textContent = (us < 0 ? "−" : "") + Math.abs(Math.round(us * 100)) + "%";
      $("#usdMonth").textContent = usd(Math.max(0, usdA - usdB));
      $("#warn").hidden = us >= 0.05;
    }
    form.addEventListener("input", run); run();
  })();

  /* ---------- 07 terminal (output from a real session; paths shortened) ---------- */
  (function term() {
    const pre = $("#term"); if (!pre) return;
    const L = [
      ["c", "salience-agent status"],
      ["o", "Session   479e666b-8100-4efe-a013-44835b517ae5\nCalls     92 (main thread)\nContext   62.7k now · peak 265.6k · threshold 120.0k\nSent      14.15M context tokens in total (13.43M from cache, 717.4k cache writes)"],
      ["c", "salience-agent fresh \"add retries to the fulfilment call\""],
      ["o", "Wrote .salience/handoff.md\n  history 49.2k tokens -> handoff 16.2k (33%)\n  pinned  2 latest exchange(s), 2.3k\n  memory  80 of 284 history pieces, 13.5k · 8 edited file(s) listed\n\nStart the fresh session with:\n  claude \"Read @.salience/handoff.md first, then: add retries to the fulfilment call\""],
      ["c", "salience-agent savings"],
      ["h", "                    as run      fresh start\n  context tokens      14.15M        8.04M   +43% saved\n  total           $    13.61   $    11.99   +12% saved   (4 fresh starts)"],
      ["d", "Token savings are larger than dollar savings because cached history is already cheap."],
    ];
    let started = false;
    const run = async () => {
      if (started) return; started = true;
      const sleep = (ms) => new Promise((r) => setTimeout(r, reduce ? 0 : ms));
      let html = "";
      const caret = '<span class="caret"></span>';
      for (const [k, txt] of L) {
        if (k === "c") {
          html += '<span class="p">❯ </span>';
          for (let i = 1; i <= txt.length; i++) { pre.innerHTML = html + `<span class="c">${txt.slice(0, i)}</span>` + caret; await sleep(28); }
          html += `<span class="c">${txt}</span>\n`; await sleep(380);
        } else {
          html += `<span class="${k === "o" ? "" : k}">${txt.replace(/</g, "&lt;")}</span>\n\n`; pre.innerHTML = html + caret; await sleep(900);
        }
      }
      pre.innerHTML = html + '<span class="p">❯ </span>' + caret;
    };
    new IntersectionObserver(([e]) => e.isIntersecting && run(), { threshold: 0.3 }).observe(pre);
  })();
})();

/* chamber board view filter */
(() => { const v = document.getElementById("bview"), b = document.getElementById("board"); if (!v || !b) return;
  v.addEventListener("click", (e) => { const t = e.target.closest("button"); if (!t) return;
    v.querySelectorAll("button").forEach((x) => x.classList.toggle("on", x === t));
    b.dataset.view = t.dataset.v; }); })();
