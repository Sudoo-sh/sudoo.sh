"""The Arabic of the alerts, invitations, access requests, plugin notices and the test e-mail (catalog.py has the
English). Which one is sent: accounts.language_of(address), the reader's own language or DEFAULT_LANGUAGE."""

from __future__ import annotations

from .catalog import _SAMPLE_ALERTS_AR, _arabic, lines_block

_ALERTS = "> تصلك هذه الرسالة لأن التنبيهات تُرسل إليك (الإعدادات، التنبيهات)."
_EXPIRES = "الجمعة 21 نوفمبر 2026، 09:41 UTC"
_DOMAIN_REASON = "تعذّر على جهة إصدار الشهادات الوصول إلى \u2066erp.client.com\u2069 عبر http."

MESSAGES = (
    _arabic(
        "invitation",
        kicker="دعوة",
        preheader="اختر كلمة مرورك وتكون قد دخلت",
        subject="يدعوك {{ inviter }} إلى Sudoo.sh",
        title="يريدك {{ inviter }} ضمن الفريق.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "يدعوك {{ inviter }} إلى لوحة Sudoo.sh، حيث تُبنى بيئات Odoo لفريقك وتُختبر وتُطلق. اختر كلمة مرورك "
            "وتكون قد دخلت.\n\n"
            "[اقبل الدعوة]({{ link }})\n\n"
            "يعمل الرابط مرة واحدة. إن انتهت صلاحيته فاطلب من {{ inviter }} رابطًا جديدًا.\n\n"
            "> لم تتوقع هذه الدعوة؟ اترك هذه الرسالة. لا يحدث شيء ما لم يُفتح الرابط."
        ),
        facts=(
            ("الدعوة من", "{{ inviter }}"),
            ("دورك", "{{ role }}"),
            ("اللوحة", "{{ panel_host }}"),
            ("يعمل الرابط حتى", "{{ expires }}"),
        ),
        samples={"role": "مطوّر", "expires": _EXPIRES},
    ),
    _arabic(
        "access_request_confirm",
        kicker="طلب وصول",
        preheader="أكّد عنوانك فيصل طلبك إلى مسؤول",
        subject="أكّد طلبك لحساب في Sudoo.sh",
        title="بقيت خطوة واحدة: أكّد عنوانك.",
        body=(
            "أهلًا {{ name }}،\n\n"
            "طلب أحدهم حسابًا في لوحة Sudoo.sh هذه بهذا العنوان. إن كنت أنت فأكّد ذلك هنا، ثم يقرر مسؤول.\n\n"
            "[أكّد عنواني]({{ link }})\n\n"
            "يعمل الرابط مرة واحدة، حتى {{ expires }}.\n\n"
            "> **لست أنت؟** اترك هذه الرسالة. لا يحدث شيء ما لم تضغط الزر."
        ),
        samples={"expires": _EXPIRES},
    ),
    _arabic(
        "access_request_admin",
        kicker="طلب وصول",
        preheader="أكّد عنوانه وينتظر ردك",
        subject="يطلب {{ requester }} حسابًا في Sudoo.sh",
        title="هناك من يود الانضمام.",
        body=(
            "أكّد {{ requester }} عنوانه ويطلب حسابًا.\n\n"
            "[راجع الطلب]({{ link }})\n\n"
            "إن وافقت، تصله دعوة بالدور الذي تختاره. وإن رفضت، يبقى السبب في القائمة."
        ),
        samples={},
    ),
    _arabic(
        "sub_address_flagged",
        kicker="الحسابات",
        preheader="يشترك {{ account }} و{{ base }} في صندوق بريد واحد",
        subject="عنوان فرعي: {{ account }}",
        title="عنوانان وصندوق بريد واحد.",
        body=(
            "يستخدم {{ account }} عنوان بريد فرعيًا، وتصل رسائله إلى صندوق **{{ base }}** نفسه.\n\n"
            "يعمل الحساب كالمعتاد. تجده في صفحة الحسابات، ضمن العناوين الفرعية.\n\n"
            "[راجع الحسابات]({{ link }})"
        ),
        samples={},
    ),
    _arabic(
        "alert",
        kicker="{{ kind }}",
        preheader="{{ alert_text }}",
        subject="Sudoo.sh - {{ kind }}: {{ alert_title }}",
        title="{{ alert_title }}",
        body=(
            "{{ alert_text }}\n\n"
            "{{ hint }}\n\n"
            "{{ details }}\n\n"
            "تكرر ذلك {{ repeats }}.\n\n"
            "[افتح Sudoo.sh]({{ link }})\n\n" + _ALERTS
        ),
        samples={
            "kind": "تنبيه",
            "alert_title": _SAMPLE_ALERTS_AR[0]["title"],
            "alert_text": "البيئة \u2066shop-main\u2069 لا تجيب منذ 5 دقائق.",
            "hint": "أعد تشغيلها من صفحتها.",
            "details": lines_block(["فشلت عند: تشغيل Odoo", "بدأها: \u2066omar\u2069"], arabic=True),
            "repeats": "3 مرات",
        },
    ),
    _arabic(
        "certificate_failed",
        kicker="النطاقات المخصّصة",
        preheader="{{ reason }}",
        subject="تنبيه من Sudoo.sh: لا شهادة للنطاق {{ domain }}",
        title="لم يحصل {{ domain }} على شهادته.",
        body=(
            "تعذّر إصدار شهادة **{{ domain }}** (البيئة {{ instance }}) أو تجديدها:\n\n"
            "{{ reason }}\n\n"
            "تعيد اللوحة المحاولة من تلقاء نفسها وتنتظر مدة أطول كل مرة. لتساعدها، تحقق من سجل DNS للنطاق ومن أن "
            "المنفذين 80 و443 في الخادم مفتوحان، ثم اضغط «افحص الآن» في تبويب النطاقات في البيئة.\n\n"
            "[افتح النطاقات]({{ link }})\n\n" + _ALERTS
        ),
        samples={"reason": _DOMAIN_REASON},
    ),
    _arabic(
        "certificate_expiring",
        kicker="النطاقات المخصّصة",
        preheader="تنتهي في {{ expires }}",
        subject="تنبيه من Sudoo.sh: تنتهي شهادة {{ domain }} في {{ expires }}",
        title="تنتهي شهادة {{ domain }} قريبًا.",
        body=(
            "تنتهي شهادة **{{ domain }}** (البيئة {{ instance }}) في **{{ expires }}**، ولم تُجدَّد بعد:\n\n"
            "{{ reason }}\n\n"
            "بعد ذلك اليوم تحذّر المتصفحات الزوار وترفض فتح البيئة عبر هذا النطاق. تواصل اللوحة المحاولة. عالج ما "
            "يذكره السبب، ثم اضغط «افحص الآن» في تبويب النطاقات في البيئة.\n\n"
            "[افتح النطاقات]({{ link }})\n\n" + _ALERTS
        ),
        samples={"expires": "2 ديسمبر 2026", "reason": f"لم تُجدَّد بعد: {_DOMAIN_REASON}"},
    ),
    _arabic(
        "offsite_failed",
        kicker="النسخ الخارجية",
        preheader="{{ reason }}",
        subject="تنبيه من Sudoo.sh: فشلت النسخة الخارجية للبيئة {{ instance }}",
        title="فشلت نسخة خارجية للبيئة {{ instance }}.",
        body=(
            "نسختك الاحتياطية على الخادم سليمة، أما نسختها خارجه فلا: **{{ instance }}** ({{ copy }}).\n\n"
            "{{ reason }}\n\n"
            "إن رفض التخزين النسخة، فتحقق من إعدادات النسخ الخارجية واضغط «اختبار الاتصال» (الإعدادات، النسخ "
            "الاحتياطية).\n\n"
            "وإن فشل فحص نسخة، فقد غُيّرت أو أُزيلت من مكان التخزين ({{ storage }}). لا تستعدها، وتحقق ممن يستطيع "
            "الكتابة فيه.\n\n"
            "[افتح النسخ الاحتياطية]({{ link }})\n\n" + _ALERTS
        ),
        samples={"reason": "رفض التخزين حفظ النسخة: لا يحق لمفتاح الوصول ذلك."},
    ),
    _arabic(
        "offsite_missing",
        kicker="النسخ الخارجية",
        preheader="آخر نسخة: {{ last_copy }}",
        subject="تنبيه من Sudoo.sh: لا نسخة خارجية حديثة للبيئة {{ instance }}",
        title="لا نسخة خارجية حديثة للبيئة {{ instance }}.",
        body=(
            "لم تنجح أي نسخة خارجية لبيئة الإنتاج **{{ instance }}** منذ مدة. الحد بالساعات: {{ hours }}. آخر نسخة: "
            "{{ last_copy }}.\n\n"
            "لو فُقد الخادم الآن لفُقدت معه أحدث نسخها. تحقق من أن النسخ اليومي يعمل وأن التخزين يقبل النسخ "
            "(الإعدادات، النسخ الاحتياطية، «اختبار الاتصال»).\n\n"
            "[افتح النسخ الاحتياطية]({{ link }})\n\n" + _ALERTS
        ),
        samples={},
    ),
    _arabic(
        "plugin_notice",
        kicker="الإضافات",
        preheader="{{ notice_text }}",
        subject="{{ notice_title }}",
        title="{{ notice_title }}",
        body=("{{ notice_text }}\n\n" "[افتح الإضافات]({{ plugins_link }})"),
        samples={
            "notice_title": "ينتهي ترخيص \u2066Backup to S3\u2069 قريبًا",
            "notice_text": "ينتهي ترخيص \u2066Backup to S3\u2069 في 25 نوفمبر 2026. جدّده على "
            "\u2066app.sudoo.sh\u2069 لتبقى تعمل.",
        },
    ),
    _arabic(
        "test",
        kicker="إعدادات البريد",
        preheader="إعدادات بريدك صحيحة",
        subject="بريد Sudoo.sh يعمل",
        title="إنه يعمل.",
        body=(
            "تقرأ رسالة تجريبية من لوحة Sudoo.sh، فإعدادات بريدك صحيحة. ستصل رموز تسجيل الدخول وكل الرسائل الأخرى مثل "
            "هذه.\n\n"
            "أُرسلت عبر **{{ server }}**.\n\n"
            "[افتح Sudoo.sh]({{ panel_link }})"
        ),
        samples={},
    ),
)
