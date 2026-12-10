"""Keep one Quick Tunnel alive and publish its health-checked URL in Git."""

import json
import os
from pathlib import Path
from queue import Empty, Queue
import re
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import time
from urllib.error import URLError
from urllib.request import Request, urlopen


HOME_DIR = Path.home()
ORIGIN = "http://127.0.0.1:8787"
CHECKOUT = HOME_DIR / ".local/state/research-practice/route"
BINARY = HOME_DIR / ".local/bin/research-practice-cloudflared"
URL_PATTERN = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com\b")
ROUTE_FILE = "route.json"


def healthy(url):
    try:
        request = Request(url + "/api/health", headers={"Cache-Control": "no-cache"})
        with urlopen(request, timeout=8) as response:
            return response.status == 200 and json.loads(response.read(4096)).get("ok") is True
    except (OSError, ValueError, AttributeError, URLError):
        return False


def publish(base):
    body = json.dumps({"apiBase": base + "/api/"}, indent=2) + "\n"
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    env.pop("SSH_AUTH_SOCK", None)

    def git(*args, data=None):
        return subprocess.run(
            ["git", *args], cwd=CHECKOUT, env=env, check=True, timeout=40,
            input=data, stdout=subprocess.PIPE, text=True,
        ).stdout.strip()

    branch = git("symbolic-ref", "--short", "HEAD")
    ref = "refs/heads/" + branch
    git("fetch", "--quiet", "--no-tags", "origin", ref)
    parent = git("rev-parse", "FETCH_HEAD")
    # Build on the remote tip. Never stage a working-tree file or force-push.
    with TemporaryDirectory() as tmp:
        env["GIT_INDEX_FILE"] = str(Path(tmp) / "index")
        git("read-tree", parent)
        blob = git("hash-object", "-w", "--stdin", data=body)
        git("update-index", "--add", "--cacheinfo", "100644", blob, ROUTE_FILE)
        tree = git("write-tree")
    del env["GIT_INDEX_FILE"]
    if tree == git("rev-parse", parent + "^{tree}"):
        return
    commit = git("commit-tree", tree, "-p", parent, "-m", "Update research practice endpoint")
    git("push", "--quiet", "origin", commit + ":" + ref)


def announce(lines, addresses):
    announced = False
    for line in lines:
        if " ERR " in line or " WRN " in line:
            print(line.rstrip(), flush=True)
        if not announced:
            match = URL_PATTERN.search(line)
            if match:
                addresses.put(match.group())
                announced = True
    if not announced:
        addresses.put(None)


def supervise():
    child = subprocess.Popen(
        [str(BINARY), "tunnel", "--no-autoupdate", "--url", ORIGIN],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace",
    )
    addresses = Queue()
    Thread(target=announce, args=(child.stdout, addresses), daemon=True).start()
    try:
        try:
            base = addresses.get(timeout=75)
        except Empty:
            base = None
        if not base:
            raise RuntimeError("Cloudflared did not announce a Quick Tunnel address.")
        published = False
        failures = 0
        retry = 3
        while child.poll() is None:
            if not healthy(base):
                if healthy(ORIGIN):
                    failures += 1
                    # A brand-new hostname may hit a cached negative DNS answer.
                    if failures >= (8 if published else 90):
                        raise RuntimeError("The tunnel repeatedly failed its public health check.")
                else:
                    failures = 0
                time.sleep(8)
                continue
            failures = 0
            if not published:
                try:
                    publish(base)
                except (OSError, subprocess.SubprocessError) as exc:
                    print(f"Route publication failed ({exc}); retry in {retry}s.", flush=True)
                    time.sleep(retry)
                    retry = min(120, retry * 2)
                    continue
                print(f"Published healthy route {base}/api/", flush=True)
                published = True
            time.sleep(30)
        raise RuntimeError(f"Cloudflared exited with status {child.returncode}.")
    finally:
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


if __name__ == "__main__":
    supervise()
