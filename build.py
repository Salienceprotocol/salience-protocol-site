"""Check the Salience Protocol site, and optionally refresh the analyser's engine.

  python build.py            # check only: private names, broken links, engine in step with the SDK
  python build.py --engine   # also copy the current SDK engine into demo/py/

The HTML pages are the source: edit index.html, docs.html, benchmarks.html and agent.html directly.
(The site used to be generated from ../SalienceWebsite; that is no longer done, because those pages
carried older claims.) Only demo/py/ is copied, from ../salience-management/ui/chat-analyzer/py.
"""
import hashlib
import json
import os
import re
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ENGINE = os.path.join(HERE, "..", "salience-management", "ui", "chat-analyzer", "py")
PAGES = ["index.html", "docs.html", "benchmarks.html", "agent.html", "privacy.html", "get-started.html", "chat.html", "token.html", "demo/index.html"]
# Private names must never appear on the public site. Extra words can be added with
# SALIENCE_PRIVATE_WORDS="word1,word2".
PRIVATE = [w for w in os.environ.get("SALIENCE_PRIVATE_WORDS", "").split(",") if w.strip()]
PERSONAL = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]|/Users/[a-z]|Githubtrae|[\w.+-]+@[\w-]+\.(com|net|org|io)\b", re.I)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


def engine_files():
    with open(os.path.join(ENGINE, "files.json"), encoding="utf-8") as f:
        return json.load(f)


def main():
    problems = []
    if "--engine" in sys.argv:
        dst = os.path.join(HERE, "demo", "py")
        for rel in engine_files() + ["files.json"]:
            os.makedirs(os.path.dirname(os.path.join(dst, rel)) or dst, exist_ok=True)
            shutil.copyfile(os.path.join(ENGINE, rel), os.path.join(dst, rel))
        print("demo/py refreshed from", os.path.normpath(ENGINE))

    # engine in step with the SDK
    if os.path.isdir(ENGINE):
        for rel in engine_files():
            a, b = os.path.join(ENGINE, rel), os.path.join(HERE, "demo", "py", rel)
            if not os.path.exists(b) or sha(a) != sha(b):
                problems.append(f"demo/py/{rel} differs from the SDK engine (run: python build.py --engine)")

    for page in PAGES:
        path = os.path.join(HERE, page)
        html = open(path, encoding="utf-8").read()
        for w in PRIVATE:
            if re.search(re.escape(w.strip()), html, re.I):
                problems.append(f"{page}: names a private word ({w.strip()})")
        m = PERSONAL.search(html)
        if m:
            problems.append(f"{page}: personal path or email ({m.group(0)})")
        # local links and assets must exist
        base = os.path.dirname(path)
        for ref in re.findall(r'(?:href|src)="([^"#?]+)(?:[?#][^"]*)?"', html):
            if re.match(r"(https?:|mailto:|data:|javascript:)", ref):
                continue
            if not os.path.exists(os.path.normpath(os.path.join(base, ref))):
                problems.append(f"{page}: broken link {ref}")

    if problems:
        print("\n".join(problems))
        sys.exit(1)
    gs = open(os.path.join(HERE, "get-started.html"), encoding="utf-8").read()
    if 'OWNER/salience-chat' in gs:
        print("warning: get-started.html still shows the install command with OWNER/salience-chat (set the GitHub repo when the release is out)")
    if 'aria-disabled="true"' in gs:
        print("warning: get-started.html still has placeholder Store/download links (set them when the release is out)")
    print(f"site OK: {len(PAGES)} pages checked, demo engine matches the SDK")


if __name__ == "__main__":
    main()
