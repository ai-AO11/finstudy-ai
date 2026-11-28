import os
import time
from dataclasses import dataclass, field

from dotenv import load_dotenv
from google import genai
from google.genai import errors, types
from pydantic import BaseModel, Field

from weak_points import EVAL_INSTRUCTION

load_dotenv()

# ---------------------------------------------------------------------------
# الإعدادات (يمكنك تغيير اسم النموذج من ملف .env عبر GEMINI_MODEL بدون لمس الكود)
# ---------------------------------------------------------------------------
MODEL_NAME = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
MAX_RETRIES = 4
RETRYABLE_CODES = {429, 500, 502, 503, 504}
INLINE_PDF_LIMIT = 15 * 1024 * 1024  # أكبر من 15MB يُرفع عبر Files API
MAX_REVIEW_ROUNDS = 1                # جولة مراجعة وتصحيح واحدة للحفاظ على السرعة وحصة API

_client = None


def get_client() -> genai.Client:
    """إنشاء عميل Gemini مرة واحدة ومشاركته."""
    global _client
    if _client is None:
        _client = genai.Client()
    return _client


# ---------------------------------------------------------------------------
# هياكل البيانات (Structured Outputs)
# ---------------------------------------------------------------------------
class VocabItem(BaseModel):
    term_en: str = Field(description="المصطلح المالي أو المحاسبي بالإنجليزية")
    term_ar: str = Field(description="الترجمة المهنية الدقيقة بالعربية")
    definition_ar: str = Field(description="شرح مبسط لمعنى المصطلح في سياق الدرس")
    example_en: str = Field(description="جملة قصيرة بالإنجليزية توضح استخدام المصطلح مهنياً")


class QuizItem(BaseModel):
    question: str = Field(description="سؤال بالأرقام أو مفاهيمي (سيراه الطالب أولاً ليحاول قبل كشف الحل)")
    model_answer: str = Field(description="الحل النموذجي كاملاً بخطواته وقيوده، مع شرح سبب كل خطوة")


class IFRSCard(BaseModel):
    standard_title: str = Field(description="اسم ورقم المعيار بالإنجليزية والعربية")
    analogy_and_purpose: str = Field(
        description="1) تشبيه من الحياة اليومية بدون أي مصطلح محاسبي، ثم 2) المشكلة التي جاء المعيار ليحلها، شرحاً من الصفر لمن لا يعرف شيئاً"
    )
    history_and_scope: str = Field(
        description="نبذة تاريخية موجزة (ما سبق المعيار وسبب إصداره/تعديله) ونطاق التطبيق: ما يدخل فيه وما يُستثنى منه، مع مرجع الفقرة"
    )
    key_definitions: str = Field(
        description="جدول التعريفات الأساسية: المصطلح بالعربية (English) | الشرح المبسط | مثال رقمي صغير | المرجع في الملف"
    )
    recognition_rules: str = Field(
        description="شروط الاعتراف بصيغة شرطية (إذا تحقق كذا -> نعترف / لا نعترف) مع مثال رقمي صغير لكل شرط ومرجعه"
    )
    measurement_models: str = Field(
        description="القياس الأولي واللاحق، والنماذج أو الخيارات المتاحة (إن وُجدت) متى نستخدم كل منها، وما يذهب إلى P&L وما يذهب إلى OCI، مع مثال رقمي صغير ومرجع"
    )
    treatment_and_journal_entries: str = Field(
        description="المعالجة المحاسبية وقوالب القيود (Dr / Cr) بالإنجليزية مع شرح كل قيد بالعربية: لماذا هذا الطرف مدين وذاك دائن"
    )
    differences_from_related_standards: str = Field(
        description="جدول مقارنة مع أقرب المعايير المرتبطة (مثل IAS 16 و IAS 2 و IAS 38 حسب ما يناسب): أوجه الشبه والاختلاف ومتى يُطبَّق كل معيار. ما ليس في الملف يُعلَّم [خارج المصدر]"
    )
    worked_numerical_example: str = Field(
        description="حالة رقمية شاملة متعددة التواريخ (الشراء/الاعتراف، نهاية السنة الأولى، نهاية الثانية، التسوية أو البيع) مع جدول حسابات، القيود الكاملة، وأثرها على SOPL و SOFP"
    )
    common_mistakes: list[str] = Field(
        description="أهم 5 أخطاء حسابية أو مفاهيمية يقع فيها الطلاب، كل خطأ مع الصواب بجانبه ومثال رقمي مختصر"
    )
    quiz: list[QuizItem] = Field(
        description="5 أسئلة متدرجة الصعوبة (مفهومي، حسابي، قيود، حالة متكاملة بنمط DipIFR) كل منها بحل نموذجي"
    )
    vocabulary: list[VocabItem] = Field(description="أهم 12 مصطلحاً محاسبياً وردت في الملف")


class FPACard(BaseModel):
    topic_title: str = Field(description="عنوان الدرس أو النموذج المالي بالإنجليزية والعربية")
    executive_summary_rules: str = Field(
        description="الخلاصة العملية في 4 نقاط مركزة: متى نستخدم هذه الأداة وكيف نقرأ نتيجتها لاتخاذ قرار إداري"
    )
    excel_model_blueprint: str = Field(
        description="محاكاة جدول Excel عملي (صفوف 1-6 وأعمدة A, B, C, D) يوضح البيانات المدخلة والمعادلات الإنجليزية الحقيقية داخل الخلايا"
    )
    numerical_case_study: str = Field(
        description="دراسة حالة رقمية متكاملة (مثل تحليل التباين Budget vs Actual أو مقارنة سيناريوهات) مع جدول حسابات كامل بالأرقام والنسب"
    )
    hands_on_exercise: str = Field(
        description="تمرين تطبيقي بالأرقام لكي يحله المحلل بنفسه، متبوعاً بخطوات الحل والتفسير الإداري"
    )
    management_insights: list[str] = Field(description="أهم 3 توصيات عملية يقدمها محلل FP&A للإدارة بناءً على الأرقام")
    vocabulary: list[VocabItem] = Field(description="أهم 12 مصطلحاً مالياً وردت في الملف")


@dataclass
class ReviewReport:
    passed: bool = True
    rounds: int = 0
    issues: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# إعدادات المسارات (IFRS و FP&A)
# ---------------------------------------------------------------------------
@dataclass
class Track:
    schema: type
    generation_prompt: str
    review_focus: str
    role_desc: str


CURRENCY_RULE = "مهم للتنسيق: استخدم رمز العملة (USD) أو كلمة (دولار) بدلاً من رمز ($) في جميع الأرقام."

TRACKS = {
    "ifrs": Track(
        schema=IFRSCard,
        generation_prompt=f"""
        أنت مدرّس DipIFR خبير تشرح لمحاسب عربي يدرس المعيار لأول مرة، وهدفك أن يفهم المعيار ثم يطبّقه.
        اقرأ الملف المرفق والتزم به كمصدر وحيد للقواعد، وابنِ البطاقة بالترتيب المطلوب في الحقول:
        1. ابدأ بتشبيه من الحياة اليومية (بدون أي مصطلح محاسبي) ثم اشرح المشكلة التي جاء المعيار ليحلها.
        2. افترض أن القارئ لا يعرف شيئاً: عرّف كل مصطلح عند أول ظهور وانتقل من البسيط إلى المعقد.
        3. لكل مفهوم أو قاعدة مثال رقمي صغير بجانبه، ثم الحالة الرقمية الشاملة.
        4. المصطلحات: العربية أولاً مع الإنجليزية بين قوسين دائماً.
        5. المراجع: بعد كل قاعدة أو تعريف اكتب مرجعها في الملف بين قوسين مربعين مثل [ص. 12] أو [Para 15] إن وُجد. وما ليس في الملف وأضفته من معرفتك اكتب بجانبه [خارج المصدر] ولا تخلطه بالمصدر.
        6. اجعل كل قيد (Dr / Cr) متوازناً، وأرقام SOPL و SOFP مطابقة للقيود.
        7. {CURRENCY_RULE}
        """,
        review_focus="""
        - هل كل قيد يومي (Dr / Cr) متوازن؟
        - هل كل رقم في الأمثلة الصغيرة والحالة الشاملة صحيح عند إعادة حسابه؟
        - هل أرقام SOPL و SOFP تطابق مجموع القيود؟
        - هل الحلول النموذجية لأسئلة quiz صحيحة رقمياً ومحاسبياً؟
        """,
        role_desc="أنت مدرب عملي لشهادة ACCA DipIFR تساعد محاسباً عربياً على إتقان المعايير والقيود المحاسبية.",
    ),
    "fpa": Track(
        schema=FPACard,
        generation_prompt=f"""
        أنت مدير تخطيط وتحليل مالي (FP&A Manager) تدرب فريقك على التطبيق العملي لمنهج CFI.
        اقرأ الملف المرفق والتزم بالمعلومات الواردة فيه لبناء دليل تطبيقي بالأرقام ومعادلات Excel:
        1. ابتعد عن السرد النظري الطويل وركز على خطوات الحساب، جداول الأرقام، ودوال Excel الفعلية.
        2. ابنِ محاكاة واضحة لجدول Excel يوضح أسماء الخلايا والمعادلات الإنجليزية بداخلها.
        3. أبقِ المصطلحات المالية الإنجليزية وأسماء دوال Excel بالإنجليزية بين قوسين بجانب الشرح العربي.
        4. {CURRENCY_RULE}
        5. تأكد أن كل معادلة Excel تعطي فعلاً الرقم المكتوب بجانبها.
        """,
        review_focus="""
        - هل نتيجة كل معادلة Excel تطابق الرقم المكتوب؟
        - هل التباينات (Variances) والنسب المئوية محسوبة صحيحاً، مع الإشارة (مناسب/غير مناسب) الصحيحة؟
        - هل حل التمرين التطبيقي صحيح رقمياً؟
        """,
        role_desc="أنت مدير تخطيط وتحليل مالي (FP&A Manager) تدرب محللاً مالياً عربياً على النماذج المالية ومعادلات Excel.",
    ),
}


# ---------------------------------------------------------------------------
# أدوات الاتصال بـ Gemini والمعالجة
# ---------------------------------------------------------------------------
def _with_retry(call):
    """إعادة المحاولة عند أخطاء السيرفر المؤقتة (429/5xx) أو انقطاع الشبكة المحلي."""
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return call()
        except errors.APIError as e:
            if e.code in RETRYABLE_CODES and attempt < MAX_RETRIES:
                time.sleep(attempt * 6)
            else:
                raise
        except Exception:
            if attempt < MAX_RETRIES:
                time.sleep(attempt * 6)
            else:
                raise


def _response_text(response) -> str:
    """يجمع النص من أجزاء الرد (يعمل أيضاً مع code execution) ويفشل برسالة واضحة إن كان فارغاً."""
    text = ""
    if response.candidates and response.candidates[0].content and response.candidates[0].content.parts:
        text = "".join(p.text for p in response.candidates[0].content.parts if getattr(p, "text", None))
    if not text.strip():
        reason = response.candidates[0].finish_reason if response.candidates else "no candidates"
        raise RuntimeError(f"النموذج أعاد ردّاً فارغاً (السبب: {reason}). جرّب ملفاً أصغر أو أعد المحاولة.")
    return text


def _prepare_pdf(pdf_path: str):
    """يقرأ الملفات الصغيرة مباشرة، ويرفع الكبيرة (>15MB) عبر Files API."""
    client = get_client()
    if os.path.getsize(pdf_path) > INLINE_PDF_LIMIT:
        uploaded = client.files.upload(file=pdf_path)
        return uploaded, uploaded
    with open(pdf_path, "rb") as f:
        part = types.Part.from_bytes(data=f.read(), mime_type="application/pdf")
    return part, None


def _generate_card(pdf_part, prompt: str, schema):
    def call():
        response = get_client().models.generate_content(
            model=MODEL_NAME,
            contents=[pdf_part, prompt],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=schema,
                temperature=0.2,
            ),
        )
        if not response.text:
            raise RuntimeError("النموذج لم يُرجع محتوى (ربما حُجب الرد).")
        return schema.model_validate_json(response.text)

    return _with_retry(call)


def _review_card(card: BaseModel, track: Track) -> tuple[bool, list[str]]:
    """وكيل المراجع: يعيد حساب كل الأرقام بكود Python حقيقي للتحقق من الدقة."""
    card_json = card.model_dump_json(exclude={"vocabulary"}, indent=2)
    prompt = f"""
    أنت مراجع محاسبي صارم. فيما يلي بطاقة دراسية بصيغة JSON.
    استخدم أداة تنفيذ الكود (Python) لإعادة حساب كل الأرقام بدل الحساب الذهني، وافحص:
    {track.review_focus}

    صيغة الرد (التزم بها حرفياً):
    السطر الأول: VERDICT: PASS أو VERDICT: FAIL
    ثم إذا كان FAIL: كل خطأ في سطر مستقل يبدأ بـ "- " ويذكر مكان الخطأ والرقم الصحيح.
    لا تذكر أخطاء لغوية أو أسلوبية، فقط أخطاء الأرقام والتوازن والمعادلات.

    البطاقة:
    {card_json}
    """

    def call():
        return get_client().models.generate_content(
            model=MODEL_NAME,
            contents=prompt,
            config=types.GenerateContentConfig(
                tools=[types.Tool(code_execution=types.ToolCodeExecution())],
                temperature=0,
            ),
        )

    text = _response_text(_with_retry(call))
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    verdict_line = next((ln for ln in lines if ln.upper().startswith("VERDICT:")), "VERDICT: FAIL")
    passed = "PASS" in verdict_line.upper()
    issues = [ln[2:].strip() for ln in lines if ln.startswith("- ")]
    if not passed and not issues:
        issues = ["المراجع رفض البطاقة دون تفاصيل؛ راجع الأرقام يدوياً."]
    return passed, issues


def _process_pdf(pdf_path: str, track_key: str) -> tuple[BaseModel, ReviewReport]:
    track = TRACKS[track_key]
    pdf_part, uploaded = _prepare_pdf(pdf_path)
    try:
        card = _generate_card(pdf_part, track.generation_prompt, track.schema)
        report = ReviewReport()

        for round_no in range(1, MAX_REVIEW_ROUNDS + 1):
            report.rounds = round_no
            try:
                passed, issues = _review_card(card, track)
            except Exception as e:
                report.passed = False
                report.issues = [f"تعذّرت المراجعة الآلية: {e}"]
                return card, report

            if passed:
                report.passed, report.issues = True, []
                return card, report

            report.passed, report.issues = False, issues
            if round_no == MAX_REVIEW_ROUNDS:
                break

            fix_prompt = (
                track.generation_prompt
                + "\n\nالنسخة السابقة من البطاقة احتوت على الأخطاء التالية، أعد بناء البطاقة كاملة مع تصحيحها:\n"
                + "\n".join(f"- {i}" for i in issues)
            )
            card = _generate_card(pdf_part, fix_prompt, track.schema)

        return card, report
    finally:
        if uploaded is not None:
            try:
                get_client().files.delete(name=uploaded.name)
            except Exception:
                pass


def process_ifrs_pdf(pdf_path: str) -> tuple[IFRSCard, ReviewReport]:
    return _process_pdf(pdf_path, "ifrs")


def process_fpa_pdf(pdf_path: str) -> tuple[FPACard, ReviewReport]:
    return _process_pdf(pdf_path, "fpa")


# ---------------------------------------------------------------------------
# المدرب التفاعلي (مع دعم تتبع نقاط الضعف)
# ---------------------------------------------------------------------------
def ask_tutor(
    card_markdown: str,
    chat_history: list[dict],
    user_message: str,
    is_ifrs: bool,
    weak_hint: str = "",
) -> str:
    role_desc = TRACKS["ifrs" if is_ifrs else "fpa"].role_desc

    history_text = ""
    for msg in chat_history[-6:]:
        speaker = "المتدرب" if msg["role"] == "user" else "المدرب"
        history_text += f"{speaker}: {msg['content']}\n\n"

    prompt = f"""
    {role_desc}

    فيما يلي بطاقة الدرس التي يدرسها المتدرب حالياً:
    ---
    {card_markdown}
    ---
    {weak_hint}
    سجل المحادثة السابقة:
    {history_text}

    رسالة المتدرب الجديدة:
    {user_message}

    قواعد الرد:
    1. أجب باللغة العربية الواضحة والمبسطة مع إبقاء المصطلحات المحاسبية/المالية الإنجليزية وأسماء دوال Excel بالإنجليزية.
    2. إذا طلب المتدرب سؤالاً أو اختباراً، اعرض السؤال بالأرقام فقط **ولا تكتب الحل** حتى يجيب المتدرب بنفسه.
    3. إذا أرسل المتدرب حلاً (قيوداً أو أرقاماً)، قيّم إجابته بدقة: وضّح ما هو صحيح، وصحّح الأخطاء بلطف مع شرح السبب.
    4. {CURRENCY_RULE}
    {EVAL_INSTRUCTION}
    """

    def call():
        response = get_client().models.generate_content(
            model=MODEL_NAME,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.3),
        )
        return _response_text(response)

    return _with_retry(call)
