# Contributing

Thanks for helping out! First-time contributors are welcome.

## Pick something to work on

- Look for issues labelled [`good first issue`](https://github.com/arfin-parween/every-row/issues?q=is%3Aopen+label%3A%22good+first+issue%22) or [`help wanted`](https://github.com/arfin-parween/every-row/issues?q=is%3Aopen+label%3A%22help+wanted%22). If there are none, open one with your idea or the bug you found.
- Comment on the issue before you start, so two people don't do the same work.
- For anything bigger than a small fix, wait for an answer before you write the code.

## Set up

You need Python 3.8 or newer. On Windows, use Git Bash for the commands below. If `python3` isn't found, use `python`, or the other way round. There's nothing to install. Fork the repo on GitHub, then:

```bash
git clone https://github.com/<your-username>/every-row
cd every-row
git switch -c my-change
```

## Check your change

The example has a broken version and a fixed one. Run the check on both, each time from the top folder of the repo.

The broken version:

```bash
cd examples/orders/before
python3 ../../../scripts/pagewalk.py --url "http://127.0.0.1:{port}/orders?limit=50&offset={offset}" \
  --serve "python3 app.py --port {port}" --setup "python3 ../seed.py ../orders.db" \
  --ids "python3 ../ids.py ../orders.db" --between "python3 ../mutate.py {page} {trial} ../orders.db"
```

You should see `BROKEN: a client walking these pages gets an incomplete or repeated list`.

The fixed version:

```bash
cd examples/orders/after
python3 ../../../scripts/pagewalk.py --url "http://127.0.0.1:{port}/orders?limit=50&cursor={cursor}" \
  --serve "python3 app.py --port {port}" --setup "python3 ../seed.py ../orders.db" \
  --ids "python3 ../ids.py ../orders.db" --between "python3 ../mutate.py {page} {trial} ../orders.db"
```

You should see `OK: every walk returned every row exactly once`.

Then run `git status` to confirm that only the files you meant to change have changed.

## Open a pull request

- Keep each PR to one fix or feature.
- Write `Fixes #<issue number>` in the description if it closes an issue.
- Say what you changed and paste the last lines of both checks.
- If you change an option or the output, update `SKILL.md` and `README.md` too.

## Guidelines

- Compare the ids that came back with the ids in the data. Counting rows hides one lost and one doubled row.
- The scripts use only what comes with Python. Please don't add dependencies.
- Keep it working on Windows, macOS and Linux.

## Where things are

| Path | What it is |
|---|---|
| `SKILL.md` | The instructions Claude follows |
| `scripts/pagewalk.py` | Walks through every page while the data changes |
| `references/` | Details Claude reads when it needs them |
| `examples/orders` | The demo from the README |
| `evals/` | Test cases for the skill itself |
