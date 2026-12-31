# Working on RosFS

Read `RULES.md` and `docs/DESIGN.md` first. The rules win over the design, the design over the code.

## What you may change

- Any code. Not `RULES.md`, and no check may become weaker: both need a person's approval. If a rule looks wrong or impossible, say so with the shortest sequence of events that shows it, and stop there.
- `docs/DESIGN.md` changes in the same commit as the code that departs from it. If your change alters what another package relies on, say it in your report.

## Blood

- `tools/blood` runs the pinned compiler (0.0.26). Never use another, never install one into the home folder.
- Blood is young and unlike what you know. Before coding read `tools/blood guide language`, `ownership`, `effects`, `traps`, `style`, `testing`, and look things up with `tools/blood map --sig 'std.*word*'`. Blood's source at the pinned version helps too (`tools/blood-src` prints its folder).
- Known traps: `.to_u8()` and its like wrap silently. A trap ends the process and runs no `defer`. `Mutex` callbacks can't use services. `check` misses a few borrow errors that `build` finds.
- If the compiler is wrong, make the smallest example that shows it, note it in `docs/BLOOD.md`, and work around it.
- Finish with `tools/check` (planted bugs still fit, check, lint and tests), on a box.
- **Changed a core** (`tree`, `wire`, `server`, `client`)? Then also, before it lands: the planted bugs of what you touched (`tools/bugs WORD`), and the world's random runs against `main`, the same seeds on both sides, some hundred thousand of 100 steps and of 300 (`world failing`, `spec/world/main.blood`). No seed may fail that is clean on `main`, unless you can say why. A mend that brought removed files back once passed every other check; only those runs showed it. For `tree` also every case (`-k 'every triple'`, all seeds).
- A check that prints green must have run: look at the counts.

## Code

- Small and plain. A new concept, state or path must earn its place; deleting code is the best change. No feature that no rule or design section asks for.
- The cores (`tree`, `wire`, `server`, `client`) have `caps: []`: no clock, no lock, no I/O. Shells carry out actions and decide nothing.
- Comments say why, or state a fact the code can't show. Name the rule a line exists for: `// A2: written before the reply`.
- Never trap on input from a disk, a network, a bucket, Linux or a user: return an error. A trap is for our own broken assumption.
- Tests sit beside the code (`x_tests.blood`). A bug gets a failing check first, then the fix.

## Git

- `main` is the trunk. Work on a branch in a worktree of your own (`~/Projects/rosfs-wt/<name>`), in small commits that each build and pass. Rebase on `main`; no merge commits. Only the main agent lands on `main` and pushes to GitHub.
- Commit messages: what changed and why, in plain words. No robot signatures.

## Machines

- This Mac is small and shared: no job over 2 GB of memory or a few minutes here. Heavy checks and everything that mounts run on a Cubicle box of your own (`lab/box`, see `lab/README.md`). Pause or delete it when you are done.
- Never mount FUSE on this Mac or in Docker. On a box, never write to `/sys/fs/fuse/connections` of a mount that isn't yours.
- Benchmarks need a box to themselves.
- Cloud: only the bucket in `~/.config/rosfs/lab.env` and Cloudflare Workers whose name starts with `rosfs-`. Nothing else in those accounts is ours. Never print or commit a key.
