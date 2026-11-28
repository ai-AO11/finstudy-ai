import os
import re
import tempfile
import pandas as pd
import streamlit as st
import weak_points
from extractor import process_ifrs_pdf, process_fpa_pdf, ask_tutor, FPACard
from ifrs_markdown import build_ifrs_markdown

st.set_page_config(
    page_title="FinStudy AI | مساعدك المالي الذكي",
    page_icon="📊",
    layout="wide"
)

st.markdown("""
    <style>
    .rtl-box {
        direction: rtl;
        text-align: right;
        font-family: 'Segoe UI', Tahoma, Geneva, Verdana, sans-serif;
        line-height: 1.9;
        font-size: 16px;
        padding: 10px 15px;
    }
    .rtl-box h1, .rtl-box h2, .rtl-box h3 {
        color: #1E3A8A;
        margin-top: 20px;
    }
    .rtl-box table {
        direction: rtl;
        width: 100%;
        border-collapse: collapse;
        margin: 15px 0;
    }
    .rtl-box th, .rtl-box td {
        text-align: right;
        padding: 8px 12px;
        border: 1px solid #CBD5E1;
    }
    .rtl-box details {
        background-color: #F8FAFC;
        border: 1px solid #CBD5E1;
        border-radius: 6px;
        padding: 10px 14px;
        margin: 8px 0 18px 0;
    }
    .rtl-box summary {
        cursor: pointer;
        font-weight: 600;
        color: #1E3A8A;
    }
    </style>
""", unsafe_allow_html=True)

MASTER_EXCEL = "Master_Finance_Vocab.xlsx"
IFRS_DIR = os.path.join("cards", "IFRS")
FPA_DIR = os.path.join("cards", "FPA")
os.makedirs(IFRS_DIR, exist_ok=True)
os.makedirs(FPA_DIR, exist_ok=True)


def clean_filename(name: str) -> str:
    return re.sub(r'[\\/*?:"<>|]', "", name).strip()[:60]


def sanitize_markdown(text: str) -> str:
    """تُستخدم عند العرض فقط لمنع Streamlit من تفسير ($) كمعادلة رياضية LaTeX تحذف المسافات"""
    return re.sub(r'(?<!\\)\$', r'\$', text)


def build_fpa_markdown(card: FPACard) -> str:
    md = f"""# 📈 {card.topic_title}

## 1. الخلاصة التطبيقية والهدف الإداري (Executive Action Rules)
{card.executive_summary_rules}

## 2. مخطط بناء النموذج على Excel (Excel Model & Formulas)
{card.excel_model_blueprint}

## 3. دراسة حالة رقمية وتحليل الجداول (Numerical Case Study)
{card.numerical_case_study}

## 4. تمرين تطبيقي مع الحل (Hands-On Practice Exercise)
{card.hands_on_exercise}

## 5. توصيات وقراءة النتائج للإدارة (Management Insights)
"""
    for idx, insight in enumerate(card.management_insights, 1):
        md += f"{idx}. {insight}\n"
    return md


def update_excel_sheet(vocab_list, title: str, sheet_name: str) -> pd.DataFrame:
    new_rows = [
        {
            "Topic / Standard": title,
            "English Term": item.term_en,
            "Arabic Translation": item.term_ar,
            "Explanation (AR)": item.definition_ar,
            "Context Example (EN)": item.example_en
        }
        for item in vocab_list
    ]
    new_df = pd.DataFrame(new_rows)

    all_sheets = {}
    if os.path.exists(MASTER_EXCEL):
        excel_file = pd.ExcelFile(MASTER_EXCEL)
        for s_name in excel_file.sheet_names:
            all_sheets[s_name] = pd.read_excel(MASTER_EXCEL, sheet_name=s_name)

    if sheet_name in all_sheets:
        combined = pd.concat([all_sheets[sheet_name], new_df], ignore_index=True)
        combined.drop_duplicates(subset=["Topic / Standard", "English Term"], keep="last", inplace=True)
        all_sheets[sheet_name] = combined
    else:
        all_sheets[sheet_name] = new_df

    with pd.ExcelWriter(MASTER_EXCEL, engine="openpyxl") as writer:
        for s_name, df_data in all_sheets.items():
            df_data.to_excel(writer, sheet_name=s_name, index=False)

    return new_df


def send_message_to_tutor(user_text: str, is_ifrs_mode: bool):
    track = "ifrs" if is_ifrs_mode else "fpa"
    st.session_state["chat_history"].append({"role": "user", "content": user_text})
    reply = ask_tutor(
        card_markdown=st.session_state["active_md"],
        chat_history=st.session_state["chat_history"][:-1],
        user_message=user_text,
        is_ifrs=is_ifrs_mode,
        weak_hint=weak_points.prompt_hint(track),
    )
    clean_reply, ev = weak_points.extract_eval(reply)
    if ev:
        weak_points.record(track, ev["topic"], ev["correct"], ev["mistake"])
    st.session_state["chat_history"].append({"role": "assistant", "content": clean_reply})


# --- الشريط الجانبي ---
with st.sidebar:
    st.title("🧭 اختر مسار الدراسة")
    selected_mode = st.radio(
        "المسار النشط حالياً:",
        ["📘 مسار معايير IFRS (ACCA)", "📈 مسار التخطيط المالي FP&A (CFI)"]
    )
    is_ifrs = "IFRS" in selected_mode
    current_track = "ifrs" if is_ifrs else "fpa"
    st.divider()

    # فتح البطاقات المحفوظة مسبقاً
    st.subheader("📂 البطاقات المحفوظة")
    active_dir = IFRS_DIR if is_ifrs else FPA_DIR
    saved_files = [f for f in os.listdir(active_dir) if f.endswith(".md")]

    if saved_files:
        chosen_saved = st.selectbox("اختر بطاقة جاهزة للتدريب:", saved_files)
        if st.button("📖 فتح البطاقة للتدريب", use_container_width=True):
            with open(os.path.join(active_dir, chosen_saved), "r", encoding="utf-8") as f:
                st.session_state["active_md"] = f.read()
            st.session_state["active_filename"] = chosen_saved
            st.session_state["chat_history"] = []
            st.session_state.pop("review_report", None)

            sheet = "IFRS_Vocab" if is_ifrs else "FPA_Vocab"
            if os.path.exists(MASTER_EXCEL) and sheet in pd.ExcelFile(MASTER_EXCEL).sheet_names:
                st.session_state["active_vocab"] = pd.read_excel(MASTER_EXCEL, sheet_name=sheet)
            else:
                st.session_state["active_vocab"] = pd.DataFrame()
            st.rerun()
    else:
        st.caption("لا توجد بطاقات محفوظة في هذا المسار بعد.")

    st.divider()

    # القاموس الموحد
    st.subheader("📚 القاموس المالي الموحد")
    if os.path.exists(MASTER_EXCEL):
        xl = pd.ExcelFile(MASTER_EXCEL)
        if "IFRS_Vocab" in xl.sheet_names:
            st.write(f"• مصطلحات IFRS: **{len(pd.read_excel(MASTER_EXCEL, sheet_name='IFRS_Vocab'))}** مصطلح")
        if "FPA_Vocab" in xl.sheet_names:
            st.write(f"• مصطلحات FP&A: **{len(pd.read_excel(MASTER_EXCEL, sheet_name='FPA_Vocab'))}** مصطلح")

        with open(MASTER_EXCEL, "rb") as f:
            st.download_button(
                label="📥 تحميل ملف Excel (بالتبويبين)",
                data=f,
                file_name=MASTER_EXCEL,
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                use_container_width=True
            )
    else:
        st.info("سيتم إنشاء ملف Excel بتبويبين منفصلين بمجرد تحليل أول ملف.")

    st.divider()

    # نقاط الضعف المسجلة
    st.subheader("🎯 نقاط ضعفي")
    weak_list = weak_points.top_weak(current_track)
    if weak_list:
        for w in weak_list:
            st.write(f"• **{w['topic']}** (أخطاء: {w['wrong']} | صح: {w['right']})")
            if w.get("last_mistake"):
                st.caption(f"آخر ملاحظة: {w['last_mistake']}")
        if st.button("🗑️ تصفير نقاط الضعف", use_container_width=True):
            weak_points.clear(current_track)
            st.rerun()
    else:
        st.caption("لا توجد نقاط ضعف مسجلة بعد.")


# --- المحتوى الرئيسي ---
if is_ifrs:
    st.markdown("<div class='rtl-box'><h1>📘 مسار المعايير الدولية (ACCA DipIFR)</h1><p>ارفع ملف PDF لأي معيار محاسبي لبناء بطاقة شرح متكاملة من الصفر مع القيود والاختبارات.</p></div>", unsafe_allow_html=True)
else:
    st.markdown("<div class='rtl-box'><h1>📈 مسار التخطيط والتحليل المالي (CFI FP&A)</h1><p>ارفع ملف PDF لأي درس مالي لاستخراج المعادلات، دوال Excel، والتدرب على التحليل الإداري.</p></div>", unsafe_allow_html=True)

uploaded_pdf = st.file_uploader("ارفع ملف الدرس (PDF)", type=["pdf"], key=selected_mode)

if uploaded_pdf is not None:
    if st.button("🚀 تحليل الملف وبناء البطاقة", type="primary"):
        tmp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
        temp_path = tmp.name
        try:
            tmp.write(uploaded_pdf.getbuffer())
            tmp.close()

            safe_name = clean_filename(uploaded_pdf.name.replace(".pdf", ""))

            with st.spinner("جاري تحليل الملف ومراجعة الأرقام والقيود بكود Python..."):
                if is_ifrs:
                    card, review = process_ifrs_pdf(temp_path)
                    md_text = build_ifrs_markdown(card)
                    vocab_df = update_excel_sheet(card.vocabulary, card.standard_title, "IFRS_Vocab")
                    save_path = os.path.join(IFRS_DIR, f"{safe_name}_IFRS.md")
                else:
                    card, review = process_fpa_pdf(temp_path)
                    md_text = build_fpa_markdown(card)
                    vocab_df = update_excel_sheet(card.vocabulary, card.topic_title, "FPA_Vocab")
                    save_path = os.path.join(FPA_DIR, f"{safe_name}_FPA.md")

                with open(save_path, "w", encoding="utf-8") as f:
                    f.write(md_text)

                st.session_state["active_md"] = md_text
                st.session_state["active_vocab"] = vocab_df
                st.session_state["active_filename"] = os.path.basename(save_path)
                st.session_state["review_report"] = review
                st.session_state["chat_history"] = []

            st.rerun()
        except Exception as e:
            st.error(f"حدث خطأ: {e}")
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)


# --- عرض حالة المراجع الآلي والتبويبات ---
if "active_md" in st.session_state:
    if "chat_history" not in st.session_state:
        st.session_state["chat_history"] = []

    if "review_report" in st.session_state:
        rev = st.session_state["review_report"]
        if rev.passed:
            st.success("✅ اجتازت البطاقة تدقيق المراجع المحاسبي الآلي (تم التحقق من توازن القيود وصحة الأرقام).")
        else:
            st.warning("⚠️ المراجع الآلي سجّل ملاحظات على الأرقام، يُنصح بمراجعتها:\n" + "\n".join(f"- {i}" for i in rev.issues))

    st.divider()
    col1, col2 = st.columns([3, 1])
    with col2:
        st.download_button(
            label="📄 تحميل البطاقة (.md)",
            data=st.session_state["active_md"].encode("utf-8"),
            file_name=st.session_state["active_filename"],
            mime="text/markdown",
            use_container_width=True
        )

    tab1, tab2, tab3 = st.tabs([
        "📑 البطاقة التعليمية",
        "🔤 المصطلحات المستخرجة",
        "💬 اسأل المدرب وتدرّب"
    ])

    with tab1:
        st.markdown(f"<div class='rtl-box'>\n\n{sanitize_markdown(st.session_state['active_md'])}\n\n</div>", unsafe_allow_html=True)

    with tab2:
        if not st.session_state["active_vocab"].empty:
            st.dataframe(st.session_state["active_vocab"], use_container_width=True, hide_index=True)
        else:
            st.info("لا توجد مصطلحات معروضة حالياً.")

    with tab3:
        st.markdown("<div class='rtl-box'><h3>🎓 جلسة التدريب والمناقشة التفاعلية</h3><p>اطلب سؤالاً عملياً لتحله بنفسك، أو اسأل عن أي نقطة غير واضحة في البطاقة.</p></div>", unsafe_allow_html=True)

        b_col1, b_col2, b_col3 = st.columns(3)
        if is_ifrs:
            if b_col1.button("🎯 أعطني سؤالاً عملياً (بدون حل)", use_container_width=True):
                with st.spinner("جاري تجهيز السؤال..."):
                    send_message_to_tutor("أعطني سؤالاً عملياً قصيراً بالأرقام على هذا المعيار لأحله بنفسي، ولا تكتب الحل الآن.", True)
                    st.rerun()
            if b_col2.button("✍️ اختبرني في القيود (Dr/Cr)", use_container_width=True):
                with st.spinner("جاري تجهيز الحالة..."):
                    send_message_to_tutor("أعطني حالة محاسبية قصيرة واطلب مني كتابة القيود المحاسبية (Dr / Cr) لها دون أن تكتب الحل.", True)
                    st.rerun()
            if b_col3.button("💡 بسّط لي المثال الرقمي", use_container_width=True):
                with st.spinner("جاري التبسيط..."):
                    send_message_to_tutor("اشرح لي المثال الرقمي الموجود في البطاقة خطوة بخطوة بلغة أبسط كأنني أراه لأول مرة.", True)
                    st.rerun()
        else:
            if b_col1.button("🎯 أعطني مسألة تحليلية (بدون حل)", use_container_width=True):
                with st.spinner("جاري تجهيز المسألة..."):
                    send_message_to_tutor("أعطني مسألة مالية قصيرة بالأرقام على هذا الدرس لأحلها بنفسي، ولا تكتب الحل الآن.", False)
                    st.rerun()
            if b_col2.button("📗 اختبرني في معادلات Excel", use_container_width=True):
                with st.spinner("جاري تجهيز الاختبار..."):
                    send_message_to_tutor("اسألني عن دالة Excel المناسبة أو المعادلة المطلوبة لحساب هذا النموذج دون أن تكشف الإجابة.", False)
                    st.rerun()
            if b_col3.button("💡 كيف أشرح النتيجة للإدارة؟", use_container_width=True):
                with st.spinner("جاري الصياغة..."):
                    send_message_to_tutor("كيف أقدم نتائج هذا التحليل لمديري المالي في اجتماع عمل باللغة الإنجليزية مع ترجمتها العربية؟", False)
                    st.rerun()

        if weak_list:
            if st.button("🎯 اختبرني في أضعف نقاطي المسجلة", use_container_width=True):
                with st.spinner("جاري تجهيز اختبار مخصص لنقاط ضعفك..."):
                    send_message_to_tutor(
                        "اختبرني بسؤال عملي قصير بالأرقام يركز على أضعف نقاطي المسجلة المرتبطة بهذا الدرس، ولا تكتب الحل الآن.",
                        is_ifrs,
                    )
                    st.rerun()

        st.divider()

        for msg in st.session_state["chat_history"]:
            with st.chat_message(msg["role"]):
                st.markdown(f"<div class='rtl-box'>\n\n{sanitize_markdown(msg['content'])}\n\n</div>", unsafe_allow_html=True)

        with st.form("tutor_form", clear_on_submit=True):
            user_input = st.text_area(
                "اكتب سؤالك هنا، أو اكتب حلك للقيود والمعادلات ليصححه لك المدرب:",
                height=90,
                placeholder="مثال: Dr Biological Asset 10,000 / Cr Cash 10,000 ... أو: ما الفرق بين التكلفة التاريخية والقيمة العادلة هنا؟"
            )
            col_send, col_clear = st.columns([4, 1])
            submitted = col_send.form_submit_button("إرسال للمدرب 📤", type="primary", use_container_width=True)
            cleared = col_clear.form_submit_button("مسح المحادثة 🗑️", use_container_width=True)

            if cleared:
                st.session_state["chat_history"] = []
                st.rerun()

            if submitted and user_input.strip():
                with st.spinner("المدرب يراجع رسالتك..."):
                    send_message_to_tutor(user_input.strip(), is_ifrs)
                    st.rerun()
                    