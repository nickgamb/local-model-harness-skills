"""Keep OpenCode's model list in step with your local model servers.

Run:  python scripts/sync-models.py
then: opencode reload

OpenCode only offers models that are written in opencode.json. This asks each
server in SERVERS what it has and adds anything new. A server that is switched
off is left as it is, so its models stay selectable for when it comes back.
Entries already in the file are never changed, so limits set by hand are kept.
Use --prune to also drop models a running server no longer has. The default
model is not touched. No key is ever printed.

Edit SERVERS for your own machines first. If a server uses HTTPS with a
private certificate, set SYNC_MODELS_CA to the path of its authority file.
"""
import json, os, ssl, sys, urllib.request

P = os.path.expanduser("~/.config/opencode/opencode.json")
# id -> (label, address, default context for a model found there, key to send when none is stored)
SERVERS = {
    "ollama":   ("Ollama on this machine", "http://127.0.0.1:11434/v1", 32768, None),
    "lmstudio": ("LM Studio on this machine", "http://127.0.0.1:1234/v1", 32768, None),
    # "gpu-box": ("Ollama on my other machine", "http://192.168.0.50:11434/v1", 32768, None),
}
SKIP = ("embed", "rerank", "whisper", "tts")


def listed(base, key):
    req = urllib.request.Request(base + "/models", headers={"Authorization": "Bearer " + key} if key else {})
    ctx = None
    if base.startswith("https://") and os.environ.get("SYNC_MODELS_CA"):   # a private certificate: trust its authority file
        ctx = ssl.create_default_context(cafile=os.path.expanduser(os.environ["SYNC_MODELS_CA"]))
    with urllib.request.urlopen(req, timeout=5, context=ctx) as r:
        data = json.load(r)
    return sorted({m["id"] for m in data.get("data", []) if isinstance(m, dict) and m.get("id")})


def main():
    prune = "--prune" in sys.argv
    cfg = json.load(open(P, encoding="utf-8"))
    providers = cfg.setdefault("provider", {})
    changed = False
    for pid, (label, base, ctx, fallback_key) in SERVERS.items():
        prov = providers.get(pid)
        if prov is None:
            prov = providers[pid] = {"npm": "@ai-sdk/openai-compatible", "name": label, "options": {"baseURL": base}, "models": {}}
            if fallback_key:
                prov["options"]["apiKey"] = fallback_key
            changed = True
        models = prov.setdefault("models", {})
        try:
            ids = listed(prov["options"].get("baseURL", base), prov["options"].get("apiKey") or fallback_key)
        except Exception as e:
            reason = "needs a key it does not have" if "401" in str(e) or "403" in str(e) else "not answering"
            print(f"{pid:<10} {reason}; kept {len(models)} model(s) as they were")
            continue
        new = [i for i in ids if i not in models and not any(s in i.lower() for s in SKIP)]
        for i in new:
            models[i] = {"name": i, "limit": {"context": ctx, "output": 8192}}
        gone = [i for i in models if i not in ids]
        if prune:
            for i in gone:
                if cfg.get("model") == f"{pid}/{i}":
                    print(f"{pid:<10} kept {i}: it is the default model")
                    continue
                del models[i]
        changed = changed or bool(new) or (prune and bool(gone))
        line = f"{pid:<10} up, {len(ids)} model(s)"
        if new:
            line += "; added " + ", ".join(new) + f" (context set to {ctx:,}; raise it in opencode.json if the server allows more)"
        if gone:
            line += ("; removed " if prune else "; not on the server now (kept; --prune removes): ") + ", ".join(gone)
        print(line)
    if changed:
        tmp = P + ".tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            json.dump(cfg, f, indent=2); f.write("\n")
        os.replace(tmp, P)
        print("opencode.json updated. Run: opencode reload")
    else:
        print("nothing to change")


if __name__ == "__main__":
    main()
