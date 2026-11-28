"""
تتبّع نقاط الضعف: يسجّل المواضيع التي تُخطئ فيها، ويوجّه المدرب لتكرار الأسئلة فيها.
التخزين في ملف JSON محلي (weak_points.json) بكتابة ذرّية آمنة.
"""
import json
import os
import re
import tempfile
from datetime import datetime, timezone

FILE = "weak_points.json"

# تعليمة تُضاف لبرومبت المدرب: يضع سطراً مخفياً في آخر الرد عند تقييم حل المتدرب
EVAL_INSTRUCTION = """
5. فقط عندما يرسل المتدرب حلاً لتقييمه، أضف في آخر ردك سطراً واحداً بهذه الصيغة الحرفية (بالإنجليزية، بدون شرح):
[[EVAL|topic=<الموضوع المحاسبي أو المالي المحدد مثل: Biological assets measurement أو Variance analysis>|result=correct أو wrong|mistake=<وصف الخطأ في جملة قصيرة، أو none>]]
لا تضف هذا السطر في أي حالة أخرى (أسئلة عامة، طلب شرح، طلب سؤال جديد).
"""

_EVAL_RE = re.compile(r"\[\[EVAL\|(.*?)\]\]", re.DOTALL)


def _load() -> dict:
    if not os.path.exists(FILE):
        return {}
    try:
        with open(FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return {}


def _save(data: dict) -> None:
    fd, tmp = tempfile.mkstemp(suffix=".json", dir=os.path.dirname(os.path.abspath(FILE)))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, FILE)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def _key(track: str, topic: str) -> str:
    return f"{track}::{topic.strip().lower()}"


def extract_eval(reply: str) -> tuple[str, dict | None]:
    """يفصل سطر التقييم المخفي عن الرد. يرجع (الرد النظيف، قاموس التقييم أو None)."""
    match = _EVAL_RE.search(reply)
    clean = _EVAL_RE.sub("", reply).rstrip()
    if not match:
        return clean, None

    fields = {}
    for part in match.group(1).split("|"):
        if "=" in part:
            k, v = part.split("=", 1)
            fields[k.strip().lower()] = v.strip()

    topic = fields.get("topic", "")
    result = fields.get("result", "").lower()
    if not topic or result not in ("correct", "wrong"):
        return clean, None
    mistake = fields.get("mistake", "")
    return clean, {
        "topic": topic,
        "correct": result == "correct",
        "mistake": "" if mistake.lower() == "none" else mistake,
    }


def record(track: str, topic: str, correct: bool, mistake: str = "") -> None:
    data = _load()
    key = _key(track, topic)
    entry = data.get(
        key,
        {"track": track, "topic": topic.strip(), "wrong": 0, "right": 0, "last_mistake": ""},
    )
    entry["right" if correct else "wrong"] += 1
    if not correct and mistake:
        entry["last_mistake"] = mistake
    entry["updated"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    data[key] = entry
    _save(data)


def top_weak(track: str, n: int = 3) -> list[dict]:
    """أضعف المواضيع: الأخطاء أكثر من الإجابات الصحيحة، الأسوأ أولاً."""
    items = [e for e in _load().values() if e.get("track") == track and e.get("wrong", 0) > e.get("right", 0)]
    items.sort(key=lambda e: (e["wrong"] - e["right"], e.get("updated", "")), reverse=True)
    return items[:n]


def prompt_hint(track: str) -> str:
    """نص يُضاف لبرومبت المدرب لتوجيه الأسئلة نحو نقاط الضعف المرتبطة بالدرس."""
    weak = top_weak(track)
    if not weak:
        return ""
    lines = [
        f"- {w['topic']} (أخطأ {w['wrong']} مرة، آخر خطأ: {w['last_mistake'] or 'غير محدد'})"
        for w in weak
    ]
    return (
        "\nنقاط ضعف المتدرب المسجلة سابقاً (أولوية عند اختيار الأسئلة):\n"
        + "\n".join(lines)
        + "\nعندما يطلب المتدرب سؤالاً أو اختباراً، اختر سؤالك من هذه النقاط إن كانت مرتبطة بالبطاقة الحالية.\n"
    )


def clear(track: str | None = None) -> None:
    if track is None:
        _save({})
        return
    data = _load()
    data = {k: v for k, v in data.items() if v.get("track") != track}
    _save(data)
    