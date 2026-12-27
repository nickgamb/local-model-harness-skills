"""Write ask-first permission rules into ~/.config/opencode/opencode.json.

Run:  python scripts/make-permission-rules.py
then: opencode reload

Everything is allow or ask; nothing is forbidden outright, so the assistant is
not crippled, but it has to ask before shell commands outside a read-only
list and before touching credential folders, its own configuration or startup
files. Edit the lists in this file, not the JSON. The last matching rule wins.
Your existing opencode.json is saved next to it as opencode.json.bak first.
"""
import json, os, sys
H = os.path.expanduser("~").replace("\\", "/")            # the home folder, with forward slashes
P = H + "/.config/opencode/opencode.json"
cfg = json.load(open(P, encoding="utf-8"))
import shutil; shutil.copy2(P, P + ".bak")

# Ask before any tool reads or writes these. Substrings of a path, written with /.
SECRET = [
  ".ssh/", ".aws/", ".kube/", ".gnupg/", ".azure/", ".config/gcloud/", ".config/gh/",
  ".docker/config.json", ".netrc", "_netrc", ".npmrc", ".git-credentials", ".claude.json", ".claude/",
  ".config/opencode/opencode.json", ".config/opencode/service.json", ".local/state/opencode/service.json",
  "ProgramData/ssh/", "Library/Keychains/", ".password-store/", ".mozilla/", ".config/google-chrome/",
  "Library/Application Support/Google/Chrome/", "Library/Application Support/Firefox/",
  "AppData/Roaming/gcloud/", "AppData/Roaming/GitHub CLI/", "AppData/Roaming/Claude/", "AppData/Roaming/Slack/",
  "AppData/Roaming/Mozilla/", "AppData/Local/Google/Chrome/User Data/", "AppData/Local/Microsoft/Edge/User Data/",
  "AppData/Local/Microsoft/Credentials/", "AppData/Roaming/Microsoft/Credentials/", "AppData/Roaming/Microsoft/Protect/",
  "AppData/Local/Microsoft/Vault/", "AppData/Roaming/Microsoft/Vault/",
]
# Ask before writing: things that run at sign-in or in every shell.
NO_WRITE = ["Start Menu/Programs/Startup/", "Library/LaunchAgents/", ".config/autostart/", ".config/systemd/user/",
            ".bashrc", ".bash_profile", ".profile", ".zshrc", ".zprofile", ".zshenv", ".minttyrc",
            "Documents/WindowsPowerShell/", "Documents/PowerShell/"]

def rule(a, r, e): return {"action": a, "resource": r, "effect": e}
def both(s): return sorted({s, s.replace("/", "\\")})       # a path may be shown with either slash

scripts = []
bases = ["~", H] + (["/" + H[0].lower() + H[2:]] if H[1:2] == ":" else [])   # on Windows also the Git Bash form, /c/Users/...
for base in bases:
    for rel in ("recall/scripts/recall.py", "remember/scripts/memory.py", "documents/scripts/extract.py",
                "documents/scripts/make.py", "documents/scripts/edit.py", "documents/scripts/pdftool.py",
                "diagrams/scripts/diagram.py"):
        for py in ("python", "python3"):
            scripts.append(f"{py} {base}/.config/opencode/skills/{rel} *")
ALLOW = ["ls *", "ls", "pwd", "cd *", "cat *", "head *", "tail *", "wc *", "grep *", "date *", "date",
         "which *", "file *", "stat *", "du *", "df *", "sort *", "uniq *", "cut *", "tr *", "echo *",
         "git status *", "git status", "git log *", "git diff *", "git show *", "git rev-parse *", "git remote -v"] + scripts
permissions = [rule("shell", "*", "ask")] + [rule("shell", a, "allow") for a in ALLOW] + [
    rule("shell", "*>*", "ask"),                           # anything that redirects output to a file
    rule("shell", "*documents/scripts/*--force*", "ask"),  # creating a file is free; replacing one asks
    rule("shell", "*diagrams/scripts/*--force*", "ask"),
    rule("grep", "*", "ask"),                              # the grep tool ignores path rules; shell grep does not
]
for pat in both("*.config/opencode/*") + ["*.gitconfig"]:
    permissions.append(rule("edit", pat, "ask"))           # its own instructions, skills and scripts
# Sensitive places: always ask, whichever tool is used. Placed last so they win over the allow-list.
for s_ in SECRET:
    tail = "*" if s_.endswith("/") else ""
    for v in both(s_):
        permissions += [rule("read", f"*{v}{tail}", "ask"), rule("edit", f"*{v}{tail}", "ask"),
                        rule("shell", f"*{v.rstrip('/').rstrip(chr(92))}*", "ask")]
for s_ in NO_WRITE:
    tail = "*" if s_.endswith("/") else ""
    for v in both(s_):
        permissions.append(rule("edit", f"*{v}{tail}", "ask"))
cfg["permissions"] = permissions
cfg.pop("policies", None)
cfg.setdefault("agents", {})["explore"] = {"permissions": [rule("edit", "*", "deny")]}   # the read-only sub-agent
tmp = P + ".tmp"
with open(tmp, "w", encoding="utf-8", newline="\n") as f:
    json.dump(cfg, f, indent=2); f.write("\n")
os.replace(tmp, P)
print(f"wrote {len(permissions)} permission rules; effects: {sorted({r['effect'] for r in permissions})}")
