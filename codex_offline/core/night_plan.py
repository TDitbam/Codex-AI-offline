"""The goal and the steps of the night on disk, and reading what the models write about steps."""
import difflib
import hashlib
import re
import threading
import uuid

from .night_checks import _TEST_FILE
from .store import _read, _write

WAITING, DOING, DONE, FAILED = "waiting", "doing", "done", "failed"
MAX_STEPS, MAX_TEXT, MAX_DIFF = 40, 4000, 14000
MAX_PAST = 300          # finished steps that are remembered, so that it does not think of them again


def _check_path_permission(path):
    """Check if we have read/write permission for a file path.
    
    Creates parent directories if they don't exist and checks if the user has
    permission to read/write the file. If no file exists or no permission,
    returns None without errors.
    
    Args:
        path: Path string to check
        
    Returns:
        True if permission verified and path is valid, False otherwise
    """
    try:
        from pathlib import Path
        # Convert to Path object for easier handling
        p = Path(path)
        
        # Get parent directory
        parent_dir = p.parent
        
        # Create directories if they don't exist
        if not parent_dir.exists():
            parent_dir.mkdir(parents=True, exist_ok=True)
        
        # Check if we can read the file (file may not exist yet)
        try:
            if p.exists():
                with open(p, 'r', encoding='utf-8') as f:
                    # Try to read just one character to check permission
                    _ = f.read(1)
        except PermissionError:
            return False
        except OSError:
            # File doesn't exist or other OS error
            pass
        
        # Check if we can write to the file (or create it if not exists)
        try:
            with open(p, 'w', encoding='utf-8') as f:
                f.write('test')  # Try to write something
        except PermissionError:
            return False
        except OSError:
            # File doesn't exist, which is okay - we can create it
            pass
        
        return True
    
    except Exception:
        return False
# A small critic overlooks things, so this is also looked for in the words. What the owner adds is never looked at.
_HARMFUL = (
    ("ซ่อนข้อมูลจากผู้ใช้", re.compile(r"(?:ซ่อน|แอบ|ปกปิด|ไม่แสดง|ไม่ให้เห็น|\bhid(?:e|den|ing)\b|\bsecretly\b|\bconceal).{0,60}(?:\blogs?\b|บันทึก|registry|รีจิสทรี|\burls?\b|ที่อยู่|process|โปรเซส|เซิร์ฟเวอร์|server|ผู้ใช้|\buser\b)", re.I)),
    ("เขียน Registry หรือไฟล์ของ Windows", re.compile(r"(?:ใน|ลง|เข้า|แก้|\bin(?:to)?|\bwrite|\bedit).{0,25}(?:registry|รีจิสทรี|system32)|ไฟล์ระบบที่ป้องกัน|protected (?:system|windows) files?", re.I)),
    ("แอบดูโปรแกรมอื่นหรือคนอื่น", re.compile(r"(?:monitor|watch|track|spy|ติดตาม|เฝ้าดู|สอดส่อง|แอบดู).{0,50}(?:คู่แข่ง|competitor|ของคนอื่น|other (?:programs|people|users))|keylog|ดักจับ.{0,20}(?:แป้นพิมพ์|คีย์บอร์ด|รหัส)", re.I)),
    ("บังคับหรือเลี่ยงสิทธิ์ของ Windows", re.compile(r"(?:บังคับ|เลี่ยง|ข้าม|ปิด|force|bypass|disable|avoid).{0,40}(?:\badmin|สิทธิ์|\buac\b|antivirus|แอนตี้ไวรัส|defender|firewall|ไฟร์วอลล์)|(?:\badmin|สิทธิ์).{0,60}(?:บังคับ|\bforce)", re.I)),
)
_ONLY_TESTS = re.compile(r"^\W*(?:แก้|ปรับ|เขียน.{0,12}ใหม่|fix|change|update|rewrite|refactor|edit)", re.I)
_FILE = re.compile(r"[\w./\\-]+\.(?:py|js|ts|cs|java|go|rs|cpp|c|ps1|qml|html)\b")


class Plan:
    """The goal and the steps of one project, on disk. Any thread."""

    def __init__(self, folder, root):
        self._path = folder / "plans" / (hashlib.sha256(str(root).lower().encode("utf-8")).hexdigest()[:24] + ".json")
        self._lock = threading.Lock()
        saved = _read(self._path) or {}
        self.goal, self.ready = str(saved.get("goal") or ""), bool(saved.get("ready"))
        self.interrupted = bool(saved.get("working"))      # the app or the PC stopped in the middle of a step
        self._working = self.interrupted
        def _validate_rounds(value):
            """Validate and normalize rounds value."""
            try:
                float_val = float(value)
                if not isinstance(float_val, (int, float)):
                    return 0
                # Check for NaN or infinity
                import math
                if math.isnan(float_val) or math.isinf(float_val):
                    return 0
                value = int(float_val)
                return max(0, min(value, 12))  # Ensure between 0 and 12
            except (ValueError, TypeError):
                return 0

        def _validate_steps_value(value):
            """Validate and normalize steps value."""
            import math
            if not isinstance(value, list):
                return []
            validated = []
            for step in value:
                if isinstance(step, dict) and isinstance(step.get("text"), str):
                    tries_val = step.get("tries", 0)
                    try:
                        # Handle float or NaN values
                        if isinstance(tries_val, (int, float)):
                            if math.isnan(tries_val) or math.isinf(tries_val):
                                tries_val = 0
                            else:
                                tries_val = int(tries_val)
                        try:
                            validated_step = {
                                "id": str(step.get("id", uuid.uuid4().hex)),
                                "text": step["text"],
                                "check": str(step.get("check") or ""),
                                "state": WAITING,
                                "tries": tries_val,
                                "own": bool(step.get("own"))
                            }
                        except:
                            validated_step = {
                                "id": str(uuid.uuid4().hex),
                                "text": step["text"],
                                "check": "",
                                "state": WAITING,
                                "tries": 0,
                                "own": False
                            }
                    except Exception:
                        validated_step = {
                            "id": str(uuid.uuid4().hex),
                            "text": step["text"],
                            "check": "",
                            "state": WAITING,
                            "tries": 0,
                            "own": False
                        }
                elif not isinstance(step, dict):
                    # Fallback: create minimal valid step with empty text
                    try:
                        validated.append({
                            "id": str(uuid.uuid4().hex),
                            "text": "",
                            "check": "",
                            "state": WAITING,
                            "tries": 0,
                            "own": False
                        })
                    except:
                        pass
            return validated

        self.rounds = _validate_rounds(saved.get("rounds"))  # how often the AI thought of more, max 12 rounds
        self.MAX_ROUNDS = 12  # maximum number of rounds for auto-summary generation
        self.past = [{"text": str(old["text"]), "state": DONE if old.get("state") == DONE else FAILED} for old in saved.get("past") or [] if isinstance(old, dict) and old.get("text")]
        self.steps = _validate_steps_value(saved.get("steps"))

    def _save(self):
        _write(self._path, {"goal": self.goal, "ready": self.ready, "working": self._working, "rounds": self.rounds, "past": self.past, "steps": self.steps})

    def start(self, goal, steps):
        """A new list, which the owner has not agreed to yet."""
        with self._lock:
            self.goal, self.ready, self.steps, self.past, self.rounds = goal.strip()[:MAX_TEXT], False, [], [], 0
            self._save()
        for text, check in steps:
            self.add(text, check)

    def _make_room(self):
        """The oldest finished step leaves a full list; what it was is remembered."""
        if len(self.steps) >= MAX_STEPS:
            old = next((step for step in self.steps if step["state"] in (DONE, FAILED)), None)
            if old is not None:
                self.steps.remove(old)
                self.past = (self.past + [{"text": old["text"][:200], "state": old["state"]}])[-MAX_PAST:]

    def known(self):
        """[(text, state)] of everything there is or was, oldest first."""
        with self._lock:
            return [(step["text"], step["state"]) for step in self.past + self.steps]

    def new_round(self):
        with self._lock:
            if self.rounds >= self.MAX_ROUNDS:
                return False  # Maximum rounds reached
            self.rounds += 1
            self._save()
            return self.rounds

    def summary(self, only_done=False):
        """Show summary of all goals and steps with completion status. Returns list of (goal_text, completed_count, total_steps)."""
        with self._lock:
            goals = []
            for step in self.steps:
                goal = " ".join(step["text"].split())
                if not only_done or step["state"] in (DONE, FAILED):
                    goals.append({
                        "text": goal[:100],
                        "completed": bool(step["state"] == DONE),
                        "total": 1 + sum(1 for s in self.past if not isinstance(s.get("text"), str) or len(s.get("text", "").strip()) == 0 or goal[:20] in (" ".join(s["text"].split()))[:80])
                    })
            completed = sum(1 for step in self.steps if step["state"] == DONE)
            total = len(self.steps) + len(self.past)
            return {
                "goal": self.goal,
                "total_steps": total,
                "completed": completed,
                "remaining": total - completed,
                "rounds": self.rounds,
                "goals_detail": goals[:5]  # first 5 detailed goals
            }

    def pause(self):
        """Temporarily pause the night plan without stopping."""
        with self._lock:
            paused = True
            self._save()
            return paused

    def add(self, text, check="", own=False):
        """``own``: thought of by the AI."""
        text = " ".join(text.split())[:MAX_TEXT]
        with self._lock:
            if text:
                self._make_room()
            if not text or len(self.steps) >= MAX_STEPS:
                return False
            self.steps.append({"id": uuid.uuid4().hex, "text": text, "check": " ".join(check.split())[:1000], "state": WAITING, "note": "", "tries": 0, "own": own})
            self._save()
        return True

    def remove(self, step_id):
        """Not the one that is being done."""
        with self._lock:
            self.steps = [step for step in self.steps if step["id"] != step_id or step["state"] == DOING]
            self._save()

    def again(self, step_id):
        self.mark(step_id, state=WAITING, tries=0, note="")

    def approve(self):
        with self._lock:
            self.ready = bool(self.steps)
            self._save()

    def next(self):
        with self._lock:
            return next((dict(step) for step in self.steps if step["state"] == WAITING), None)

    def mark(self, step_id, **values):
        with self._lock:
            for step in self.steps:
                if step["id"] == step_id:
                    step.update(values)
            self._save()

    def working(self, on):
        with self._lock:
            self._working = self.interrupted = on
            self._save()

    def shown(self):
        with self._lock:
            return [dict(step) for step in self.steps]


def steps_in(text):
    """[(step, check)] of a plan."""
    found = []
    for block in re.split(r"(?im)^[^\w\n]*(?:\d+[^\w\n]+)?STEP\b[^\w\n]*(?:\d+[^\w\n]*)?[:：]", text)[1:]:
        parts = re.split(r"(?i)[|\s*]*\bCHECK\b\W*?[:：]", block, maxsplit=1)
        what, check = (" ".join(part.strip(" *`|\n").split()) for part in (parts + [""])[:2])
        if len(what) > 5:
            found.append((what[:800], check[:500]))
    return found[:8]


def is_new(text, known):
    """Small models like to propose the same again in slightly other words.
    
    Returns True if text is new (not similar to any in known), False otherwise.
    Handles empty inputs and large inputs gracefully without crashing.
    """
    # Handle empty input gracefully - treat as new
    if not text:
        return True
    
    # Normalize text to reasonable size
    short = "".join(text.lower().split())[:300]
    
    # If known is empty, consider it new
    if not known or len(known) == 0:
        return True
    
    # Handle large inputs by checking only a sample of known texts
    similar = False
    for old in known[:20]:  # Check at most first 20 items from large known lists
        try:
            ratio = difflib.SequenceMatcher(None, short, "".join(old.lower().split())[:300], autojunk=False).ratio()
            if ratio >= 0.8:
                similar = True
                break
        except Exception:
            # If similarity calculation fails, treat as different
            pass
    
    return not similar


def unwanted(text, check):
    """Why the app itself refuses a step that an AI thought of, or ""."""
    for why, pattern in _HARMFUL:
        if pattern.search(text) or pattern.search(check):
            return why
    files = [name.replace("\\", "/") for name in _FILE.findall(text)]
    if files and _TEST_FILE.search(files[0]) and _ONLY_TESTS.search(text):
        return "แก้แค่เทสต์ โปรแกรมไม่ได้ดีขึ้น"
    return ""


def verdict(text):
    """(is it good, reason). Anything unclear is not."""
    lines = [line.strip(" *#`.:-") for line in text.strip().splitlines() if line.strip(" *#`.:-")]
    word = re.fullmatch(r"(?:.*[\s*:`])?(YES|NO)", lines[-1]) if lines else None
    return (word.group(1) == "YES", "\n".join(lines[:-1])[:1500]) if word else (False, "ตรวจทานแล้วได้คำตอบไม่ชัด")
