from extractor import IFRSCard


def build_ifrs_markdown(card: IFRSCard) -> str:
    """بطاقة IFRS بنمط الأقسام العشرة. الحلول مخفية حتى تحاول (attempt-first)."""
    md = f"""# 📘 {card.standard_title}

## 1. التشبيه والهدف (Analogy & Purpose)
{card.analogy_and_purpose}

## 2. التاريخ والنطاق (History & Scope)
{card.history_and_scope}

## 3. التعريفات الأساسية (Key Definitions)
{card.key_definitions}

## 4. شروط الاعتراف (Recognition)
{card.recognition_rules}

## 5. القياس والنماذج (Measurement & Models)
{card.measurement_models}

## 6. المعالجة والقيود (Treatment & Journal Entries)
{card.treatment_and_journal_entries}

## 7. الفروق عن المعايير المرتبطة (Differences)
{card.differences_from_related_standards}

## 8. المثال الرقمي الشامل (Worked Example)
{card.worked_numerical_example}

## 9. الأخطاء الشائعة (Common Mistakes)
"""
    for i, m in enumerate(card.common_mistakes, 1):
        md += f"{i}. {m}\n"

    md += "\n## 10. اختبر نفسك (Quiz) — حاول أولاً ثم اكشف الحل\n"
    for i, q in enumerate(card.quiz, 1):
        md += (
            f"\n**سؤال {i}:** {q.question}\n\n"
            f"<details><summary>👁️ اكشف الحل بعد محاولتك</summary>\n\n"
            f"{q.model_answer}\n\n</details>\n"
        )
    return md
