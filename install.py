#!/usr/bin/env python3
"""Install this kit into OpenCode's config folder (~/.config/opencode).

    python install.py                      everything: skills, identity prompt, global instructions
    python install.py --skills research documents
                                           only the named skills
    python install.py --contested          only the contested-topics instruction and the research skill
    python install.py --list               show what is in the kit

Nothing is overwritten without a copy being kept: an existing file is first
saved next to itself with the ending .bak-YYYYMMDD-HHMMSS. Needs Python 3.8+
and nothing else. Works on Windows, macOS and Linux.
"""
import argparse, datetime, os, shutil, sys

HERE = os.path.dirname(os.path.abspath(__file__))
STAMP = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
SKILLS = sorted(d for d in os.listdir(os.path.join(HERE, "skills")) if os.path.isdir(os.path.join(HERE, "skills", d)))
HEADING = "## Contested and politically sensitive topics"


def keep_copy(path):
    if os.path.exists(path):
        copy = f"{path}.bak-{STAMP}"
        (shutil.copytree if os.path.isdir(path) else shutil.copy2)(path, copy)
        return copy


def put_file(src, dst):
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    copy = keep_copy(dst)
    shutil.copy2(src, dst)
    print(f"  wrote {dst}" + (f"  (your earlier file is kept as {os.path.basename(copy)})" if copy else ""))


def put_skill(name, dest):
    src, dst = os.path.join(HERE, "skills", name), os.path.join(dest, "skills", name)
    copy = keep_copy(dst)
    if copy:
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))
    print(f"  skill {name:<13} -> {dst}" + (f"  (earlier version kept as {os.path.basename(copy)})" if copy else ""))


def use_python3(dest):
    """Where this machine has python3 but no `python`, say python3 in the installed instructions."""
    if shutil.which("python") or not shutil.which("python3"):
        return
    import re
    changed = 0
    for folder, _, names in os.walk(dest):
        if ".bak-" in folder:
            continue
        for n in names:
            if n.endswith(".md") and ".bak-" not in n:
                p = os.path.join(folder, n)
                text = open(p, encoding="utf-8").read()
                new = re.sub(r"\bpython (?=~/\.config/opencode/)", "python3 ", text)
                if new != text:
                    with open(p, "w", encoding="utf-8", newline="\n") as f:
                        f.write(new)
                    changed += 1
    if changed:
        print(f"  this machine has python3 and no `python`: the commands in {changed} instruction files now say python3")


def add_contested(dest):
    """Append the contested-topics section to AGENTS.md, or create the file with it."""
    path = os.path.join(dest, "AGENTS.md")
    section = open(os.path.join(HERE, "standalone", "contested-topics.md"), encoding="utf-8").read().strip() + "\n"
    if os.path.exists(path):
        text = open(path, encoding="utf-8").read()
        if HEADING in text:
            print(f"  {path} already has the contested-topics section; left as it is")
            return
        copy = keep_copy(path)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(text.rstrip("\n") + "\n\n" + section)
        print(f"  added the contested-topics section to {path}  (earlier file kept as {os.path.basename(copy)})")
    else:
        os.makedirs(dest, exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("# Global instructions\n\n" + section)
        print(f"  created {path} with the contested-topics section")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--skills", nargs="+", metavar="NAME", help="install only these skills: " + ", ".join(SKILLS))
    ap.add_argument("--contested", action="store_true", help="install only the contested-topics instruction and the research skill")
    ap.add_argument("--list", action="store_true", help="list what the kit contains and exit")
    ap.add_argument("--dest", default=os.path.join(os.path.expanduser("~"), ".config", "opencode"),
                    help="OpenCode config folder (default: ~/.config/opencode)")
    a = ap.parse_args()
    dest = os.path.abspath(os.path.expanduser(a.dest))

    if a.list:
        print("skills: " + ", ".join(SKILLS))
        print("also:   prompts/main.md (identity prompt), AGENTS.md (global instructions),")
        print("        standalone/contested-topics.md, config/opencode.example.json, scripts/")
        return
    if a.skills:
        unknown = [s for s in a.skills if s not in SKILLS]
        if unknown:
            sys.exit(f"No such skill: {', '.join(unknown)}. The kit has: {', '.join(SKILLS)}")

    print(f"Installing into {dest}")
    if a.contested:
        add_contested(dest)
        put_skill("research", dest)
        use_python3(dest)
        print("\nDone. Start a new OpenCode session; the instruction applies from the next session on.")
        return
    if a.skills:
        for s in a.skills:
            put_skill(s, dest)
        use_python3(dest)
        print("\nDone. Start a new OpenCode session to pick the skills up.")
        return

    for s in SKILLS:
        put_skill(s, dest)
    put_file(os.path.join(HERE, "prompts", "main.md"), os.path.join(dest, "prompts", "main.md"))
    agents = os.path.join(dest, "AGENTS.md")
    if os.path.exists(agents):
        put_file(os.path.join(HERE, "AGENTS.md"), os.path.join(dest, "AGENTS.kit.md"))
        print("  You already have an AGENTS.md, so the kit's version was written beside it as AGENTS.kit.md.")
        print("  Copy the sections you want across, or run: python install.py --contested")
    else:
        put_file(os.path.join(HERE, "AGENTS.md"), agents)
    use_python3(dest)
    for d in ("notes", "memories"):
        os.makedirs(os.path.join(os.path.expanduser("~"), d), exist_ok=True)
    print("""
Done. Three things left for you:
  1. Open AGENTS.md in that folder and fill in the three [EDIT ME] blocks.
  2. Make OpenCode use the identity prompt: copy the "agents" and "default_agent"
     entries from config/opencode.example.json into your opencode.json.
  3. Optional, ask-first guardrails:  python scripts/make-permission-rules.py
Then run `opencode reload`, or restart OpenCode, and start a new session.""")


if __name__ == "__main__":
    main()
