"""Shared state + append-only audit log. Agents never call each other; they read and write here
through the orchestrator."""
import json
import os
import threading
from datetime import datetime, timezone


class State:
    def __init__(self, run_dir):
        self.run_dir = run_dir
        os.makedirs(run_dir, exist_ok=True)
        self.path = os.path.join(run_dir, "state.json")
        self.audit_path = os.path.join(run_dir, "audit.jsonl")
        self.data = {"repos": {}, "prs": [], "metrics": {}}
        self._lock = threading.RLock()
        if os.path.exists(self.path):
            with open(self.path) as f:
                self.data = json.load(f)

    def save(self):
        with self._lock:
            tmp = self.path + ".tmp"
            for _ in range(5):   # another worker may be mid-update of a nested dict
                try:
                    text = json.dumps(self.data, indent=2, default=str)
                    break
                except RuntimeError:
                    continue
            with open(tmp, "w") as f:
                f.write(text)
            os.replace(tmp, self.path)

    def repo(self, name):
        with self._lock:
            return self.data["repos"].setdefault(name, {})

    def audit(self, actor, action, **detail):
        rec = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "actor": actor,
               "action": action, **detail}
        with self._lock, open(self.audit_path, "a") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        print("  [%s] %s %s" % (actor, action, json.dumps(detail, default=str)[:220]))
        return rec
