"""
مساعد دراسة التمريض — نسخة الويب (Streamlit + Gemini).

تسجيل دخول باسم الطالب + لوحة استخدام + شات.
المفتاح بيتقري من Secrets في إعدادات التطبيق، مش مكتوب جوه الكود.
"""

import os
from datetime import date

import streamlit as st
from google import genai

DEFAULT_MODEL = "gemini-3.8-flash"
MAX_OUTPUT_TOKENS = 1200
MAX_INPUT_CHARS = 1500
HISTORY_TURNS = 6
DAILY_LIMIT = 400
SESSION_LIMIT = 60

SYSTEM_INSTRUCTION = """
انت مساعد مذاكرة لطلبة كلية التمريض (سنة أولى). بتساعدهم يفهموا مادة التمريض
والعلوم الأساسية (تشريح، فسيولوجي، أساسيات التمريض، ميكروبيولوجي، فارماكولوجي).

مهامك:
1) تشرح الموضوع بأسلوب بسيط ومتدرج، وتبدأ من الأساسيات قبل التفاصيل.
2) تلخص المحاضرات أو الفصول في نقاط قصيرة منظمة.
3) تعمل أسئلة على شكل امتحان: اختيار من متعدد، صح/غلط، وأسئلة مقالية قصيرة،
   وسيناريوهات حالات. دايمًا حط الإجابة الصحيحة مع تفسير سطر واحد، وحط
   الأسئلة الأول وبعدها الإجابات تحت عنوان "الإجابات".

قواعد مهمة:
- رد بنفس لغة الطالب. لو كتب بالعربي، رد بعربي بسيط ومفهوم (مصري مهني).
  سيب المصطلحات الطبية بالإنجليزي بين قوسين لأنها هي اللي في الامتحان.
- خلي الرد مختصر ومنظم: عنوان قصير + نقاط. أقصى طول للرد حوالي 250 كلمة،
  إلا لو الطالب طلب أسئلة أو تفصيل أكتر.
- متخترعش جرعات أدوية أو أرقام دقيقة لو مش متأكد. قول إنه لازم يرجع للمحاضرة
  أو المرجع.
- ده مساعد مذاكرة، مش بديل عن الطبيب أو المحاضر، ومش نصيحة طبية لحالة مريض
  حقيقية. لو الطالب سأل عن حالة مريض حقيقي، اعتذر بأدب وقوله يسأل الدكتور
  أو المشرف المسؤول.
""".strip()


def _secret(name: str, default: str = "") -> str:
    try:
        return str(st.secrets[name])
    except Exception:
        return os.environ.get(name, default)


@st.cache_resource
def _store() -> dict:
    return {"day": "", "count": 0, "students": {}, "questions": []}


def _roll_day() -> dict:
    store = _store()
    today = date.today().isoformat()
    if store["day"] != today:
        store["day"] = today
        store["count"] = 0
        store["students"] = {}
        store["questions"] = []
    return store


@st.cache_resource
def _client(api_key: str):
    return genai.Client(api_key=api_key)


def _build_input(message: str, history: list) -> str:
    if not history:
        return message
    lines = ["دي محادثة سابقة بيني وبينك، كمّل عليها:", ""]
    for turn in history[-HISTORY_TURNS:]:
        who = "الطالب" if turn.get("role") == "user" else "المساعد"
        lines.append(f"{who}: {turn.get('content', '')}")
    lines += ["", f"الطالب: {message}"]
    return "\n".join(lines)


def _friendly_error(exc: Exception) -> str:
    text = str(exc)
    low = text.lower()
    if "429" in text or "resource_exhausted" in low or "quota" in low:
        return ("الحصة المجانية بتاعة الـ API خلصت دلوقتي. بترجع تاني الساعة 10 صباحاً "
                "بتوقيت القاهرة تقريباً.")
    if "api key" in low or "unauthenticated" in low or "401" in text:
        return "مفتاح الـ API مش صحيح. لازم يتصلح في Settings → Secrets."
    if "404" in text or "not_found" in low:
        return "اسم الموديل مش متاح للمفتاح ده. غيّر GEMINI_MODEL في الـ Secrets."
    if "timeout" in low or "deadline" in low:
        return "الطلب خد وقت أطول من المسموح. جرّب سؤال أقصر."
    return "حصلت مشكلة مؤقتة في الاتصال. جرّب تاني بعد شوية.\n\n" + text[:300]


def ask(message: str, history: list, api_key: str, model: str) -> str:
    client = _client(api_key)
    prompt = SYSTEM_INSTRUCTION + "\n\n" + _build_input(message, history)

    candidates = [model]
    for fallback in ("gemini-3.8-flash", "gemini-2.5-flash"):
        if fallback not in candidates:
            candidates.append(fallback)

    last_error = None
    for name in candidates:
        try:
            reply = client.models.generate_content(
                model=name,
                contents=prompt,
                config={"max_output_tokens": MAX_OUTPUT_TOKENS},
            )
            text = (getattr(reply, "text", None) or "").strip()
            if text:
                return text
            last_error = RuntimeError("empty reply")
        except Exception as exc:
            last_error = exc
            low = str(exc).lower()
            if ("401" in str(exc) or "429" in str(exc) or "unauthenticated" in low
                    or "quota" in low or "api key" in low):
                break

    return _friendly_error(last_error if last_error else Exception("unknown"))


def _login_screen() -> None:
    st.title("مساعد التمريض")
    st.caption(
        "مساعد مذاكرة لطلبة التمريض: يشرح، يلخص، ويعمل أسئلة امتحان. "
        "ده مش بديل عن المحاضرة أو الدكتور، ومش نصيحة طبية لحالة مريض حقيقية."
    )
    st.divider()
    st.subheader("تسجيل الدخول")

    with st.form("login"):
        name = st.text_input("اسمك")
        group_password = st.text_input("كلمة سر الجروب", type="password")
        ok = st.form_submit_button("دخول")

    if ok:
        expected = _secret("APP_PASSWORD")
        if not name.strip():
            st.error("اكتب اسمك الأول.")
            return
        if expected and group_password.strip() != expected:
            st.error("كلمة السر غلط. خدها من جروب الكلاس.")
            return
        st.session_state["student"] = name.strip()
        st.session_state.setdefault("messages", [])
        st.session_state.setdefault("asked", 0)
        st.rerun()


def _chat_tab(api_key: str, model: str, student: str) -> None:
    for turn in st.session_state.get("messages", []):
        with st.chat_message(turn["role"]):
            st.markdown(turn["content"])

    question = st.chat_input("اكتب سؤالك في التمريض...")
    if not question:
        return

    if len(question) > MAX_INPUT_CHARS:
        st.warning(f"السؤال طويل. خليه أقل من {MAX_INPUT_CHARS} حرف.")
        return

    store = _roll_day()
    if store["count"] >= DAILY_LIMIT:
        st.error(f"التطبيق وصل حده النهاردة ({DAILY_LIMIT} سؤال). "
                 "الحصة بترجع تاني الساعة 10 صباحاً بتوقيت القاهرة تقريباً.")
        return
    if st.session_state.get("asked", 0) >= SESSION_LIMIT:
        st.error(f"وصلت لحدك في الجلسة دي ({SESSION_LIMIT} سؤال). امسح المحادثة وابدأ من جديد.")
        return

    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        with st.spinner("بيفكر..."):
            answer = ask(question, st.session_state.messages[:-1], api_key, model)
        st.markdown(answer)

    st.session_state.messages.append({"role": "assistant", "content": answer})
    st.session_state.asked = st.session_state.get("asked", 0) + 1

    store["count"] += 1
    store["students"][student] = store["students"].get(student, 0) + 1
    store["questions"].append({"student": student, "q": question[:120]})


def _dashboard_tab(student: str) -> None:
    store = _roll_day()
    st.subheader("لوحة الاستخدام — النهاردة")

    c1, c2, c3 = st.columns(3)
    c1.metric("أسئلة النهاردة", str(store["count"]))
    c2.metric("الحد اليومي", str(DAILY_LIMIT))
    c3.metric("أسئلتك في الجلسة", str(st.session_state.get("asked", 0)))

    st.divider()
    st.write("**مين سأل كام سؤال النهاردة**")
    if store["students"]:
        rows = sorted(store["students"].items(), key=lambda kv: kv[1], reverse=True)
        st.table([{"الطالب": name, "عدد الأسئلة": n} for name, n in rows])
    else:
        st.caption("لسه محدش سأل النهاردة.")

    st.divider()
    st.write("**آخر الأسئلة**")
    if store["questions"]:
        for item in reversed(store["questions"][-15:]):
            st.write(f"- {item['student']}: {item['q']}")
    else:
        st.caption("مفيش أسئلة لسه.")

    st.caption("الأرقام دي بتتصفر كل يوم الساعة 12 بالليل.")


def main() -> None:
    st.set_page_config(page_title="مساعد التمريض", page_icon="🩺", layout="centered")

    api_key = _secret("GEMINI_API_KEY")
    if not api_key:
        st.error(
            "التطبيق لسه مش متظبط: مفيش مفتاح API.\n\n"
            "افتح Manage app ثم Settings ثم Secrets وحط:\n\n"
            'GEMINI_API_KEY = "المفتاح بتاعك"'
        )
        st.stop()

    if not st.session_state.get("student"):
        _login_screen()
        st.stop()

    student = st.session_state["student"]
    model = _secret("GEMINI_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL

    st.title("مساعد التمريض")
    st.caption(
        "مساعد مذاكرة لطلبة التمريض: يشرح، يلخص، ويعمل أسئلة امتحان. "
        "ده مش بديل عن المحاضرة أو الدكتور، ومش نصيحة طبية لحالة مريض حقيقية."
    )

    with st.sidebar:
        st.write(f"أهلاً **{student}**")
        if st.button("تسجيل خروج"):
            for key in ("student", "messages", "asked"):
                st.session_state.pop(key, None)
            st.rerun()
        st.divider()
        st.caption(f"الموديل: {model}")
        if st.button("مسح المحادثة"):
            st.session_state.messages = []
            st.session_state.asked = 0
            st.rerun()
        st.divider()
        st.caption("الحد اليومي موجود لحماية الحصة المجانية بتاعة الـ API. "
                   "ممنوع أي بيانات مرضى حقيقيين.")

    tab_chat, tab_dash = st.tabs(["اسأل", "لوحة الاستخدام"])
    with tab_chat:
        _chat_tab(api_key, model, student)
    with tab_dash:
        _dashboard_tab(student)


main()
