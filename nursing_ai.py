"""
مساعد دراسة التمريض — نسخة الويب (Streamlit + Gemini).

بيتشغل على Streamlit Community Cloud.
المفتاح مش مكتوب جوه الكود: بيتقري من Secrets في إعدادات التطبيق.
"""

import os
from datetime import date

import streamlit as st
from google import genai

# ------------------------- إعدادات تقدر تغيرها -------------------------

DEFAULT_MODEL = "gemini-3.6-flash"   # موديل مجاني. لو حابب تغيره، حطه في Secrets باسم GEMINI_MODEL
MAX_OUTPUT_TOKENS = 1200             # أقصى طول للرد (بيشمل تفكير الموديل)
MAX_INPUT_CHARS = 1500               # أقصى طول لسؤال الطالب
HISTORY_TURNS = 6                    # عدد الرسايل القديمة اللي بتتبعت مع السؤال
DAILY_LIMIT = 120                    # أقصى عدد أسئلة في اليوم لكل التطبيق (حماية للحصة المجانية)
SESSION_LIMIT = 20                   # أقصى عدد أسئلة للطالب الواحد في الجلسة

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
  أو المرجع، ومتقدمش معلومة على سبيل الجزم وانت مش متأكد منها.
- ده مساعد مذاكرة، مش بديل عن الطبيب أو المحاضر، ومش نصيحة طبية لحالة مريض
  حقيقية. لو الطالب سأل عن حالة مريض حقيقي، اعتذر بأدب وقوله يسأل الدكتور
  أو المشرف المسؤول.
- في أسئلة الحالات، اسأل الطالب رأيه الأول قبل ما تديله الإجابة لو ده ممكن.
""".strip()

# ------------------------- أدوات مساعدة -------------------------


def _secret(name: str, default: str = "") -> str:
    """يقرا قيمة من Secrets بتاعة Streamlit، ولو مش موجودة يرجع من متغيرات البيئة."""
    try:
        return str(st.secrets[name])
    except Exception:
        return os.environ.get(name, default)


@st.cache_resource
def _usage() -> dict:
    """عدّاد مشترك بين كل الزوار (مش لكل طالب لوحده)."""
    return {"day": "", "count": 0}


def _used_today() -> int:
    usage = _usage()
    return usage["count"] if usage["day"] == date.today().isoformat() else 0


def _bump_usage() -> int:
    usage = _usage()
    today = date.today().isoformat()
    if usage["day"] != today:
        usage["day"] = today
        usage["count"] = 0
    usage["count"] += 1
    return usage["count"]


@st.cache_resource
def _client(api_key: str) -> "genai.Client":
    return genai.Client(api_key=api_key)


def _build_input(message: str, history: list) -> str:
    """يحول آخر كام رسالة لسؤال واحد مفهوم، عشان الموديل يكمل المحادثة."""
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
        return (
            "الحد المجاني بتاع الـ API خلص دلوقتي. الحصة بتترجع تاني الساعة 10 صباحاً "
            "بتوقيت القاهرة تقريباً. جرّب بعد كده، أو قول للدكتور اللي مسؤول عن التطبيق."
        )
    if "api key" in low or "api_key_invalid" in low or "unauthenticated" in low or "401" in text:
        return "مفتاح الـ API مش صحيح. لازم يتصلح في إعدادات Secrets بتاعة التطبيق."
    if "404" in text or "not_found" in low or "not found" in low:
        return "اسم الموديل مش متاح للمفتاح ده. جرّب موديل تاني في الإعدادات."
    if "timeout" in low or "deadline" in low:
        return "الطلب خد وقت أطول من المسموح. جرّب تسأل سؤال أقصر."
    return "حصلت مشكلة مؤقتة في الاتصال بالـ AI. جرّب تاني بعد شوية.\n\n" + text[:300]


def ask(message: str, history: list, api_key: str, model: str) -> str:
    """يبعت السؤال للموديل ويرجع الرد كنص جاهز للعرض."""
    client = _client(api_key)
    config = {"max_output_tokens": MAX_OUTPUT_TOKENS, "thinking_level": "minimal"}
    try:
        try:
            interaction = client.interactions.create(
                model=model,
                input=_build_input(message, history),
                system_instruction=SYSTEM_INSTRUCTION,
                generation_config=config,
            )
        except Exception as exc:
            # بعض الموديلات مش بتقبل thinking_level، فبنجرب من غيرها
            if "thinking_level" not in str(exc).lower():
                raise
            interaction = client.interactions.create(
                model=model,
                input=_build_input(message, history),
                system_instruction=SYSTEM_INSTRUCTION,
                generation_config={"max_output_tokens": MAX_OUTPUT_TOKENS},
            )
        text = (interaction.output_text or "").strip()
        return text or "مفيش رد رجع من الموديل. جرّب تسأل بطريقة تانية."
    except Exception as exc:  # noqa: BLE001
        return _friendly_error(exc)


# ------------------------- واجهة التطبيق -------------------------


def main() -> None:
    st.set_page_config(page_title="مساعد التمريض", page_icon="🩺", layout="centered")

    # اتجاه النص للعربي جوه فقاعات المحادثة بس
    st.markdown(
        """
        <style>
        [data-testid="stChatMessage"] p,
        [data-testid="stChatMessage"] li { direction: rtl; text-align: right; }
        </style>
        """,
        unsafe_allow_html=True,
    )

    st.title("🩺 مساعد التمريض")
    st.caption(
        "مساعد مذاكرة لطلبة التمريض: يشرح، يلخص، ويعمل أسئلة امتحان. "
        "ده مش بديل عن المحاضرة أو الدكتور، ومش نصيحة طبية لحالة مريض حقيقية."
    )

    api_key = _secret("GEMINI_API_KEY")
    if not api_key:
        st.error(
            "التطبيق لسه مش متظبط: مفيش مفتاح API.\n\n"
            "افتح Settings → Secrets وحط:\n\n"
            'GEMINI_API_KEY = "المفتاح بتاعك"'
        )
        st.stop()

    model = _secret("GEMINI_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL
    password = _secret("APP_PASSWORD")

    # كلمة سر بسيطة تمنع أي حد معاه اللينك من استخدام الحصة
    if password and not st.session_state.get("unlocked"):
        typed = st.text_input("كلمة سر الجروب", type="password")
        if st.button("دخول"):
            if typed.strip() == password:
                st.session_state["unlocked"] = True
                st.rerun()
            else:
                st.error("كلمة السر غلط. خدها من جروب الكلاس.")
        st.stop()

    if "messages" not in st.session_state:
        st.session_state.messages = []
    if "asked" not in st.session_state:
        st.session_state.asked = 0

    with st.sidebar:
        st.subheader("حالة الاستخدام")
        st.write(f"أسئلة النهاردة: **{_used_today()}** من {DAILY_LIMIT}")
        st.write(f"أسئلتك في الجلسة دي: **{st.session_state.asked}** من {SESSION_LIMIT}")
        st.caption(f"الموديل: {model}")
        if st.button("مسح المحادثة"):
            st.session_state.messages = []
            st.session_state.asked = 0
            st.rerun()
        st.divider()
        st.caption(
            "الحصة المجانية للـ API محدودة، فالتطبيق بيقف لوحده لما يوصل للحد. "
            "متبعتش بيانات مرضى حقيقيين هنا."
        )
        with st.expander("أمثلة تقدر تجربها"):
            st.markdown(
                "- اشرحلي الفرق بين الـ systolic والـ diastolic.\n"
                "- لخصلي محاضرة أساسيات التمريض عن الـ vital signs.\n"
                "- اعمللي 10 أسئلة اختيار من متعدد على الـ asepsis مع الإجابات."
            )

    if not st.session_state.messages:
        st.info(
            "اكتب سؤالك تحت، أو اطلب مني واحدة من دول:\n\n"
            "- **اشرحلي** موضوع من المحاضرة بأسلوب بسيط\n"
            "- **لخصلي** فصل أو محاضرة في نقاط\n"
            "- **اعملي أسئلة** على شكل امتحان مع الإجابات"
        )

    for msg in st.session_state.messages:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    prompt = st.chat_input("اكتب سؤالك في التمريض...")

    if prompt:
        if len(prompt) > MAX_INPUT_CHARS:
            st.warning(f"سؤالك طويل أوي. اختصره في {MAX_INPUT_CHARS} حرف وسيبه تاني.")
            st.stop()
        if _used_today() >= DAILY_LIMIT:
            st.warning(
                "التطبيق وصل للحد اليومي المجاني. جرّب تاني بكرة بعد 10 الصبح، "
                "أو كلم اللي مسؤول عن التطبيق."
            )
            st.stop()
        if st.session_state.asked >= SESSION_LIMIT:
            st.warning(
                "وصلت لحد أسئلتك في الجلسة دي. دوس (مسح المحادثة) في القائمة "
                "الجانبية وابدأ من جديد."
            )
            st.stop()

        st.session_state.messages.append({"role": "user", "content": prompt})
        with st.chat_message("user"):
            st.markdown(prompt)

        with st.chat_message("assistant"):
            with st.spinner("بيفكر..."):
                answer = ask(prompt, st.session_state.messages[:-1], api_key, model)
            st.markdown(answer)

        st.session_state.messages.append({"role": "assistant", "content": answer})
        st.session_state.asked += 1
        _bump_usage()
        st.rerun()


if __name__ == "__main__":
    main()
