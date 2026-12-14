/* Hero: inference vs salience. Both cards see the same 30 signals.
   Inference processes every one with the same weight; salience scores them and keeps a few,
   a different few for each new request, and names the signal that decided it. */
{
  const cards = document.querySelectorAll('.hero2 .vcard');
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (cards.length === 2 && !still) {
    const [inf, sal] = cards;
    const A = [...inf.querySelectorAll('.dots i')], B = [...sal.querySelectorAll('.dots i')];
    const chips = [...sal.querySelectorAll('.chips li')];
    const infN = inf.querySelector('[data-inf-count]'), salN = sal.querySelector('[data-sal-count]');
    const COLS = 10, N = A.length;
    let round = 0;
    const pick = k => { const ids = [...Array(N).keys()]; for (let i = N - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [ids[i], ids[j]] = [ids[j], ids[i]]; } return new Set(ids.slice(0, k)); };
    function cycle() {
      const keep = pick(4 + (round % 3));                    // 4–6 signals matter for this request
      const chip = round % chips.length;
      chips.forEach((c, i) => c.classList.toggle('act', i === chip));
      B.forEach(d => d.classList.remove('on', 'keep'));
      infN.textContent = '0'; salN.textContent = '0';
      for (let c = 0; c < COLS; c++) {
        setTimeout(() => {
          for (let r = c; r < N; r += COLS) {
            A[r].classList.add('scan'); setTimeout(() => A[r].classList.remove('scan'), 380);
            B[r].classList.add('scan'); setTimeout(() => B[r].classList.remove('scan'), 380);
            if (keep.has(r)) B[r].classList.add('keep');
          }
          infN.textContent = String(Math.min(N, (c + 1) * (N / COLS)));
          salN.textContent = String([...keep].filter(i => i % COLS <= c).length);
        }, 120 + c * 110);
      }
      round++;
    }
    const io = new IntersectionObserver(es => es.forEach(e => {
      if (e.isIntersecting && !cycle.t) { cycle(); cycle.t = setInterval(cycle, 3400); }
      if (!e.isIntersecting && cycle.t) { clearInterval(cycle.t); cycle.t = 0; }
    }));
    io.observe(sal);
  }
}
