# One-off (stage 6): add the laptop's public key to the remote container's
# authorized_keys, logging in once with the password from .env. The password
# is read here and never printed. Run: uv run --with paramiko python <this>
import os
from pathlib import Path

import paramiko
from dotenv import dotenv_values

env = dotenv_values(".env")
pub_key = (
    Path(os.environ["USERPROFILE"], ".ssh", "remoteclaudecamera_ed25519.pub")
    .read_text(encoding="utf-8")
    .strip()
)

client = paramiko.SSHClient()
client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
client.connect(
    hostname=env["REMOTE_SSH_HOST"],
    port=int(env["REMOTE_SSH_PORT"]),
    username=env["REMOTE_SSH_USER"],
    password=env["REMOTE_SSH_PASSWORD"],
    look_for_keys=False,
    allow_agent=False,
    timeout=10,
)
# Append only if absent, so a rerun never duplicates the line.
command = (
    "mkdir -p ~/.ssh && chmod 700 ~/.ssh && touch ~/.ssh/authorized_keys"
    " && chmod 600 ~/.ssh/authorized_keys"
    f" && (grep -qxF '{pub_key}' ~/.ssh/authorized_keys"
    f" || echo '{pub_key}' >> ~/.ssh/authorized_keys)"
    " && grep -c remoteclaudecamera-laptop ~/.ssh/authorized_keys"
)
_, stdout, stderr = client.exec_command(command)
print("matching key lines:", stdout.read().decode().strip())
print("stderr:", stderr.read().decode().strip() or "(none)")
client.close()
