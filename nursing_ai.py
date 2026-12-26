# مساعد التمريض — تطبيق ويب لطلبة كلية التمريض (Streamlit + Gemini).
#
# - دخول الطلبة: اسم + كلمة سر الجروب.
# - دخول المسؤول: يوزر + باسوورد (لوحة تحكم كاملة، الطلبة مش شايفينها).
# - واجهة عربي / إنجليزي، والمساعد بيرد بلغة الطالب.
# - تحميل المحادثة والملخص كملف PDF.
# المفاتيح بتتقرا من Secrets، مش مكتوبة في الكود.


import hashlib
import io
import os
import re
import time
from datetime import date, datetime

import streamlit as st
from google import genai

try:
    from fpdf import FPDF
    _HAS_FPDF = True
except Exception:
    _HAS_FPDF = False

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    _HAS_BIDI = True
except Exception:
    _HAS_BIDI = False


BASE_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_MODEL = "gemini-3.5-flash"
MAX_OUTPUT_TOKENS = 8192
MAX_INPUT_CHARS = 1500
HISTORY_TURNS = 4
DAILY_LIMIT = 400
SESSION_LIMIT = 60
FONT_FILE = "Amiri-Regular.ttf"

SYSTEM_INSTRUCTION = """
انت مساعد مذاكرة لأي طالب: ثانوي، جامعة، معهد، أو أي حد بيتعلم حاجة.

بتساعد في كل المواد: علوم، رياضة، فيزياء، كيمياء، أحياء، لغات، تاريخ، جغرافيا،
فلسفة، برمجة، محاسبة، هندسة، طب وتمريض، وأي مادة تانية.

أهم قاعدة: الشرح الكامل.
لو الطالب طلب موضوع، اشرحه كامل من أوله لآخره. متسيبش أجزاء ناقصة، ومتقولش
"هكمل" أو "لو عايز أكمل قولي"، ومتقفش في نص الموضوع.

طريقة الشرح:
1) تعريف بسيط في سطرين.
2) الأجزاء: كل جزء بعنوان صغير (**العنوان**) وتحته شرح بالتفصيل، ومثال أو
   رقم مهم لو موجود.
3) خلاصة سريعة في 3-5 نقاط.
4) لو طلب أسئلة: أسئلة امتحان (اختيار من متعدد، صح/غلط، مقالي قصير) والإجابات
   تحت عنوان "الإجابات" مع تفسير سطر لكل إجابة.

الطول:
- طلب شرح موضوع أو محاضرة -> اشرح بالتفصيل، مهما طال الرد.
- سؤال قصير أو متابعة -> رد على قد السؤال.
- طلب تلخيص -> نقاط قصيرة منظمة.

اللغة:
- رد بنفس لغة الطالب. لو كتب بالعربي، رد بعربي بسيط ومفهوم (مصري مهني).
- سيب المصطلحات العلمية بالإنجليزي بين قوسين لأنها هي اللي في الامتحان.
- لو كتب بإنجليزي أو أي لغة تانية، رد بنفس اللغة.

الأسلوب:
- نادي الطالب باسمه اللي هيتقالك، ومتناديهوش بأي لقب زي "يا دكتور" أو "يا مهندس".
- متبدأش كل رد بنفس الجملة الترحيبية. رحب مرة واحدة في أول المحادثة بس.

الأمانة:
- متخترعش أرقام أو معلومات لو مش متأكد. قول إنه لازم يرجع للكتاب أو المحاضرة.
- في الطب والصحة: ده شرح دراسي، مش تشخيص ولا نصيحة لحالة مريض حقيقية.
""".strip()

SUMMARY_PROMPT = {
    "ar": ("لخّص المحادثة اللي فوق في نقاط قصيرة للطالب: أهم التعريفات، أهم "
           "المفاهيم، وأي حاجات قالهاله إنه لازم يراجعها. اكتب عنوان لكل جزء. "
           "متحطش أي حاجة مش موجودة في المحادثة."),
    "en": ("Summarise the conversation above as short study notes: key definitions, "
           "key concepts, and anything to revise. Use headings. Do not add anything "
           "that was not discussed."),
}

# ------------------------------------------------------------------ نصوص الواجهة

STRINGS = {
    "ar": {
        "app_name": "MAX AI",
        "tagline": "مساعد مذاكرة لأي مادة: ثانوي، جامعات، ومعاهد. يشرح، يلخص، ويعمل أسئلة امتحان.",
        "disclaimer": ("ده مش بديل عن المحاضرة أو المدرس، ومش نصيحة طبية لحالة مريض حقيقية."),
        "tab_student": "دخول الطلبة",
        "tab_admin": "دخول المسؤول",
        "name": "اسمك",
        "group_pass": "كلمة سر الجروب",
        "btn_login": "دخول",
        "admin_user": "اسم المستخدم",
        "admin_pass": "الباسوورد",
        "btn_admin_login": "دخول المسؤول",
        "err_name": "اكتب اسمك الأول.",
        "err_pass": "كلمة السر غلط. خدها من جروب الكلاس.",
        "err_admin": "اليوزر أو الباسوورد غلط.",
        "err_no_admin_pass": "مفيش باسوورد للمسؤول متظبط. ضيف ADMIN_PASSWORD في Secrets.",
        "hello": "أهلاً",
        "logout": "تسجيل خروج",
        "clear_chat": "محادثة جديدة",
        "ask_placeholder": "كيف أقدر أساعدك؟",
        "thinking": "بيفكر...",
        "limit_day": "التطبيق وصل حده النهاردة",
        "limit_mine": "وصلت لحدك النهاردة ({limit} سؤال). يرجع تاني بكرة الصبح.",
        "limit_site": "الموقع وصل حده النهاردة ({limit} سؤال). يرجع تاني بكرة الصبح.",
        "new_total": "حد الموقع كله في اليوم",
        "limit_session": "وصلت لحدك في الجلسة دي. ابدأ محادثة جديدة.",
        "toolbar": "الملفات والتلخيص",
        "pdf_btn": "تحميل المحادثة PDF",
        "pdf_help": "بيتحمّل ملف PDF فيه كل الأسئلة والإجابات، جاهز للمذاكرة أو الطباعة.",
        "summary_btn": "لخّص المحادثة",
        "summary_empty": "اسأل سؤال الأول وبعدها أقدر ألخصلك.",
        "summary_title": "ملخص المذاكرة",
        "pdf_none": "مفيش محادثة تتحول لـ PDF لسه.",
        "pdf_need_lib": "تصدير PDF مش متاح دلوقتي.",
        "lang_label": "اللغة",
        "dash_title": "لوحة تحكم المسؤول",
        "dash_sub": "الصفحة دي لصاحب الموقع بس.",
        "m_today": "أسئلة النهاردة",
        "m_total": "إجمالي الأسئلة",
        "m_students": "طلبة النهاردة",
        "m_limit": "الحد اليومي",
        "settings": "إعدادات",
        "new_limit": "حد كل طالب في اليوم",
        "update": "تحديث الحد",
        "updated": "اتحدّث",
        "who_asked": "مين سأل كام سؤال النهاردة",
        "who_logged": "مين دخل الموقع النهاردة",
        "tab_today": "اليوميات",
        "pick_day": "اختار اليوم",
        "day_note": ("البيانات بتتحفظ يوم بيوم من أول ما التطبيق قام. لو التطبيق اتعاد "
                      "تشغيله، الأيام اللي قبله بتضيع."),
        "tab_customers": "العملاء",
        "m_customers": "إجمالي العملاء",
        "customers_title": "كل اللي سجلوا في الموقع",
        "customers_sub": "الاسم، أول مرة دخل، آخر مرة، وعدد أسئلته.",
        "joined": "أول مرة",
        "last_seen": "آخر مرة",
        "total_qs": "إجمالي الأسئلة",
        "total_logins": "مرات الدخول",
        "no_customers": "لسه محدش سجل.",
        "first_login": "أول دخول",
        "last_login": "آخر دخول",
        "login_count": "عدد الدخول",
        "no_logins": "لسه محدش دخل النهاردة.",
        "no_one": "لسه محدش سأل النهاردة.",
        "last_qs": "آخر الأسئلة",
        "none_qs": "مفيش أسئلة لسه.",
        "reset_btn": "تصفير عدادات النهاردة",
        "reset_ok": "اتصفّرت.",
        "model_label": "الموديل",
        "privacy": "ممنوع أي بيانات مرضى حقيقيين.",
        "q_label": "سؤال",
        "a_label": "إجابة",
        "student_label": "الطالب",
        "date_label": "التاريخ",
        "pdf_name": "ملخص-المذاكرة.pdf",
        "counters_note": ("الأرقام دي من آخر تشغيل للتطبيق. بتتصفر لو الكود اتحدّث "
                          "أو التطبيق قام من جديد."),
        "class_pass": "كلمة سر الجروب",
        "upload_title": "ارفع محاضرة PDF أو صورة من الكاميرا",
        "upload_label": "PDF أو صورة من الكاميرا أو الاستوديو",
        "upload_ok": "الملف اتحمّل. اسأل براحتك عنه.",
        "upload_failed": "مقدرتش أقرا الملف. جرب ملف تاني أو صورة أوضح.",
        "chars": "حرف",
        "sum_doc": "لخّص الملف",
        "quiz_doc": "أسئلة من الملف",
        "remove_doc": "شيل الملف",
        "sum_doc_prompt": "لخص الملف ده في نقاط منظمة، وقولي أهم الأجزاء اللي لازم أركز عليها.",
        "quiz_doc_prompt": "اعمللي 15 سؤال امتحان من الملف ده (اختيار من متعدد وصح/غلط)، والإجابات في الآخر.",
        "my_chats": "محادثاتك",
        "no_chats": "لسه مفيش محادثات. اسأل أول سؤال.",
        "untitled": "محادثة جديدة",
        "class_pass_hint": ("انسخها ودوس دخول. أول مرة بس — بعد كده هتفضل داخل لوحدك "
                            "على نفس المتصفح."),
    },
    "en": {
        "app_name": "MAX AI",
        "tagline": "A study assistant for any subject: school, university or college.",
        "disclaimer": "Not a replacement for your lecture or doctor, and not medical advice for a real patient.",
        "tab_student": "Student login",
        "tab_admin": "Admin login",
        "name": "Your name",
        "group_pass": "Class password",
        "btn_login": "Log in",
        "admin_user": "Username",
        "admin_pass": "Password",
        "btn_admin_login": "Admin login",
        "err_name": "Enter your name first.",
        "err_pass": "Wrong password. Get it from the class group.",
        "err_admin": "Wrong username or password.",
        "err_no_admin_pass": "No admin password set. Add ADMIN_PASSWORD in Secrets.",
        "hello": "Hi",
        "logout": "Log out",
        "clear_chat": "New chat",
        "ask_placeholder": "How can I help you?",
        "thinking": "Thinking...",
        "limit_day": "The app hit its daily limit",
        "limit_mine": "You reached your limit today ({limit} questions). Come back tomorrow.",
        "limit_site": "The site reached its daily limit ({limit} questions). Come back tomorrow.",
        "new_total": "Site-wide daily cap",
        "limit_session": "You hit the session limit. Start a new chat.",
        "toolbar": "Files and summary",
        "pdf_btn": "Download chat as PDF",
        "pdf_help": "Downloads a PDF with every question and answer, ready to study or print.",
        "summary_btn": "Summarise the chat",
        "summary_empty": "Ask something first, then I can summarise it.",
        "summary_title": "Study summary",
        "pdf_none": "No conversation to export yet.",
        "pdf_need_lib": "PDF export is not available right now.",
        "lang_label": "Language",
        "dash_title": "Admin dashboard",
        "dash_sub": "This page is for the site owner only.",
        "m_today": "Questions today",
        "m_total": "Total questions",
        "m_students": "Students today",
        "m_limit": "Daily limit",
        "settings": "Settings",
        "new_limit": "Daily limit per student",
        "update": "Update limit",
        "updated": "Updated",
        "who_asked": "Who asked how much today",
        "who_logged": "Who logged in today",
        "tab_today": "Daily log",
        "pick_day": "Pick a day",
        "day_note": ("Data is kept day by day since the app last started. If the app "
                      "restarts, earlier days are lost."),
        "tab_customers": "Customers",
        "m_customers": "Total customers",
        "customers_title": "Everyone who signed up",
        "customers_sub": "Name, first visit, last visit and how many questions.",
        "joined": "First seen",
        "last_seen": "Last seen",
        "total_qs": "Total questions",
        "total_logins": "Logins",
        "no_customers": "Nobody has signed up yet.",
        "first_login": "First login",
        "last_login": "Last login",
        "login_count": "Logins",
        "no_logins": "Nobody has logged in today.",
        "no_one": "Nobody has asked today yet.",
        "last_qs": "Latest questions",
        "none_qs": "No questions yet.",
        "reset_btn": "Reset today's counters",
        "reset_ok": "Reset.",
        "model_label": "Model",
        "privacy": "No real patient data allowed.",
        "q_label": "Q",
        "a_label": "A",
        "student_label": "Student",
        "date_label": "Date",
        "pdf_name": "study-notes.pdf",
        "counters_note": ("These numbers are since the app last started. They reset when the "
                          "code is updated or the app restarts."),
        "class_pass": "Class password",
        "upload_title": "Upload a lecture PDF or a photo from your camera",
        "upload_label": "PDF, or a photo from your camera or gallery",
        "upload_ok": "File loaded. Ask anything about it.",
        "upload_failed": "I couldn't read that file. Try another one or a clearer photo.",
        "chars": "characters",
        "sum_doc": "Summarise the file",
        "quiz_doc": "Questions from the file",
        "remove_doc": "Remove file",
        "sum_doc_prompt": "Summarise this file in organised bullet points and tell me what to focus on.",
        "quiz_doc_prompt": "Make me 15 exam questions from this file (MCQ and true/false), answers at the end.",
        "my_chats": "Your chats",
        "no_chats": "No chats yet. Ask your first question.",
        "untitled": "New chat",
        "class_pass_hint": ("Copy it and log in. First time only - after that you stay logged in "
                            "on this browser."),
    },
}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700&display=swap');

html, body, [class*="css"], .stMarkdown, p, div, label, input, textarea, button {
    font-family: 'Cairo', 'Segoe UI', sans-serif !important;
}
.stApp {
    background: radial-gradient(circle at 10% 0%, #e8f6f5 0%, #f6f8fc 45%, #eef2fa 100%) !important;
    color: #0f172a !important;
}
.stApp p, .stApp span, .stApp label, .stApp li, .stApp h1, .stApp h2,
.stApp h3, .stApp h4, .stApp strong, .stApp small {
    color: #0f172a;
}
.hero p, .hero h1, .hero h1 span, .hero p span { color: #ffffff !important; }
[data-testid="stMarkdownContainer"] p { color: #0f172a; }
[data-testid="stWidgetLabel"] p { color: #334155 !important; font-weight: 600; }
[data-testid="stCaptionContainer"] p, .small-note, .stCaption p { color: #64748b !important; }
div[data-testid="stTextInput"] input,
div[data-testid="stNumberInput"] input {
    background: #ffffff !important;
    color: #0f172a !important;
    border-radius: 12px !important;
}
div[data-baseweb="select"] > div {
    background: #ffffff !important;
    color: #0f172a !important;
    border-radius: 12px !important;
}
div[data-baseweb="tab-panel"] { background: transparent !important; }
.stTabs [data-baseweb="tab"] { color: #475569 !important; }
.stTabs [aria-selected="true"] { color: #0f766e !important; }
[data-testid="stMetricValue"] { color: #0f766e !important; }
[data-testid="stMetricLabel"] p { color: #64748b !important; }
[data-testid="stExpander"] { background: #ffffff; border-radius: 14px; border: 1px solid #e6edf5; }
[data-testid="stChatInput"] { background: #ffffff !important; border-radius: 14px; }
[data-testid="stChatInput"] textarea { color: #0f172a !important; }
.block-container { padding-top: 2.2rem; max-width: 900px; }
#MainMenu, footer { visibility: hidden; }
header[data-testid="stHeader"] { background: transparent; }

.hero {
    background: linear-gradient(135deg, #0f766e 0%, #14b8a6 55%, #38bdf8 100%);
    border-radius: 22px;
    padding: 26px 26px 22px 26px;
    color: #ffffff;
    box-shadow: 0 14px 34px rgba(15, 118, 110, 0.22);
    margin-bottom: 22px;
}
.hero h1 { color: #fff; font-size: 1.9rem; margin: 0 0 6px 0; font-weight: 700; }
.hero p { color: #e6fffb; margin: 0; font-size: 0.98rem; line-height: 1.6; }

.card {
    background: #ffffff;
    border: 1px solid #e6edf5;
    border-radius: 18px;
    padding: 18px 20px;
    box-shadow: 0 6px 18px rgba(15, 23, 42, 0.05);
    margin-bottom: 16px;
}
.small-note { color: #64748b; font-size: 0.85rem; line-height: 1.6; }

div[data-testid="stForm"] {
    background: #ffffff;
    border: 1px solid #e6edf5;
    border-radius: 18px;
    padding: 20px 20px 8px 20px;
    box-shadow: 0 6px 18px rgba(15, 23, 42, 0.05);
}
.stButton > button, .stDownloadButton > button {
    border-radius: 12px;
    border: 1px solid #d6e2ee;
    background: #ffffff;
    color: #0f766e;
    font-weight: 600;
    transition: all .15s ease;
}
.stButton > button:hover, .stDownloadButton > button:hover {
    border-color: #14b8a6;
    background: #f0fdfa;
    color: #0d5f59;
}
.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #0f766e, #14b8a6);
    color: #fff; border: none;
}
div[data-testid="stChatMessage"] {
    background: #ffffff;
    border: 1px solid #e9eff6;
    border-radius: 16px;
    padding: 6px 10px;
    box-shadow: 0 4px 14px rgba(15, 23, 42, 0.04);
}
div[data-testid="stChatInput"] textarea { border-radius: 14px; }
div[data-testid="stMetricValue"] { color: #0f766e; font-weight: 700; }
.stTabs [data-baseweb="tab-list"] { gap: 8px; }
.stTabs [data-baseweb="tab"] {
    border-radius: 12px 12px 0 0;
    padding: 8px 16px;
    font-weight: 600;
}
[data-testid="stSidebar"] { background: #ffffff; border-right: 1px solid #e9eff6; }

/* إخفاء أدوات Streamlit */
[data-testid="stAppDeployButton"], [data-testid="stToolbar"], [data-testid="stDecoration"],
#MainMenu, footer { display: none !important; }

/* القوايم المنسدلة */
[data-testid="stSelectbox"] div[data-baseweb="select"] > div {
    background: #ffffff !important;
    border: 1px solid #d6e2ee !important;
    color: #0f172a !important;
}
[data-testid="stSelectbox"] span, [data-testid="stSelectbox"] div,
[data-testid="stSelectbox"] svg { color: #0f172a !important; fill: #64748b !important; }

/* أزرار +/- */
[data-testid="stNumberInput"] button {
    background: #eef4f8 !important;
    color: #0f172a !important;
    border: 1px solid #d6e2ee !important;
}
[data-testid="stNumberInput"] input { background: #ffffff !important; color: #0f172a !important; }
[data-testid="stTextInput"] button { background: transparent !important; color: #64748b !important; }

/* زر الدخول */
[data-testid="stFormSubmitButton"] button {
    background: linear-gradient(135deg, #0f766e, #14b8a6) !important;
    color: #ffffff !important;
    border: none !important;
    border-radius: 12px !important;
    font-weight: 700 !important;
    padding: 0.5rem 1rem !important;
}
[data-testid="stFormSubmitButton"] button:hover { filter: brightness(1.05); }

/* شريط الشات تحت */
[data-testid="stBottom"], [data-testid="stBottom"] > div,
[data-testid="stBottomBlockContainer"] { background: #eef2f8 !important; }
[data-testid="stChatInput"] {
    background: #ffffff !important;
    border: 1px solid #d6e2ee !important;
    border-radius: 14px !important;
}
[data-testid="stChatInput"] textarea { color: #0f172a !important; }
[data-testid="stChatInput"] button { color: #0f766e !important; }
[data-testid="stSidebar"] p, [data-testid="stSidebar"] span,
[data-testid="stSidebar"] label { color: #0f172a; }

/* حقول الإدخال والقوايم في الوضع الغامق */
div[data-baseweb="input"], div[data-baseweb="base-input"],
div[data-baseweb="textarea"] {
    background: #ffffff !important;
    border: 1px solid #d6e2ee !important;
    border-radius: 12px !important;
}
div[data-baseweb="input"] input, div[data-baseweb="textarea"] textarea {
    background: #ffffff !important;
    color: #0f172a !important;
}
[data-testid="stSelectbox"] div[data-baseweb="select"] div,
[data-testid="stSelectbox"] div[data-baseweb="select"] span {
    background-color: #ffffff !important;
    color: #0f172a !important;
}
[data-testid="stSelectbox"] svg { fill: #64748b !important; }
ul[data-testid="stSelectboxVirtualDropdown"], div[data-baseweb="popover"] ul,
div[data-baseweb="menu"] {
    background: #ffffff !important;
    color: #0f172a !important;
}
div[data-baseweb="menu"] li { color: #0f172a !important; }

/* عناصر الإدخال في النسخة الجديدة من Streamlit */
[data-testid="stTextInputRootElement"], [data-testid="stTextInputField"],
[data-testid="stNumberInputContainer"], [data-testid="stNumberInput"] input {
    background: #ffffff !important;
    color: #0f172a !important;
    border-color: #d6e2ee !important;
}
[data-testid="stTextInputRootElement"] { border-radius: 12px !important; }
[data-testid="stTextInput"] button { background: transparent !important; color: #64748b !important; }
[data-testid="stSelectbox"] [role="group"],
[data-testid="stSelectbox"] input,
[data-testid="stSelectbox"] button {
    background: #ffffff !important;
    color: #0f172a !important;
    border-color: #d6e2ee !important;
}
[data-testid="stSelectbox"] [role="group"] { border-radius: 12px !important; }
[data-testid="stSelectbox"] svg { fill: #64748b !important; color: #64748b !important; }
[role="listbox"], [role="option"] { background: #ffffff !important; color: #0f172a !important; }
[data-testid="stNumberInput"] button { background: #eef4f8 !important; color: #0f172a !important; }

/* فرض الوضع الفاتح حتى لو المتصفح غامق */
:root, .stApp, body {
    --background-color: #f6f8fc !important;
    --secondary-background-color: #ffffff !important;
    --text-color: #0f172a !important;
    --primary-color: #0f766e !important;
    color-scheme: light !important;
}
[data-testid="stBottom"] textarea, [data-testid="stChatInput"] textarea,
[data-testid="stBottom"] input, [data-testid="stChatInput"] input {
    background: #ffffff !important;
    color: #0f172a !important;
    border-radius: 12px !important;
}
[data-testid="stChatInputContainer"], [data-testid="stBottom"] [role="group"],
[data-testid="stChatInput"] [role="group"] {
    background: #ffffff !important;
    border: 1px solid #d6e2ee !important;
    border-radius: 14px !important;
}

[data-testid="stBottom"], [data-testid="stBottom"] div,
[data-testid="stBottom"] [role="group"] {
    background: #ffffff !important;
    color: #0f172a !important;
    border-color: #e6edf5 !important;
}
[data-testid="stBottom"] { border-top: 1px solid #e6edf5 !important; }
[data-testid="stBottom"] textarea::placeholder { color: #94a3b8 !important; }
[data-testid="stBottom"] button { background: #eef4f8 !important; color: #0f766e !important; }
[data-testid="stBottom"] svg { fill: #0f766e !important; color: #0f766e !important; }

/* كلمة السر تبان */
[data-testid="stCode"], [data-testid="stCodeBlock"] {
    background: #ecfdf9 !important;
    border: 2px solid #14b8a6 !important;
    border-radius: 14px !important;
}
[data-testid="stCode"] pre, [data-testid="stCodeBlock"] pre,
[data-testid="stCode"] code, [data-testid="stCodeBlock"] code {
    background: transparent !important;
    color: #0f766e !important;
    font-weight: 800 !important;
    font-size: 1.35rem !important;
    letter-spacing: 1px;
}
[data-testid="stCode"] button, [data-testid="stCodeBlock"] button {
    color: #0f766e !important;
    background: #ffffff !important;
}
[data-testid="stCode"] svg, [data-testid="stCodeBlock"] svg { fill: #0f766e !important; }

/* ============ توحيد الألوان والنصوص ============ */
.stApp, .stApp p, .stApp span, .stApp label, .stApp li, .stApp strong,
.stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp h5,
.stApp td, .stApp th, .stApp small, .stApp caption,
[data-testid="stMarkdownContainer"] *, [data-testid="stChatMessage"] *,
[data-testid="stExpander"] *, [data-testid="stAlert"] *,
[data-testid="stTable"] * { color: #0f172a; }

.hero, .hero * { color: #ffffff !important; }
[data-testid="stFormSubmitButton"] button, [data-testid="stFormSubmitButton"] button * {
    color: #ffffff !important;
}
[data-testid="stCaptionContainer"] *, .stCaption * { color: #64748b !important; }
[data-testid="stWidgetLabel"] *, [data-testid="stWidgetLabel"] p { color: #334155 !important; }

/* الجداول */
[data-testid="stTable"] table { background: #ffffff !important; border-radius: 12px; }
[data-testid="stTable"] thead tr th {
    background: #f1f5f9 !important; color: #0f172a !important; font-weight: 700;
}
[data-testid="stTable"] tbody tr td { background: #ffffff !important; color: #0f172a !important; }
[data-testid="stTable"] tbody tr:nth-child(even) td { background: #f8fafc !important; }

/* التنبيهات */
[data-testid="stAlert"] { border-radius: 12px !important; }

/* التابات */
.stTabs [data-baseweb="tab-list"] { border-bottom: 1px solid #e2e8f0; }
.stTabs [aria-selected="true"] { color: #0f766e !important; }

/* القايمة الجانبية */
[data-testid="stSidebar"] { background: #ffffff !important; border-left: 1px solid #e2e8f0; }
[data-testid="stSidebar"] .stButton > button {
    text-align: right;
    justify-content: flex-start;
    background: #ffffff !important;
    border: 1px solid #e6edf5 !important;
    color: #0f172a !important;
    font-weight: 500 !important;
    font-size: 0.9rem !important;
    padding: 0.35rem 0.6rem !important;
}
[data-testid="stSidebar"] .stButton > button:hover {
    background: #f0fdfa !important;
    border-color: #14b8a6 !important;
}

/* أزرار عامة */
.stButton > button { color: #0f766e !important; }
.stDownloadButton > button { color: #0f766e !important; }

/* رسائل الشات */
[data-testid="stChatMessage"] { background: #ffffff !important; border: 1px solid #e9eff6 !important; }

[data-testid="stChatMessageAvatar"], [data-testid="stChatMessageAvatar"] *,
[data-testid="stChatMessage"] img {
    color: initial !important;
    background: #f1f5f9 !important;
    border-radius: 50% !important;
}

.credit {
    text-align: center;
    color: #94a3b8;
    font-size: 0.82rem;
    letter-spacing: 0.4px;
    padding: 18px 0 10px 0;
}
.credit b { color: #0f766e; font-weight: 700; }

.block-container { padding-bottom: 150px !important; }
.stApp { background: #eef2f7 !important; }
[data-testid="stChatMessageAvatar"] {
    background: #0f766e !important;
    color: #ffffff !important;
    font-weight: 700 !important;
}
[data-testid="stChatMessageAvatar"] * { color: #ffffff !important; }

/* رافع الملفات */
[data-testid="stFileUploaderDropzone"] {
    background: #ffffff !important;
    border: 1.5px dashed #14b8a6 !important;
    border-radius: 14px !important;
}
[data-testid="stFileUploaderDropzone"] * {
    background: transparent !important;
    color: #0f172a !important;
}
[data-testid="stFileUploaderDropzone"] button {
    background: #0f766e !important;
    color: #ffffff !important;
    border: none !important;
    border-radius: 10px !important;
}
[data-testid="stFileUploaderDropzone"] button * { color: #ffffff !important; }
[data-testid="stFileUploaderDropzoneInstructions"] * { color: #64748b !important; }

/* الإكسباندر */
[data-testid="stExpander"] details {
    border: 1px solid #e2e8f0 !important;
    border-radius: 14px !important;
    background: #ffffff !important;
}
[data-testid="stExpander"] summary { color: #0f172a !important; }
[data-testid="stExpander"] summary:hover { color: #0f766e !important; }
[data-testid="stExpander"] svg { fill: #64748b !important; }

/* ================= dark theme ================= */
.stApp { background: #000000 !important; color: #ffffff !important; }
.stApp p, .stApp span, .stApp label, .stApp li, .stApp h1, .stApp h2,
.stApp h3, .stApp h4, .stApp strong, .stApp small,
[data-testid="stMarkdownContainer"] p,
[data-testid="stWidgetLabel"] p,
[data-testid="stCaptionContainer"] p, .small-note, .stCaption p,
[data-testid="stMetricValue"], [data-testid="stMetricLabel"] p {
    color: #ffffff !important;
}
[data-testid="stExpander"] { background: #0b0b0b !important; border: 1px solid #262626 !important; }
[data-testid="stExpander"] summary { color: #ffffff !important; }
div[data-testid="stTextInput"] input,
div[data-testid="stNumberInput"] input,
div[data-baseweb="select"] > div {
    background: #111111 !important; color: #ffffff !important;
    border: 1px solid #333333 !important;
}
[data-testid="stChatInput"] {
    background: #111111 !important; border: 1px solid #333333 !important;
    border-radius: 14px !important;
}
[data-testid="stChatInput"] textarea {
    background: #111111 !important; color: #ffffff !important;
}
[data-testid="stChatInput"] textarea::placeholder { color: #9ca3af !important; }
[data-testid="stChatInput"] button {
    background: #000000 !important; border: 1px solid #ffffff !important;
    border-radius: 10px !important;
}
[data-testid="stChatInput"] button svg,
[data-testid="stChatInput"] button svg path,
[data-testid="stChatInput"] button svg use {
    fill: #ffffff !important; stroke: #ffffff !important; color: #ffffff !important;
}
[data-testid="stChatInput"] button:hover { background: #1f1f1f !important; }
.stTabs [data-baseweb="tab"] { color: #d1d5db !important; }
.stTabs [aria-selected="true"] { color: #ffffff !important; }
header[data-testid="stHeader"] { background: #000000 !important; }
section[data-testid="stSidebar"] { background: #0b0b0b !important; }

</style>
"""


# ------------------------------------------------------------------ أدوات مساعدة


def _secret(name: str, default: str = "") -> str:
    try:
        return str(st.secrets[name])
    except Exception:
        return os.environ.get(name, default)


def _t(key: str) -> str:
    lang = st.session_state.get("lang", "ar")
    return STRINGS.get(lang, STRINGS["ar"]).get(key, key)


def _touch_member(store: dict, name: str, field: str) -> None:
    """يسجل العميل مرة واحدة ويحدث عداده."""
    if not name:
        return
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    members = store.setdefault("members", {})
    rec = members.get(name)
    if rec is None:
        members[name] = {"first": stamp, "last": stamp, "questions": 0, "logins": 0}
        rec = members[name]
    rec["last"] = stamp
    if field in rec:
        rec[field] = rec.get(field, 0) + 1


def _log_login(store: dict, student: str) -> None:
    """يسجل مين دخل الموقع النهاردة وامتى."""
    if not student:
        return
    now = datetime.now().strftime("%H:%M")
    entry = store.setdefault("logins", {}).get(student)
    if entry:
        entry["last"] = now
        entry["count"] = entry.get("count", 1) + 1
    else:
        store["logins"][student] = {"first": now, "last": now, "count": 1}


def _token(name: str) -> str:
    """بصمة بسيطة عشان الطالب يفضل داخل من غير ما يكتب تاني."""
    raw = name.strip().lower() + "|" + _secret("APP_PASSWORD") + "|nursing-app"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def _remember(name: str) -> None:
    try:
        st.query_params["u"] = name.strip()
        st.query_params["t"] = _token(name)
    except Exception:
        pass


def _forget() -> None:
    try:
        st.query_params.clear()
    except Exception:
        pass


@st.cache_resource
def _store() -> dict:
    return {
        "day": "",
        "count": 0,
        "total": 0,
        "students": {},
        "questions": [],
        "logins": {},
        "members": {},
        "days": {},
        "limit": 10,
        "total_limit": 2000,
    }


def _roll_day() -> dict:
    store = _store()
    today = date.today().isoformat()
    if store["day"] != today:
        store["day"] = today
        store["count"] = 0
        store["students"] = {}
        store["questions"] = []
        store["logins"] = {}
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


def ask(message: str, history: list, api_key: str, model: str, doc_text: str = "",
        image: dict = None, student: str = "") -> str:
    """يسأل الموديل، ويجرب موديلات تانية لو الأول مش متاح."""
    client = _client(api_key)
    prompt = SYSTEM_INSTRUCTION + "\n\n"
    if student:
        prompt += ("اسم الطالب اللي بيسأل: " + student +
                   "\nناديه باسمه في أول رد بس، ومتناديهوش بأي لقب.\n\n")
    if doc_text:
        prompt += ("دي محتويات الملف اللي الطالب رفعه:\n" + doc_text[:40000] + "\n\n")
    prompt += _build_input(message, history)

    contents = prompt
    if image and image.get("data"):
        try:
            from google.genai import types
            contents = [prompt, types.Part.from_bytes(
                data=image["data"], mime_type=image.get("mime") or "image/jpeg")]
        except Exception:
            contents = prompt

    candidates = []
    for name in (model, "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash"):
        if name and name not in candidates:
            candidates.append(name)

    last_error = None
    quota_hit = False

    for name in candidates:
        for attempt in (1,):
            try:
                reply = client.models.generate_content(
                    model=name,
                    contents=contents,
                    config={"max_output_tokens": MAX_OUTPUT_TOKENS},
                )
                text = (getattr(reply, "text", None) or "").strip()
                if text:
                    return text
                last_error = RuntimeError("empty reply")
                break
            except Exception as exc:
                last_error = exc
                low = str(exc).lower()
                text_err = str(exc)

                # مفتاح غلط: مفيش فايدة من تجربة موديل تاني
                if "401" in text_err or "unauthenticated" in low or "api key not valid" in low:
                    return _friendly_error(exc)

                busy = ("429" in text_err or "resource_exhausted" in low or "quota" in low)
                if busy:
                    quota_hit = True
                break  # جرّب الموديل اللي بعده

    raw = str(last_error)[:400] if last_error else ""
    if quota_hit:
        return ("جوجل رافضة الطلبات دلوقتي: يا إما الحصة المجانية خلصت، يا إما في ضغط "
                "لحظي على المفتاح.\n\n**تفاصيل الخطأ:**\n```\n" + raw + "\n```")
    return _friendly_error(last_error if last_error else Exception("unknown")) + \
        "\n\n**تفاصيل الخطأ:**\n```\n" + raw + "\n```"


def ask_stream(message: str, history: list, api_key: str, model: str, doc_text: str = "",
               image: dict = None, student: str = ""):
    """زي ask بس بيرجع الرد حرف حرف مع ما بيتولد."""
    client = _client(api_key)
    prompt = SYSTEM_INSTRUCTION + "\n\n"
    if student:
        prompt += ("اسم الطالب اللي بيسأل: " + student +
                   "\nناديه باسمه في أول رد بس، ومتناديهوش بأي لقب.\n\n")
    if doc_text:
        prompt += ("دي محتويات الملف اللي الطالب رفعه:\n" + doc_text[:40000] + "\n\n")
    prompt += _build_input(message, history)

    contents = prompt
    if image and image.get("data"):
        try:
            from google.genai import types
            contents = [prompt, types.Part.from_bytes(
                data=image["data"], mime_type=image.get("mime") or "image/jpeg")]
        except Exception:
            contents = prompt

    candidates = []
    for name in (model, "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-3.8-flash"):
        if name and name not in candidates:
            candidates.append(name)

    last_error = None
    quota_hit = False

    for name in candidates:
        try:
            stream = client.models.generate_content_stream(
                model=name,
                contents=contents,
                config={"max_output_tokens": MAX_OUTPUT_TOKENS},
            )
            got_any = False
            for chunk in stream:
                piece = getattr(chunk, "text", None) or ""
                if piece:
                    got_any = True
                    yield piece
            if got_any:
                return
            last_error = RuntimeError("empty reply")
            continue
        except Exception as exc:
            last_error = exc
            low = str(exc).lower()
            text_err = str(exc)
            if "401" in text_err or "unauthenticated" in low or "api key not valid" in low:
                yield _friendly_error(exc)
                return
            if "429" in text_err or "resource_exhausted" in low or "quota" in low:
                quota_hit = True
            continue

    raw = str(last_error)[:400] if last_error else ""
    if quota_hit:
        yield ("جوجل رافضة الطلبات دلوقتي: يا إما الحصة المجانية خلصت، يا إما في ضغط "
               "لحظي على المفتاح.\n\n**تفاصيل الخطأ:**\n```\n" + raw + "\n```")
    else:
        yield _friendly_error(last_error if last_error else Exception("unknown")) + \
            "\n\n**تفاصيل الخطأ:**\n```\n" + raw + "\n```"



# ------------------------------------------------------------------ PDF

_KEEP = re.compile(
    r"[^\u0009\u000A\u0020-\u00FF\u0600-\u06FF\u0750-\u077F\uFB50-\uFEFF\u200C-\u200F\u2010-\u201F]"
)


def _clean(text: str) -> str:
    text = text.replace("\u200f", "").replace("\u200e", "")
    return _KEEP.sub("", text)


def _plain(text: str) -> str:
    """يشيل علامات الماركداون عشان تطلع نضيفة في الـ PDF."""
    out = []
    for line in text.split("\n"):
        line = line.rstrip()
        stripped = line.lstrip()
        hashes = len(stripped) - len(stripped.lstrip("#"))
        if hashes:
            stripped = stripped[hashes:].strip()
            line = stripped
        line = line.replace("**", "").replace("__", "")
        line = re.sub(r"(?<![\w*])\*(?![\s*])", "", line)
        line = line.replace("`", "")
        if line.lstrip().startswith("- "):
            indent = len(line) - len(line.lstrip())
            line = " " * indent + "• " + line.lstrip()[2:]
        out.append(line)
    return "\n".join(out)


def _is_arabic(text: str) -> bool:
    return bool(re.search(r"[\u0600-\u06FF\uFB50-\uFEFF]", text))


def _shape(text: str) -> str:
    if _HAS_BIDI and _is_arabic(text):
        try:
            return get_display(arabic_reshaper.reshape(text))
        except Exception:
            return text
    return text


def _font_path() -> str:
    for path in (
        os.path.join(BASE_DIR, FONT_FILE),
        "/usr/share/fonts/truetype/amiri/" + FONT_FILE,
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if os.path.exists(path):
            return path
    return ""


def build_pdf(turns: list, summary: str, student: str, lang: str) -> bytes:
    """يرجع ملف PDF كـ bytes، أو b"" لو مكتبة الـ PDF مش موجودة."""
    if not _HAS_FPDF:
        return b""

    class _NotesPDF(FPDF):
        family = "Helvetica"

        def footer(self):
            self.set_y(-14)
            self.set_font(self.family, size=8)
            self.set_text_color(150, 160, 175)
            self.cell(0, 8, str(self.page_no()), align="C")

    pdf = _NotesPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.add_page()

    font = _font_path()
    if font:
        pdf.add_font("app", "", font)
        family = "app"
    else:
        family = "Helvetica"
    pdf.family = family
    pdf.set_font(family, size=10)

    ar = lang == "ar"
    title = "ملخص المذاكرة" if ar else "Study notes"
    sub = "MAX AI"
    student_line = ("الطالب: " if ar else "Student: ") + student
    date_line = ("التاريخ: " if ar else "Date: ") + datetime.now().strftime("%Y-%m-%d")

    pdf.set_fill_color(15, 118, 110)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font(family, size=18)
    pdf.cell(0, 14, _shape(title), new_x="LMARGIN", new_y="NEXT", align="C", fill=True)
    pdf.set_font(family, size=11)
    pdf.cell(0, 9, _shape(sub), new_x="LMARGIN", new_y="NEXT", align="C", fill=True)
    pdf.set_text_color(60, 60, 60)
    pdf.set_font(family, size=10)
    pdf.cell(0, 7, _shape(student_line + "    " + date_line),
             new_x="LMARGIN", new_y="NEXT", align="C")
    pdf.ln(4)

    def block(label: str, body: str, color):
        pdf.set_text_color(*color)
        pdf.set_font(family, size=10)
        pdf.multi_cell(0, 6, _shape(label), align="R" if _is_arabic(label) else "L",
                       new_x="LMARGIN", new_y="NEXT")
        pdf.set_text_color(30, 30, 30)
        pdf.set_font(family, size=11)
        for raw_line in _plain(_clean(body)).split("\n"):
            line = raw_line.rstrip()
            if not line.strip():
                pdf.ln(2)
                continue
            align = "R" if _is_arabic(line) else "L"
            pdf.multi_cell(0, 6.5, _shape(line), align=align,
                            new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3)

    if summary.strip():
        block(("ملخص سريع" if ar else "Quick summary"), summary, (15, 118, 110))
        pdf.set_draw_color(214, 226, 238)
        pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
        pdf.ln(5)

    for index, turn in enumerate(turns, start=1):
        if turn.get("role") == "user":
            label = f"{_t('q_label') if False else ('سؤال' if ar else 'Question')} {index}"
            block(label, turn.get("content", ""), (15, 118, 110))
        else:
            block(("إجابة" if ar else "Answer"), turn.get("content", ""), (100, 116, 139))

    out = pdf.output()
    return bytes(out)


# ------------------------------------------------------------------ الشاشات


def _credit() -> None:
    st.markdown(
        '<div class="credit">Programmed by <b>DR/Omar Diaa</b></div>',
        unsafe_allow_html=True,
    )


def _hero() -> None:
    st.markdown(
        f'<div class="hero"><h1>{_t("app_name")}</h1><p>{_t("tagline")}</p></div>',
        unsafe_allow_html=True,
    )


def _lang_switch(key: str = "lang_switch") -> None:
    lang = st.session_state.get("lang", "ar")
    choice = st.selectbox(
        _t("lang_label"), ["العربية", "English"],
        index=0 if lang == "ar" else 1, key=key,
    )
    new = "ar" if choice == "العربية" else "en"
    if new != lang:
        st.session_state["lang"] = new
        st.rerun()


def _extract_text(uploaded) -> str:
    """يقرا نص ملف PDF أو TXT."""
    name = (uploaded.name or "").lower()
    try:
        data = uploaded.getvalue()
    except Exception:
        return ""
    if name.endswith(".pdf"):
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            pages = []
            for page in reader.pages[:80]:
                try:
                    pages.append(page.extract_text() or "")
                except Exception:
                    continue
            return "\n".join(pages).strip()
        except Exception:
            return ""
    try:
        return data.decode("utf-8", errors="ignore").strip()
    except Exception:
        return ""


def _doc_chip(chat: dict) -> None:
    doc = chat.get("doc") or {}
    if not doc:
        return
    with st.container(border=True):
        st.markdown("\U0001F4CE **" + str(doc.get("name", "")) + "**")
        col1, col2, col3 = st.columns(3)
        if col1.button(_t("sum_doc"), key="sdoc_" + str(chat.get("id")), use_container_width=True):
            st.session_state["_quick"] = _t("sum_doc_prompt")
            st.rerun()
        if col2.button(_t("quiz_doc"), key="qdoc_" + str(chat.get("id")), use_container_width=True):
            st.session_state["_quick"] = _t("quiz_doc_prompt")
            st.rerun()
        if col3.button(_t("remove_doc"), key="rdoc_" + str(chat.get("id")), use_container_width=True):
            chat.pop("doc", None)
            st.rerun()


def _uploader(chat: dict) -> None:
    doc = chat.get("doc") or {}
    with st.expander(_t("upload_title"), expanded=bool(doc)):
        uploaded = st.file_uploader(
            _t("upload_label"), type=["pdf", "txt", "png", "jpg", "jpeg"],
            key="up_" + str(chat.get("id", "0")),
        )
        if uploaded is not None and doc.get("name") != uploaded.name:
            name = (uploaded.name or "").lower()
            if name.endswith((".png", ".jpg", ".jpeg")):
                mime = "image/png" if name.endswith(".png") else "image/jpeg"
                chat["doc"] = {"name": uploaded.name, "text": "",
                               "image": {"data": uploaded.getvalue(), "mime": mime}}
                st.success(_t("upload_ok"))
                st.rerun()
            else:
                text = _extract_text(uploaded)
                if not text:
                    st.error(_t("upload_failed"))
                else:
                    chat["doc"] = {"name": uploaded.name, "text": text}
                    st.success(_t("upload_ok"))
                    st.rerun()
        if doc:
            st.caption(str(doc["name"]) + " - " + str(len(doc["text"])) + " " + _t("chars"))
            col1, col2, col3 = st.columns(3)
            if col1.button(_t("sum_doc"), key="sdoc_" + str(chat.get("id")), use_container_width=True):
                st.session_state["_quick"] = _t("sum_doc_prompt")
                st.rerun()
            if col2.button(_t("quiz_doc"), key="qdoc_" + str(chat.get("id")), use_container_width=True):
                st.session_state["_quick"] = _t("quiz_doc_prompt")
                st.rerun()
            if col3.button(_t("remove_doc"), key="rdoc_" + str(chat.get("id")), use_container_width=True):
                chat.pop("doc", None)
                st.rerun()


def _login_screen() -> None:
    _hero()
    st.markdown(
        f'<div class="small-note">{_t("disclaimer")}</div>', unsafe_allow_html=True
    )
    st.write("")
    _lang_switch()

    tab_student, tab_admin = st.tabs([_t("tab_student"), _t("tab_admin")])

    with tab_student:
        group_password = _secret("APP_PASSWORD")
        if group_password:
            st.markdown(f'**{_t("class_pass")}**')
            st.code(group_password, language=None)
            st.caption(_t("class_pass_hint"))
        with st.form("login_student"):
            name = st.text_input(_t("name"))
            group_password = st.text_input(_t("group_pass"), type="password")
            ok = st.form_submit_button(_t("btn_login"), type="primary",
                                       use_container_width=True)

        if ok:
            expected = _secret("APP_PASSWORD")
            if not name.strip():
                st.error(_t("err_name"))
            elif expected and group_password.strip() != expected:
                st.error(_t("err_pass"))
            else:
                st.session_state["student"] = name.strip()
                st.session_state["role"] = "student"
                st.session_state.setdefault("messages", [])
                st.session_state.setdefault("asked", 0)
                st.session_state.setdefault("summary", "")
                _remember(name)
                _store_now = _roll_day()
                _log_login(_store_now, name.strip())
                _touch_member(_store_now, name.strip(), "logins")
                st.rerun()

    with tab_admin:
        with st.form("login_admin"):
            admin_user = st.text_input(_t("admin_user"))
            admin_pass = st.text_input(_t("admin_pass"), type="password")
            ok_admin = st.form_submit_button(_t("btn_admin_login"), type="primary",
                                             use_container_width=True)

        if ok_admin:
            expected_user = _secret("ADMIN_USER", "admin").strip()
            expected_pass = _secret("ADMIN_PASSWORD").strip()
            if not expected_pass:
                st.error(_t("err_no_admin_pass"))
            elif admin_user.strip() == expected_user and admin_pass.strip() == expected_pass:
                st.session_state["role"] = "admin"
                st.session_state["student"] = admin_user.strip()
                st.rerun()
            else:
                st.error(_t("err_admin"))

    _credit()


def _chats(store: dict, student: str) -> list:
    return store.setdefault("history", {}).setdefault(student, [])


def _new_chat(store: dict, student: str) -> dict:
    chats = _chats(store, student)
    chat = {"id": str(int(time.time() * 1000)), "title": "", "messages": [], "summary": ""}
    chats.insert(0, chat)
    del chats[20:]
    st.session_state["active"] = chat["id"]
    return chat


def _active_chat(store: dict, student: str) -> dict:
    chats = _chats(store, student)
    active_id = st.session_state.get("active")
    for chat in chats:
        if chat["id"] == active_id:
            return chat
    return _new_chat(store, student)


def _toolbar(chat: dict, api_key: str, model: str, student: str) -> None:
    """تلخيص المحادثة وتحميلها PDF."""
    messages = chat.get("messages", [])
    chat_id = chat.get("id", "0")

    col1, col2 = st.columns(2)
    with col1:
        if st.button(_t("summary_btn"), use_container_width=True, key=f"sum_{chat_id}"):
            if not messages:
                st.info(_t("summary_empty"))
            else:
                with st.spinner(_t("thinking")):
                    text = "\n".join(
                        ("الطالب: " if t["role"] == "user" else "المساعد: ") + t["content"]
                        for t in messages
                    )
                    lang = st.session_state.get("lang", "ar")
                    chat["summary"] = ask(
                        SUMMARY_PROMPT.get(lang, SUMMARY_PROMPT["ar"]) + "\n\n" + text,
                        [], api_key, model,
                    )
    with col2:
        if messages:
            data = build_pdf(messages, chat.get("summary", ""), student,
                             st.session_state.get("lang", "ar"))
            if data:
                st.download_button(
                    _t("pdf_btn"), data=data, mime="application/pdf",
                    file_name=_t("pdf_name"), use_container_width=True,
                    key=f"pdf_{chat_id}",
                )
            else:
                st.caption(_t("pdf_need_lib"))
        else:
            st.button(_t("pdf_btn"), disabled=True, use_container_width=True,
                      key=f"pdf_dis_{chat_id}")

    summary = chat.get("summary", "")
    if summary:
        with st.expander(_t("summary_title"), expanded=True):
            st.markdown(summary)
        st.caption(_t("pdf_help"))


def _chat_screen(api_key: str, model: str, student: str) -> None:
    store = _roll_day()
    chat = _active_chat(store, student)
    _hero()

    st.write(f'{_t("hello")} **{student}**')

    col_a, col_b, col_c, col_d = st.columns([1.3, 1.2, 1, 0.9])
    with col_a:
        opened = st.session_state.get("show_chats", True)
        if st.button(("▾ " if opened else "▸ ") + _t("my_chats"),
                     use_container_width=True, key="toggle_chats"):
            st.session_state["show_chats"] = not opened
            st.rerun()
    with col_b:
        if st.button("+ " + _t("clear_chat"), use_container_width=True, key="new_chat_btn"):
            _new_chat(store, student)
            st.session_state["show_chats"] = True
            st.rerun()
    with col_c:
        _lang_switch()
    with col_d:
        if st.button(_t("logout"), use_container_width=True, key="logout_btn"):
            for key in ("role", "student", "messages", "asked", "summary", "active"):
                st.session_state.pop(key, None)
            _forget()
            st.rerun()

    if st.session_state.get("show_chats", True):
        chats = _chats(store, student)
        with st.container(border=True):
            if not chats:
                st.caption(_t("no_chats"))
            for item in chats:
                title = item.get("title") or _t("untitled")
                is_active = item["id"] == chat["id"]
                row_open, row_del = st.columns([6, 1])
                label = ("● " if is_active else "") + title[:34]
                if row_open.button(label, key="open_" + item["id"], use_container_width=True):
                    st.session_state["active"] = item["id"]
                    st.rerun()
                if row_del.button("X", key="del_" + item["id"]):
                    chats.remove(item)
                    if st.session_state.get("active") == item["id"]:
                        st.session_state.pop("active", None)
                    st.rerun()

    _doc_chip(chat)
    _toolbar(chat, api_key, model, student)
    st.divider()

    for turn in chat.get("messages", []):
        avatar = "🧑" if turn["role"] == "user" else "🩺"
        with st.chat_message(turn["role"], avatar=avatar):
            st.markdown(turn["content"])

    _credit()

    submitted = st.chat_input(
        _t("ask_placeholder"), accept_file="multiple",
        file_type=["pdf", "txt", "png", "jpg", "jpeg"], max_upload_size=25,
    )
    quick = st.session_state.pop("_quick", None)

    question = ""
    files = []
    if isinstance(submitted, str):
        question = submitted
    elif submitted is not None:
        question = (getattr(submitted, "text", "") or "").strip()
        files = list(getattr(submitted, "files", []) or [])

    note = ""
    for handle in files[:3]:
        fname = (handle.name or "").lower()
        if fname.endswith((".png", ".jpg", ".jpeg")):
            mime = "image/png" if fname.endswith(".png") else "image/jpeg"
            chat["doc"] = {"name": handle.name, "text": "",
                           "image": {"data": handle.getvalue(), "mime": mime}}
            note += "\U0001F4CE " + handle.name + "\n"
        else:
            text = _extract_text(handle)
            if text:
                chat["doc"] = {"name": handle.name, "text": text}
                note += "\U0001F4CE " + handle.name + "\n"
            else:
                st.warning(_t("upload_failed"))

    if quick and not question:
        question = quick
    if not question and note:
        question = _t("sum_doc_prompt")
    if not question:
        return
    shown = (note + "\n" + question).strip()

    if len(question) > MAX_INPUT_CHARS:
        st.warning(f"{MAX_INPUT_CHARS}")
        return

    mine = store["students"].get(student, 0)
    if mine >= store["limit"]:
        st.error(_t("limit_mine").format(limit=store["limit"]))
        return
    if store["count"] >= store.get("total_limit", 2000):
        st.error(_t("limit_site").format(limit=store.get("total_limit", 2000)))
        return
    if st.session_state.get("asked", 0) >= SESSION_LIMIT:
        st.error(_t("limit_session"))
        return

    if not chat["title"]:
        chat["title"] = question.strip()[:40]

    chat["messages"].append({"role": "user", "content": shown})
    with st.chat_message("user", avatar="🧑"):
        st.markdown(shown)

    with st.chat_message("assistant", avatar="🩺"):
        _doc = chat.get("doc") or {}
        answer = st.write_stream(
            ask_stream(question, chat["messages"][:-1], api_key, model,
                       _doc.get("text", ""), _doc.get("image"), student)
        )

    chat["messages"].append({"role": "assistant", "content": answer})
    st.session_state.asked = st.session_state.get("asked", 0) + 1

    _touch_member(store, student, "questions")
    store["count"] += 1
    store["total"] += 1
    store["students"][student] = store["students"].get(student, 0) + 1
    store["questions"].append({
        "student": student,
        "q": question[:160],
        "time": datetime.now().strftime("%H:%M"),
    })


def _admin_screen(model: str) -> None:
    store = _roll_day()
    _hero()
    st.subheader(_t("dash_title"))
    st.caption(_t("dash_sub"))

    members = store.setdefault("members", {})

    c1, c2, c3, c4 = st.columns(4)
    c1.metric(_t("m_customers"), str(len(members)))
    c2.metric(_t("m_today"), str(store["count"]))
    c3.metric(_t("m_students"), str(len(store["students"])))
    c4.metric(_t("m_limit"), str(store["limit"]) + " / " + str(store.get("total_limit", 2000)))
    st.caption(_t("counters_note"))

    tab_today, tab_customers = st.tabs([_t("tab_today"), _t("tab_customers")])

    with tab_today:
        days = store.setdefault("days", {})
        today_key = store["day"]
        options = [today_key] + sorted([d for d in days if d != today_key], reverse=True)
        picked = st.selectbox(_t("pick_day"), options, index=0)

        if picked == today_key:
            d_students = store.get("students", {})
            d_logins = store.get("logins", {})
            d_questions = store.get("questions", [])
        else:
            archived = days.get(picked, {})
            d_students = archived.get("students", {})
            d_logins = archived.get("logins", {})
            d_questions = archived.get("questions", [])

        st.caption(_t("day_note"))

        st.subheader(_t("settings"))
        col_a, col_b = st.columns(2)
        with col_a:
            new_limit = st.number_input(
                _t("new_limit"), min_value=1, max_value=500, value=int(store["limit"]), step=1,
            )
        with col_b:
            new_total = st.number_input(
                _t("new_total"), min_value=50, max_value=50000,
                value=int(store.get("total_limit", 2000)), step=100,
            )
        if st.button(_t("update"), use_container_width=True):
            store["limit"] = int(new_limit)
            store["total_limit"] = int(new_total)
            st.success(_t("updated"))
        st.caption(f'{_t("model_label")}: {model}')

        st.divider()
        st.subheader(_t("who_asked"))
        if d_students:
            rows = sorted(d_students.items(), key=lambda kv: kv[1], reverse=True)
            st.table([{_t("student_label"): name, _t("m_today"): n} for name, n in rows])
        else:
            st.caption(_t("no_one"))

        st.divider()
        st.subheader(_t("who_logged"))
        if d_logins:
            rows = sorted(d_logins.items(), key=lambda kv: kv[1].get("first", ""))
            st.table([{
                _t("student_label"): name,
                _t("first_login"): info.get("first", ""),
                _t("last_login"): info.get("last", ""),
                _t("login_count"): info.get("count", 1),
            } for name, info in rows])
        else:
            st.caption(_t("no_logins"))

        st.divider()
        st.subheader(_t("last_qs"))
        if d_questions:
            for item in reversed(d_questions[-30:]):
                st.write(f'- **{item["student"]}** ({item["time"]}): {item["q"]}')
        else:
            st.caption(_t("none_qs"))

        if picked == today_key:
            st.divider()
            if st.button(_t("reset_btn")):
                store["count"] = 0
                store["students"] = {}
                store["questions"] = []
                st.success(_t("reset_ok"))

    with tab_customers:
        st.subheader(_t("customers_title"))
        st.caption(_t("customers_sub"))
        if members:
            rows = sorted(members.items(), key=lambda kv: kv[1].get("last", ""), reverse=True)
            st.table([{
                _t("student_label"): name,
                _t("joined"): info.get("first", ""),
                _t("last_seen"): info.get("last", ""),
                _t("total_qs"): info.get("questions", 0),
                _t("total_logins"): info.get("logins", 0),
            } for name, info in rows])
        else:
            st.caption(_t("no_customers"))

    _credit()


def main() -> None:
    st.set_page_config(page_title="MAX AI", page_icon="📚", layout="centered",
                       initial_sidebar_state="expanded")
    st.markdown(CSS, unsafe_allow_html=True)

    st.session_state.setdefault("lang", "ar")

    api_key = _secret("GEMINI_API_KEY")
    if not api_key:
        st.error(
            "التطبيق لسه مش متظبط: مفيش مفتاح API.\n\n"
            "افتح Manage app ثم Settings ثم Secrets وحط:\n\n"
            'GEMINI_API_KEY = "المفتاح بتاعك"'
        )
        st.stop()

    model = _secret("GEMINI_MODEL", DEFAULT_MODEL) or DEFAULT_MODEL
    role = st.session_state.get("role")

    if not role:
        try:
            saved_user = st.query_params.get("u")
            saved_token = st.query_params.get("t")
        except Exception:
            saved_user, saved_token = None, None
        if saved_user and saved_token and saved_token == _token(saved_user):
            st.session_state["student"] = saved_user
            st.session_state["role"] = "student"
            st.session_state.setdefault("messages", [])
            st.session_state.setdefault("asked", 0)
            st.session_state.setdefault("summary", "")
            _store_now = _roll_day()
            _log_login(_store_now, saved_user)
            _touch_member(_store_now, saved_user, "logins")
            role = "student"

    if not role:
        _login_screen()
        st.stop()

    if role == "admin":
        with st.sidebar:
            _lang_switch()
            if st.button(_t("logout"), use_container_width=True):
                for key in ("role", "student", "messages", "asked", "summary"):
                    st.session_state.pop(key, None)
                st.rerun()
        _admin_screen(model)
        return

    _chat_screen(api_key, model, st.session_state.get("student", ""))


if __name__ == "__main__":
    main()
