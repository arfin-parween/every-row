#!/usr/bin/env python3
"""Walk every page of a paginated API and check that every row comes back exactly once.

  python pagewalk.py --url "http://127.0.0.1:{port}/orders?limit=50&offset={offset}" \\
      --serve "python app.py --port {port}" --setup "python seed.py" --ids "python ids.py" \\
      --between "python mutate.py {page}" [--items items] [--id id] [--trials 5]

Page styles, picked from the placeholder in --url:
  {offset}   offset = number of rows received so far
  {page}     page number, from --start-page (default 1)
  {cursor}   value of the --next field of the previous response (dot path, default "next_cursor");
             if that value is a URL or a path, it is requested as is. First request: --first-cursor ("").
A walk stops on an empty page, a page shorter than the first (offset/page styles, as clients do),
a missing/null next cursor, or --max-pages.

What it checks:
  1. A walk with no changes between pages: every row in --ids must come back exactly once.
     Rows skipped here are lost by the pagination itself (ties in the sort key, a wrong cursor).
  2. --trials walks with --between run after every page (new rows, deletions, edits: live traffic).
     Rows that exist before and after the walk ("stable rows") must come back exactly once.
     New or deleted rows may appear or not; any row seen twice is a duplicate.

--setup resets the data before each walk; --ids prints the ids currently in the data (JSON list, or one per
line). {trial} in --setup/--between is the trial number, {page} in --between the page just read.

Exit status: 0 if every walk returned every stable row exactly once, 1 if not, 2 on a setup problem.
"""
import argparse
import json
import os
import shlex
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def sh(cmd, **kw):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True, **kw)


def get_path(obj, path):
    for part in [p for p in path.split(".") if p]:
        if isinstance(obj, list):
            try:
                obj = obj[int(part)]
            except (ValueError, IndexError):
                return None
        elif isinstance(obj, dict):
            obj = obj.get(part)
        else:
            return None
    return obj


def read_ids(cmd):
    r = sh(cmd)
    if r.returncode != 0:
        raise SystemExit("--ids failed (exit %d):\n%s" % (r.returncode, (r.stderr or r.stdout)[-600:]))
    out = r.stdout.strip()
    try:
        data = json.loads(out)
        if isinstance(data, list):
            return [str(x) for x in data]
    except ValueError:
        pass
    return [l.strip() for l in out.splitlines() if l.strip()]


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def start_server(cmd, port):
    cmd = cmd.replace("{port}", str(port))
    kw = {"shell": True, "stdout": subprocess.DEVNULL, "stderr": subprocess.PIPE}
    if os.name != "nt":
        kw["start_new_session"] = True
    p = subprocess.Popen(cmd, **kw)
    end = time.time() + 20
    while time.time() < end:
        if p.poll() is not None:
            raise SystemExit("server exited:\n" + p.stderr.read().decode(errors="replace")[-800:])
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.5).close()
            return p
        except OSError:
            time.sleep(0.1)
    stop_server(p)
    raise SystemExit("server did not start listening on port %d" % port)


def stop_server(p):
    if p is None or p.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True)
    else:
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except OSError:
            pass
    try:
        p.wait(timeout=5)
    except subprocess.TimeoutExpired:
        p.kill()


class Walker:
    def __init__(self, a, port):
        self.a = a
        self.port = port
        u = a.url.replace("{port}", str(port))
        self.url = u
        self.style = "cursor" if "{cursor}" in u else "offset" if "{offset}" in u else "page" if "{page}" in u else None
        if not self.style:
            raise SystemExit("--url needs {offset}, {page} or {cursor}")
        self.headers = dict((h.split(":", 1)[0].strip(), h.split(":", 1)[1].strip()) for h in a.header)

    def fetch(self, url):
        req = urllib.request.Request(url, headers=self.headers)
        try:
            with urllib.request.urlopen(req, timeout=self.a.timeout) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            raise SystemExit("GET %s -> %d %s" % (url, e.code, e.read()[:300]))

    def walk(self, between=None, trial=0):
        """Returns (seen: {id: [pages]}, pages, rows)."""
        seen = {}
        offset, page, cursor = 0, self.a.start_page, self.a.first_cursor
        pages = rows = 0
        page_size = None
        while pages < self.a.max_pages:
            if self.style == "cursor" and cursor is not None and (str(cursor).startswith(("http://", "https://", "/"))):
                url = cursor if str(cursor).startswith("http") else \
                    urllib.parse.urljoin(self.url, str(cursor))
            else:
                url = (self.url.replace("{offset}", str(offset)).replace("{page}", str(page))
                       .replace("{cursor}", urllib.parse.quote(str(cursor or ""), safe="")))
            data = self.fetch(url)
            items = get_path(data, self.a.items) if self.a.items else data
            if not isinstance(items, list):
                raise SystemExit("no list at --items %r in the response of %s" % (self.a.items, url))
            pages += 1
            if not items:
                break
            for it in items:
                i = get_path(it, self.a.id) if isinstance(it, dict) else it
                seen.setdefault(str(i), []).append(pages)
            rows += len(items)
            if between:
                r = sh(between.replace("{page}", str(pages)).replace("{trial}", str(trial)))
                if r.returncode != 0:
                    raise SystemExit("--between failed (exit %d):\n%s" % (r.returncode, (r.stderr or r.stdout)[-600:]))
            if self.style in ("offset", "page"):
                # like a real client: a page shorter than the first one is the last
                if page_size is None:
                    page_size = len(items)
                elif len(items) < page_size:
                    break
                offset += len(items)
                page += 1
            else:
                cursor = get_path(data, self.a.next)
                if cursor in (None, "", False):
                    break
        return seen, pages, rows


def judge(seen, must):
    missing = [i for i in must if i not in seen]
    dups = {i: p for i, p in seen.items() if len(p) > 1}
    return missing, dups


def show_examples(missing, dups, describe):
    out = []
    for i in missing[:3]:
        out.append("missing: id %s%s" % (i, describe(i)))
    for i, p in list(dups.items())[:3]:
        out.append("twice:   id %s%s, on pages %s" % (i, describe(i), " and ".join(map(str, p))))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", required=True)
    ap.add_argument("--serve", help="command that starts the server ({port} = a free port)")
    ap.add_argument("--port", type=int, help="port of a server that's already running")
    ap.add_argument("--setup", help="command that resets the data ({trial})")
    ap.add_argument("--ids", required=True, help="command that prints every id currently in the data")
    ap.add_argument("--describe", help="command run with {id} to describe a row in the examples")
    ap.add_argument("--between", help="command run after each page ({page}, {trial}): new rows, deletions")
    ap.add_argument("--items", default="items", help="dot path to the list in the response ('' = the body)")
    ap.add_argument("--id", default="id", help="field that identifies a row (dot path)")
    ap.add_argument("--next", default="next_cursor", help="dot path to the next cursor (cursor style)")
    ap.add_argument("--first-cursor", default="")
    ap.add_argument("--start-page", type=int, default=1)
    ap.add_argument("--header", action="append", default=[])
    ap.add_argument("--trials", type=int, default=5)
    ap.add_argument("--max-pages", type=int, default=10000)
    ap.add_argument("--timeout", type=float, default=15)
    ap.add_argument("--json-out")
    a = ap.parse_args(argv)

    proc = None
    port = a.port or 0
    try:
        if a.serve:
            port = free_port()
            proc = start_server(a.serve, port)
        elif not a.port:
            m = __import__("re").search(r"://[^/:]+:(\d+)", a.url)
            port = int(m.group(1)) if m else 80
        w = Walker(a, port)

        def setup(trial):
            if a.setup:
                r = sh(a.setup.replace("{trial}", str(trial)))
                if r.returncode != 0:
                    raise SystemExit("--setup failed:\n" + (r.stderr or r.stdout)[-600:])

        def describe(i):
            if not a.describe:
                return ""
            r = sh(a.describe.replace("{id}", i))
            return " (%s)" % r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else ""

        print("Walking: GET %s  (%s pages)\n" % (a.url.replace("http://127.0.0.1:{port}", ""), w.style))
        results = {"baseline": None, "trials": []}
        bad = False

        setup(0)
        must = read_ids(a.ids)
        seen, pages, rows = w.walk()
        missing, dups = judge(seen, must)
        ok = not missing and not dups
        bad |= not ok
        print("Without changes between pages: %d pages, %s rows returned for %s rows in the data." % (
            pages, format(rows, ","), format(len(must), ",")))
        if ok:
            print("  every row exactly once. OK")
        else:
            print("  %d rows never returned, %d returned more than once. The pagination itself loses rows." % (
                len(missing), len(dups)))
            for line in show_examples(missing, dups, describe):
                print("  " + line)
        results["baseline"] = {"pages": pages, "rows": rows, "expected": len(must), "missing": missing,
                               "duplicates": dups}

        if a.between and a.trials:
            print("\nWith changes between pages (%s), %d walks:\n" % (a.between, a.trials))
            print("  walk  pages  rows seen  stable rows  missing  twice")
            worst = None
            nbad = 0
            for t in range(1, a.trials + 1):
                setup(t)
                before = set(read_ids(a.ids))
                seen, pages, rows = w.walk(a.between, t)
                after = set(read_ids(a.ids))
                stable = before & after
                missing, dups = judge(seen, sorted(stable, key=lambda x: (len(x), x)))
                tbad = bool(missing or dups)
                nbad += tbad
                print("  %4d  %5d  %9s  %11s  %7s  %5s%s" % (
                    t, pages, format(rows, ","), format(len(stable), ","), format(len(missing), ","),
                    format(len(dups), ","), "" if tbad else "   OK"))
                if tbad and (worst is None or len(missing) + len(dups) > len(worst[0]) + len(worst[1])):
                    worst = (missing, dups)
                results["trials"].append({"pages": pages, "rows": rows, "stable": len(stable),
                                          "missing": missing, "duplicates": dups})
            bad |= nbad > 0
            print()
            if nbad:
                print("Rows lost or repeated in %d of %d walks." % (nbad, a.trials))
                for line in show_examples(worst[0], worst[1], describe):
                    print("  " + line)
            else:
                print("Every stable row came back exactly once in all %d walks." % a.trials)
        print("\n" + ("BROKEN: a client walking these pages gets an incomplete or repeated list."
                      if bad else "OK: every walk returned every row exactly once."))
        if a.json_out:
            with open(a.json_out, "w") as f:
                json.dump(results, f, indent=1)
        return 1 if bad else 0
    except SystemExit as e:
        if isinstance(e.code, str):
            print(e.code)
            return 2
        raise
    finally:
        stop_server(proc)


if __name__ == "__main__":
    sys.exit(main())
