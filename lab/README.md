# Test machines

Boxes are Cubicle VMs (Debian 12, Linux 6.12, x86-64). `lab/box` makes them; run it without arguments for its commands. They cost money while they run: `lab/box rm NAME` when done.

- **Every box is a fresh copy of one template.** `lab/provision.sh` builds that from nothing, so a result never depends on what an earlier run left behind. Changed the script? `lab/box template` builds a new one; new boxes use it.
- `lab/box sync` copies your worktree, `lab/box sh` runs commands there. Build there: `tools/blood build ...`.
- The template has: clang 16, OpenSSL, SQLite, Node 24, pnpm, fio, strace, JuiceFS, Redis, pjdfstest (`/opt/pjdfstest`), qemu (nested KVM works), and the Linux 6.12 source as `~/material/linux-6.12.tar`.
- The box kernel lacks dm-flakey and netem. A newer kernel in qemu has both.
- Benchmarks: one job per box, compare versions on the same box in turns; two runs of the same thing differ by 4 to 16 %.
- `lab/disk` measures `pkg/disk` (`tools/blood build diskbench.main --release`; with `cache` or `paced` only that part). `lab/disk/failed-sync.sh` checks it on a disk whose writes really fail: a loop device on a tmpfs that is full. Such a write must begin in a page the tmpfs has no room for yet; otherwise the loop device drops the rest of it without an error.
