#!/bin/bash
# ARACHNE-HACK fleet node bootstrap (Ubuntu 24.04, us-east-2)
# Installs: aws cli, python3 + pycryptodome, tmux
# Clones the repo and runs per-lane entrypoints from fleet/run_lane.sh
set -euo pipefail
exec > >(tee /var/log/arachne-bootstrap.log) 2>&1

apt-get update -y
apt-get install -y python3-pip python3-venv tmux unzip curl

# AWS CLI v2
curl -fsSL "https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip" -o /tmp/awscliv2.zip
unzip -q /tmp/awscliv2.zip -d /tmp
/tmp/aws/install

# Repo + venv
mkdir -p /opt/arachne && cd /opt/arachne
if [ ! -d arachne ]; then
  git clone --depth 1 -b arachne-hack-pilot https://github.com/speridlabs/arachne.git || true
fi
cd arachne/arachne-hack-pilot 2>/dev/null || cd /opt/arachne/arachne

python3 -m venv .venv-arachne
.venv-arachne/bin/pip install --quiet pycryptodome boto3 requests

echo "bootstrap done $(date -u)"
