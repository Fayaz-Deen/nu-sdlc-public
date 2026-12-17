#!/bin/sh
# Prints, and never runs, the commands that set up the nu-sdlc state service (protocol v1) on one
# machine: an agent user, the ownership and modes of a product repo's state folder, the socket and
# service folders, the sudo rules, the service config, and a launchd or systemd unit.
# Read every line before you run it. Nothing here is executed: the script only prints (it reads uname, id -un
# and the path of python3 to fill the text in).
#
#   OWNER=<state owner, default: you>  AGENT=<agent user, default: nu-agent>  REPO=<product repo>
#   sh scripts/state-service-setup.sh
#
# Docs: docs/platform/STATE-SERVICE-PROTOCOL.md, docs/audit-100-readiness/threat-model.md

OWNER="${OWNER:-$(id -un)}"
AGENT="${AGENT:-nu-agent}"
REPO="${REPO:-/path/to/product-repo}"
BASE="${BASE:-/usr/local/var/nu-sdlc}"      # service and socket folders (outside every repo)
PY="${PY:-$(command -v python3)}"
OS="$(uname -s)"

cat <<EOF
# ---------------------------------------------------------------------------------------------
# nu-sdlc state service setup ($OS). State owner: $OWNER. Agent user: $AGENT. Repo: $REPO
# Recommended: a dedicated state owner (e.g. nu-state) instead of your own account, so the service's
# rights are the state folder and nothing else of yours. Every command below needs sudo once.
# ---------------------------------------------------------------------------------------------

# 1. The agent user: hidden, no login shell, no password (only the owner's 'sudo -u' reaches it), no admin
#    rights and no sudo of its own. Its group, nu-agents, is the one that may reach the socket folder.
EOF
if [ "$OS" = "Darwin" ]; then
cat <<EOF
sudo dseditgroup -o create -r "nu-sdlc agents" nu-agents
AGENT_UID=\$(dscl . -list /Users UniqueID | awk '{u[\$2]=1} END {for (i=401; i<500; i++) if (!(i in u)) {print i; exit}}')
AGENT_GID=\$(dscl . -read /Groups/nu-agents PrimaryGroupID | awk '{print \$2}')
sudo dscl . -create /Users/$AGENT
sudo dscl . -create /Users/$AGENT UniqueID "\$AGENT_UID"
sudo dscl . -create /Users/$AGENT PrimaryGroupID "\$AGENT_GID"
sudo dscl . -create /Users/$AGENT UserShell /usr/bin/false
sudo dscl . -create /Users/$AGENT RealName "nu-sdlc agent"
sudo dscl . -create /Users/$AGENT NFSHomeDirectory /var/$AGENT
sudo dscl . -create /Users/$AGENT Password '*'
sudo dscl . -create /Users/$AGENT IsHidden 1
sudo mkdir -p /var/$AGENT && sudo chown $AGENT:nu-agents /var/$AGENT && sudo chmod 700 /var/$AGENT
EOF
else
cat <<EOF
sudo groupadd --system -f nu-agents
sudo useradd --system --shell /usr/sbin/nologin --gid nu-agents --create-home --home-dir /var/lib/$AGENT $AGENT
EOF
fi
cat <<EOF

# 2. The repo: the agent owns its files and .git; the repo folder itself is the owner's and sticky, so the
#    agent cannot rename or replace the owner's nu-sdlc/ inside it. Every folder above it must be writable
#    by no one but its owner or root ('nu-sdlc service check' says which one is not).
#    Only the nu-agents group may create entries in the repo folder (sticky, group-writable): never 1777.
#    Check REPO first: 'chown -R' on a wrong path changes the owner of everything under it.
sudo chown -R $AGENT "$REPO"
sudo chown $OWNER:nu-agents "$REPO" && sudo chmod 1775 "$REPO"
grep -qx 'nu-sdlc/' "$REPO/.git/info/exclude" || echo 'nu-sdlc/' | sudo -u $AGENT tee -a "$REPO/.git/info/exclude"
# the repo folder is the owner's (above), so git as the agent needs this one path trusted in the agent's own config
sudo -n -H -u $AGENT git config --global --add safe.directory "$REPO"

# 3. The state folder: the owner's, readable by the agent, writable by no one else. No symlinks inside.
sudo chown -R $OWNER "$REPO/nu-sdlc"
sudo chmod -R u+rwX,go+rX,go-w "$REPO/nu-sdlc"
# the agent must be able to traverse to the repo: e.g. chmod o+x on each folder above it, or an ACL

# 4. Service and socket folders (outside every repo). The socket folder decides who can connect;
#    the role map decides who is served.
sudo mkdir -p "$BASE/svc" "$BASE/sock"
sudo chown $OWNER "$BASE" "$BASE/svc" "$BASE/sock"
sudo chmod 755 "$BASE"; sudo chmod 700 "$BASE/svc"
sudo chgrp nu-agents "$BASE/sock"; sudo chmod 2750 "$BASE/sock"

# 5. The runner: the service (and the owner's own CLI in this repo) starts every program, git included,
#    as the agent. This rule lets $OWNER act as $AGENT, never the reverse. Edit with visudo:
sudo visudo -f /etc/sudoers.d/nu-sdlc
#    and put in it exactly this line:
#    $OWNER ALL=($AGENT) NOPASSWD: ALL
#    The agent gets NO sudo rule of its own.

# 6. The service config, the owner's, mode 600 (it holds the UID-to-role map; never in a repo).
sudo -u $OWNER mkdir -p ~$OWNER/.config/nu-sdlc
sudo -u $OWNER sh -c 'umask 077; cat > ~/.config/nu-sdlc/service.json' <<JSON
{"repo": "$REPO", "socket": "$BASE/sock/nu-sdlc.sock", "service_dir": "$BASE/svc",
 "roles": {"OWNER_UID": "owner", "AGENT_UID": "agent"},
 "runner": ["sudo", "-n", "-H", "-u", "$AGENT", "--"], "session_ttl_sec": 28800}
JSON
#    replace OWNER_UID with the output of 'id -u $OWNER' and AGENT_UID with that of 'id -u $AGENT'

# 7. Check, then start.
sudo -u $OWNER $PY -m nu_sdlc service check --config ~$OWNER/.config/nu-sdlc/service.json
sudo -u $OWNER $PY -m nu_sdlc service run --config ~$OWNER/.config/nu-sdlc/service.json   # by hand, foreground
EOF
if [ "$OS" = "Darwin" ]; then
cat <<EOF

# 7b. Or under launchd: /Library/LaunchDaemons/dev.nu-sdlc.state.plist (root:wheel 644), then
#     sudo launchctl bootstrap system /Library/LaunchDaemons/dev.nu-sdlc.state.plist
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>dev.nu-sdlc.state</string>
  <key>UserName</key><string>$OWNER</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>-I</string><string>-m</string><string>nu_sdlc</string>
    <string>service</string><string>run</string><string>--config</string><string>/Users/$OWNER/.config/nu-sdlc/service.json</string></array>
  <key>RunAtLoad</key><true/><key>KeepAlive</key><true/>
  <key>StandardErrorPath</key><string>$BASE/svc/service.log</string>
</dict></plist>
EOF
else
cat <<EOF

# 7b. Or under systemd: /etc/systemd/system/nu-sdlc-state.service, then
#     sudo systemctl daemon-reload && sudo systemctl enable --now nu-sdlc-state
[Unit]
Description=nu-sdlc state service
[Service]
User=$OWNER
ExecStart=$PY -I -m nu_sdlc service run --config /home/$OWNER/.config/nu-sdlc/service.json
Restart=on-failure
UMask=0022
NoNewPrivileges=false
[Install]
WantedBy=multi-user.target
EOF
fi
cat <<EOF

# 8. Each agent session: the launcher (running as $AGENT) opens a session and passes its file.
sudo -u $AGENT $PY -m nu_sdlc --root "$REPO" service open --runtime claude-code --story US-... --stage 10-implementation --out /tmp/nu-session.json
#    then starts the agent with NU_SDLC_SESSION_FILE=/tmp/nu-session.json. The owner revokes with:
$PY -m nu_sdlc --root "$REPO" service revoke s-...


# ---------------------------------------------------------------------------------------------
# The cross-user tests (the only ones that show the boundary). Run both commands as the state owner
# (the test user), from the root of this checkout. They need only steps 1 and 5 above.
# ---------------------------------------------------------------------------------------------

# 9. Preflight, read-only: one line per check (agent user, sudo -n, the agent's python 3.10+, the checkout
#    readable by the agent, the state folder), each 'ok' or the fix. Go on only when every line is ok.
$PY -m nu_sdlc service check --preflight --agent $AGENT --python $PY

# 10. The tests. $PY needs pytest; NU_SDLC_TEST_AGENT_PYTHON is a python 3.10+ the agent can run.
env -u CLAUDECODE -u NU_SDLC_ASSETS -u NU_SDLC_STATE \\
  NU_SDLC_TEST_AGENT_USER=$AGENT NU_SDLC_TEST_AGENT_PYTHON=$PY \\
  $PY -m pytest -q -rs nu_sdlc/tests/test_state_service_boundary.py \\
  nu_sdlc/tests/test_ledger_chain.py::test_hand_appended_event_with_forged_link_is_rejected

# Expected: the 20 boundary tests and the HB3 test pass and nothing is skipped. The last line reads
#   21 passed in <seconds>s
# Any 's' in the progress line or 'skipped' in the summary means the boundary was NOT shown: -rs prints
# why; fix what it (and the preflight) names and run again. A skip never counts as a pass.
EOF
