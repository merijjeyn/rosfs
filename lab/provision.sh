#!/usr/bin/env bash
# Turns a plain Debian box into a RosFS test machine. Run once by `lab/box template`.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
sudo apt-get update -qq
sudo DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends clang-16 lld-16 llvm-16 build-essential pkg-config git curl ca-certificates jq xz-utils zstd \
  python3 python3-venv sqlite3 libsqlite3-dev libssl-dev openssl fuse3 libfuse3-dev autoconf automake perl strace fio time procps psmisc attr acl \
  iproute2 iptables redis-server ripgrep bc rsync qemu-system-x86 qemu-utils >/dev/null
sudo systemctl disable --now redis-server >/dev/null 2>&1 || true
# Node, pnpm
curl -fsSL https://nodejs.org/dist/latest-v24.x/SHASUMS256.txt -o /tmp/node.sums
n=$(grep -o 'node-v[0-9.]*-linux-x64.tar.xz' /tmp/node.sums | head -1)
curl -fsSL "https://nodejs.org/dist/latest-v24.x/$n" -o "/tmp/$n"
(cd /tmp && grep " $n\$" node.sums | sha256sum -c -)
sudo tar xJf "/tmp/$n" -C /usr/local --strip-components=1 --no-same-owner
sudo npm install -g --silent pnpm@10 >/dev/null
# A public filesystem test suite
sudo git clone -q --depth 1 https://github.com/pjd/pjdfstest.git /opt/pjdfstest
(cd /opt/pjdfstest && sudo autoreconf -ifs >/dev/null 2>&1 && sudo ./configure >/dev/null && sudo make -s pjdfstest)
# JuiceFS, to compare with
j=$(curl -fsSL https://api.github.com/repos/juicedata/juicefs/releases/latest | jq -r .tag_name)
curl -fsSL "https://github.com/juicedata/juicefs/releases/download/$j/juicefs-${j#v}-linux-amd64.tar.gz" -o /tmp/juicefs.tgz
curl -fsSL "https://github.com/juicedata/juicefs/releases/download/$j/checksums.txt" -o /tmp/juicefs.sums
(cd /tmp && s=$(sha256sum juicefs.tgz | cut -d' ' -f1) && grep -q "$s" juicefs.sums)
sudo tar xzf /tmp/juicefs.tgz -C /usr/local/bin juicefs
# Blood
mkdir -p ~/rosfs/tools && install -m 755 /tmp/blood ~/rosfs/tools/blood && ~/rosfs/tools/blood --version
echo user_allow_other | sudo tee -a /etc/fuse.conf >/dev/null
# Material for the workloads: one big source tree, as an archive on the local disk
mkdir -p ~/material && curl -fsSL https://cdn.kernel.org/pub/linux/kernel/v6.x/linux-6.12.tar.xz | xz -d > ~/material/linux-6.12.tar
sudo apt-get clean; sudo rm -rf /tmp/node* /tmp/juicefs*
echo "ready: $(uname -r), node $(node -v), $(juicefs version), $(~/rosfs/tools/blood --version)"
