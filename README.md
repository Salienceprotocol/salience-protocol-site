# Salience Protocol website

Static site (no build tools, no dependencies). This folder matches the published site.

| Page | What |
|---|---|
| `index.html` | Landing: inference-vs-salience hero (animated cards, `assets/hero.js`), "What Salience does" with the context-window particle field, 3D story (`assets/story3d.js`), protocol pipeline, six factors, live chamber, proof, savings calculator, agent, products, road |
| `agent.html` | salience-agent quickstart (live on GitHub) |
| `docs.html` | Developer docs, formula 0.2.1 |
| `benchmarks.html` | Every result, including the misses; the pre-registered gate is not met yet |
| `chat.html` | Product page for Salience Chat v1.0 (the free Chrome extension): what it is, ways to use it, how it works, limits, FAQ |
| `get-started.html` | Install guide for the Salience Chat extension (extension, AI bridge, Claude Code or Codex CLI, sign-in). Set the Store and download links before publishing: `build.py` warns while they are placeholders |
| `privacy.html` | Privacy policy for the extension, bridge, website and analyser (the Chrome Web Store policy URL) |
| `demo/` | The in-browser chat analyser; `demo/py/` is the SDK engine run with Pyodide |

Edit the HTML pages directly. When the SDK engine changes, refresh the analyser's copy:

    python build.py --engine

`python build.py` on its own checks the site: no personal paths or emails, no broken local links, and the
analyser engine in step with `../salience-management`. Add private words to block with
`SALIENCE_PRIVATE_WORDS="word1,word2"`.

Run locally: `python -m http.server 8767`. Motion respects `prefers-reduced-motion`; canvases pause when off-screen.

Claims on the site follow the project's pre-registration: say "not met yet" until the vector-search comparison passes.
