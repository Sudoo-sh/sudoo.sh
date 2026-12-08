"""The e-mails of selling (sales/notify.py), added to catalog.MESSAGES. Each has an Arabic twin (key + "_ar") for
accounts and customers that use Arabic. Those marked branded go to the company's customers and carry its own name
and logo (sales/brand.py) instead of the panel's.

order_waiting         an order waits for a layer: to the members of that layer
order_returned        a layer returned an order, with the reason: to whoever entered it
order_ready           the Workspace a customer ordered is ready (branded; ORDERS_EMAIL_READY)
order_customer_returned, order_declined   an order the store sent was returned or cancelled: to its customer (branded;
                      ORDERS_EMAIL_RETURNED, ORDERS_EMAIL_DECLINED; the reason only with ORDERS_EMAIL_SHARE_REASON)
demo_requested        a customer asked for a demo: to the people who book demos (demos.manage)
demo_booked           the customer's confirmation: the booked time, with an .ics file (branded)
demo_assigned         the specialist booked for a demo, with the same .ics file
demo_reminder         before a booked demo (DEMO_REMINDER_HOURS): to the customer (branded) and the specialist
demo_cancelled        a booked demo was cancelled, with the reason (branded)
demo_ready            the demo instance made for a booked demo is ready: its address, when it ends, a note that
                      outgoing e-mail is off inside it, and a button to the Demos page (branded; DEMO_READY_EMAIL)
subscription_ending   a subscription ends soon (SUBSCRIPTION_REMINDER_DAYS, then daily): to the customer's head (branded)
subscription_ended    it ended: backed up, then the sold modules uninstalled or the instance paused (branded)
"""

from __future__ import annotations

from .catalog import LINK, Message, Placeholder

_NAME = Placeholder("name", "The first name of the person it is sent to", "Huda")
_SOLUTION = Placeholder("solution", "What was sold or will be shown", "Retail Starter")
_CUSTOMER = Placeholder("customer", "The customer company", "Acme Trading")
_LINK = Placeholder("link", "The page in the panel", "https://panel.example.com/orders", LINK)
_WHEN = Placeholder("when", "The booked time, in the panel's time zone", "Tuesday 02 December 2026, 10:00 Asia/Gaza")
_MINUTES = Placeholder("minutes", "How long it lasts, in minutes", 60)
_COMPANY = Placeholder("company", "The selling company's name", "Plum Partners")
_CONTACT = Placeholder("contact", "Who to contact at the selling company", "Sara Nassar (sales@plum.example)")

_ORDER = (_NAME, _SOLUTION, _CUSTOMER, Placeholder("layer", "The approval layer", "Finance"), _LINK)
_RETURNED = (*_ORDER, Placeholder("reason", "Why it was returned", "The payment did not arrive yet."),
             Placeholder("by", "Who returned it", "Karim Saleh"))  # fmt: skip
_REQUESTED = (_NAME, _SOLUTION, Placeholder("who", "Who asked", "Lena Brandt (lena@acme.example)"),
              Placeholder("preferred", "When they would like it", "Mornings next week"), _LINK)  # fmt: skip
_BOOKED = (_NAME, _SOLUTION, _WHEN, _MINUTES, Placeholder("specialist", "Who gives the demo", "Karim Saleh"), _COMPANY,
           _CONTACT)  # fmt: skip
_ASSIGNED = (_NAME, _SOLUTION, _WHEN, _MINUTES, Placeholder("who", "Who the demo is for", "Lena Brandt, Acme Trading"),
             _LINK)  # fmt: skip
_REMINDER = (_NAME, _SOLUTION, _WHEN, Placeholder("hours", "Hours until it starts", 24), _COMPANY)
_CANCELLED = (_NAME, _SOLUTION, _WHEN, Placeholder("reason", "Why it was cancelled", "The specialist is ill."), _COMPANY,
              _CONTACT)  # fmt: skip
_READY = (_NAME, _SOLUTION, Placeholder("demo_link", "The demo's address", "https://demo-retail-pos.example.com", LINK),
          Placeholder("expires", "When the demo ends (empty: it is kept)", "Tuesday 09 December 2026, 10:00"),
          _COMPANY, Placeholder("link", "The Demos page", "https://panel.example.com/demos", LINK))  # fmt: skip
_ENDING = (_NAME, _SOLUTION, Placeholder("ends", "When it ends (end of that day)", "Sunday 30 November 2026, 23:59"),
           Placeholder("days", "Days left, rounded up", 7), _COMPANY, _CONTACT)  # fmt: skip
_ENDED = (_NAME, _SOLUTION, Placeholder("ended", "When it ended", "Sunday 30 November 2026, 23:59"), _COMPANY, _CONTACT,
          Placeholder("link", "The client portal", "https://panel.example.com/subscriptions", LINK))  # fmt: skip

_CUSTOMER_ORDER = (_NAME, _SOLUTION, _COMPANY, _CONTACT,
                   Placeholder("workspace_link", "The address of the ready Workspace", "https://acme.example.com", LINK),
                   Placeholder("reason", "Why (empty unless the seller chose to share it)", "The payment did not arrive yet."),
                   Placeholder("signin_note", "How the customer first signs in (ORDERS_FIRST_SIGNIN; may be empty)", "Check your inbox for the invitation from your Odoo, where you set your password."))  # fmt: skip
_TO_CUSTOMER = "The client account of the order's customer"
_SELLERS = "The members of the layer the order waits for"
_SAME = "The same e-mail in Arabic."


def _m(key: str, name: str, description: str, recipients: str, kicker: str, preheader: str, subject: str, title: str,
       body: str, placeholders: tuple[Placeholder, ...], branded: bool = False) -> Message:  # fmt: skip
    return Message(key=key, name=name, description=description, recipients=recipients, kicker=kicker,
                   preheader=preheader, subject=subject, title=title, body=body, placeholders=placeholders,
                   branded=branded)  # fmt: skip


MESSAGES = (
    _m(
        "order_waiting",
        "Order waits for approval",
        "An order reached a layer of the approval chain.",
        _SELLERS,
        "Orders",
        "{{ solution }} for {{ customer }}",
        "Order to approve: {{ solution }} for {{ customer }}",
        "An order waits for you",
        "Hello {{ name }},\n\nThe order of **{{ customer }}** for **{{ solution }}** waits for the **{{ layer }}** "
        "layer. Approve it, or return it with a reason.\n\nNothing is installed before the last layer approves.\n\n"
        "[Open the order]({{ link }})",
        _ORDER,
    ),
    _m(
        "order_waiting_ar",
        "Order waits for approval (Arabic)",
        _SAME,
        _SELLERS,
        "الطلبات",
        "{{ solution }} لـ {{ customer }}",
        "طلب بانتظار الموافقة: {{ solution }} لـ {{ customer }}",
        "طلب بانتظارك",
        "مرحبًا {{ name }}،\n\nطلب **{{ customer }}** لـ **{{ solution }}** بانتظار مرحلة **{{ layer }}**. "
        "وافق عليه، أو أعده مع ذكر السبب.\n\nلا يُثبَّت شيء قبل موافقة المرحلة الأخيرة.\n\n"
        "[افتح الطلب]({{ link }})",
        _ORDER,
    ),
    _m(
        "order_returned",
        "Order returned",
        "A layer returned an order, with its reason.",
        "Whoever entered the order",
        "Orders",
        "{{ layer }}: {{ reason }}",
        "Order returned: {{ solution }} for {{ customer }}",
        "An order came back",
        "Hello {{ name }},\n\n{{ by }} returned the order of **{{ customer }}** for **{{ solution }}** at the "
        "**{{ layer }}** layer.\n\n**Why:** {{ reason }}\n\nCorrect what is needed and send it again.\n\n"
        "[Open the order]({{ link }})",
        _RETURNED,
    ),
    _m(
        "order_returned_ar",
        "Order returned (Arabic)",
        _SAME,
        "Whoever entered the order",
        "الطلبات",
        "{{ layer }}: {{ reason }}",
        "أُعيد الطلب: {{ solution }} لـ {{ customer }}",
        "عاد إليك طلب",
        "مرحبًا {{ name }}،\n\nأعاد {{ by }} طلب **{{ customer }}** لـ **{{ solution }}** في مرحلة **{{ layer }}**."
        "\n\n**السبب:** {{ reason }}\n\nصحّح ما يلزم وأرسله من جديد.\n\n[افتح الطلب]({{ link }})",
        _RETURNED,
    ),
    _m(
        "order_ready",
        "Order ready",
        "The Workspace a customer ordered is ready (ORDERS_EMAIL_READY).",
        _TO_CUSTOMER,
        "{{ company }}",
        "{{ solution }}",
        "Your Workspace is ready: {{ solution }}",
        "Your Workspace is ready",
        "Hello {{ name }},\n\nYour order of **{{ solution }}** is ready. Open it at "
        "[{{ workspace_link }}]({{ workspace_link }}).\n\n{{ signin_note }}\n\nNo password is sent by e-mail. If you "
        "need help signing in, contact {{ contact }}.",
        _CUSTOMER_ORDER,
        branded=True,
    ),
    _m(
        "order_ready_ar",
        "Order ready (Arabic)",
        _SAME,
        _TO_CUSTOMER,
        "{{ company }}",
        "{{ solution }}",
        "مساحة عملك جاهزة: {{ solution }}",
        "مساحة عملك جاهزة",
        "مرحبًا {{ name }}،\n\nطلبك لـ **{{ solution }}** جاهز. افتحه من "
        "[{{ workspace_link }}]({{ workspace_link }}).\n\n{{ signin_note }}\n\nلا تُرسل كلمة المرور بالبريد. إن احتجت "
        "مساعدة في تسجيل الدخول فتواصل مع {{ contact }}.",
        _CUSTOMER_ORDER,
        branded=True,
    ),
    _m(
        "order_customer_returned",
        "Order returned (customer)",
        "An order the store sent was returned by an approval layer (ORDERS_EMAIL_RETURNED). The reason only when "
        "ORDERS_EMAIL_SHARE_REASON is on.",
        _TO_CUSTOMER,
        "{{ company }}",
        "{{ solution }}",
        "About your order: {{ solution }}",
        "Your order needs a change",
        "Hello {{ name }},\n\nWe sent your order of **{{ solution }}** back for a change before we can go on. "
        "{{ reason }}\n\n{{ contact }} will be in touch.",
        _CUSTOMER_ORDER,
        branded=True,
    ),
    _m(
        "order_customer_returned_ar",
        "Order returned (customer, Arabic)",
        _SAME,
        _TO_CUSTOMER,
        "{{ company }}",
        "{{ solution }}",
        "بخصوص طلبك: {{ solution }}",
        "طلبك يحتاج إلى تعديل",
        "مرحبًا {{ name }}،\n\nأعدنا طلبك لـ **{{ solution }}** لإجراء تعديل قبل أن نتابع. {{ reason }}\n\n"
        "سيتواصل معك {{ contact }}.",
        _CUSTOMER_ORDER,
        branded=True,
    ),
    _m(
        "order_declined",
        "Order declined",
        "An order the store sent was cancelled by the seller (ORDERS_EMAIL_DECLINED). The reason only when "
        "ORDERS_EMAIL_SHARE_REASON is on.",
        _TO_CUSTOMER,
        "{{ company }}",
        "{{ solution }}",
        "Your order was not accepted: {{ solution }}",
        "We could not accept your order",
        "Hello {{ name }},\n\nWe could not accept your order of **{{ solution }}**. {{ reason }}\n\n"
        "{{ contact }} can tell you more.",
        _CUSTOMER_ORDER,
        branded=True,
    ),
    _m(
        "order_declined_ar",
        "Order declined (Arabic)",
        _SAME,
        _TO_CUSTOMER,
        "{{ company }}",
        "{{ solution }}",
        "لم نتمكن من قبول طلبك: {{ solution }}",
        "تعذّر قبول طلبك",
        "مرحبًا {{ name }}،\n\nلم نتمكن من قبول طلبك لـ **{{ solution }}**. {{ reason }}\n\n"
        "يستطيع {{ contact }} إخبارك بالمزيد.",
        _CUSTOMER_ORDER,
        branded=True,
    ),
    _m(
        "demo_requested",
        "Demo requested",
        "A customer asked for a demo; it waits in the queue.",
        "The people who book demos (demos.manage)",
        "Demos",
        "{{ who }}",
        "Demo requested: {{ solution }}",
        "Someone asks for a demo",
        "Hello {{ name }},\n\n**{{ who }}** asks for a demo of **{{ solution }}**.\n\n**Preferred:** {{ preferred }}"
        "\n\nBook a free specialist for it.\n\n[Open the demo requests]({{ link }})",
        _REQUESTED,
    ),
    _m(
        "demo_requested_ar",
        "Demo requested (Arabic)",
        _SAME,
        "The people who book demos (demos.manage)",
        "العروض",
        "{{ who }}",
        "طلب عرض: {{ solution }}",
        "طلب عرض جديد",
        "مرحبًا {{ name }}،\n\nيطلب **{{ who }}** عرضًا لـ **{{ solution }}**.\n\n**الموعد المفضّل:** {{ preferred }}"
        "\n\nاحجز له مختصًّا متاحًا.\n\n[افتح طلبات العروض]({{ link }})",
        _REQUESTED,
    ),
    _m(
        "demo_booked",
        "Demo booked",
        "The customer's confirmation of a booked demo, with a calendar file (.ics).",
        "The customer who asked",
        "{{ company }}",
        "{{ when }}",
        "Your demo of {{ solution }}: {{ when }}",
        "Your demo is booked",
        "Hello {{ name }},\n\nYour demo of **{{ solution }}** is booked for **{{ when }}** ({{ minutes }} minutes), "
        "with {{ specialist }}.\n\nThe attached file adds it to your calendar.\n\n"
        "> Need another time? Contact {{ contact }}.",
        _BOOKED,
        branded=True,
    ),
    _m(
        "demo_booked_ar",
        "Demo booked (Arabic)",
        _SAME,
        "The customer who asked",
        "{{ company }}",
        "{{ when }}",
        "عرض {{ solution }}: {{ when }}",
        "حُجز عرضك",
        "مرحبًا {{ name }}،\n\nحُجز عرض **{{ solution }}** لك في **{{ when }}** (لمدة {{ minutes }} دقيقة)، "
        "مع {{ specialist }}.\n\nيضيف الملف المرفق الموعد إلى تقويمك.\n\n> تحتاج موعدًا آخر؟ تواصل مع {{ contact }}.",
        _BOOKED,
        branded=True,
    ),
    _m(
        "demo_assigned",
        "Demo assigned to you",
        "A specialist was booked for a demo, with a calendar file (.ics).",
        "The specialist",
        "Demos",
        "{{ when }}",
        "Demo of {{ solution }} at {{ when }}",
        "You give a demo",
        "Hello {{ name }},\n\nYou give the demo of **{{ solution }}** for **{{ who }}** at **{{ when }}** "
        "({{ minutes }} minutes).\n\nThe attached file adds it to your calendar.\n\n[Open the booking]({{ link }})",
        _ASSIGNED,
    ),
    _m(
        "demo_assigned_ar",
        "Demo assigned to you (Arabic)",
        _SAME,
        "The specialist",
        "العروض",
        "{{ when }}",
        "عرض {{ solution }} في {{ when }}",
        "لديك عرض جديد",
        "مرحبًا {{ name }}،\n\nستقدّم عرض **{{ solution }}** لـ **{{ who }}** في **{{ when }}** "
        "(لمدة {{ minutes }} دقيقة).\n\nيضيف الملف المرفق الموعد إلى تقويمك.\n\n[افتح الحجز]({{ link }})",
        _ASSIGNED,
    ),
    _m(
        "demo_reminder",
        "Demo reminder",
        "A booked demo starts soon (DEMO_REMINDER_HOURS).",
        "The customer and the specialist",
        "{{ company }}",
        "{{ when }}",
        "Reminder: demo of {{ solution }} at {{ when }}",
        "Your demo is coming",
        "Hello {{ name }},\n\nThe demo of **{{ solution }}** starts at **{{ when }}**, in about {{ hours }} hours.",
        _REMINDER,
        branded=True,
    ),
    _m(
        "demo_reminder_ar",
        "Demo reminder (Arabic)",
        _SAME,
        "The customer and the specialist",
        "{{ company }}",
        "{{ when }}",
        "تذكير: عرض {{ solution }} في {{ when }}",
        "اقترب موعد العرض",
        "مرحبًا {{ name }}،\n\nيبدأ عرض **{{ solution }}** في **{{ when }}**، بعد نحو {{ hours }} ساعة.",
        _REMINDER,
        branded=True,
    ),
    _m(
        "demo_cancelled",
        "Demo cancelled",
        "A booked demo was cancelled, with the reason.",
        "The customer who asked",
        "{{ company }}",
        "{{ when }}",
        "Demo cancelled: {{ solution }}",
        "The demo is cancelled",
        "Hello {{ name }},\n\nThe demo of **{{ solution }}** on {{ when }} is cancelled.\n\n**Why:** {{ reason }}\n\n"
        "To choose another time, contact {{ contact }}.",
        _CANCELLED,
        branded=True,
    ),
    _m(
        "demo_cancelled_ar",
        "Demo cancelled (Arabic)",
        _SAME,
        "The customer who asked",
        "{{ company }}",
        "{{ when }}",
        "أُلغي العرض: {{ solution }}",
        "أُلغي العرض",
        "مرحبًا {{ name }}،\n\nأُلغي عرض **{{ solution }}** في {{ when }}.\n\n**السبب:** {{ reason }}\n\n"
        "لاختيار موعد آخر، تواصل مع {{ contact }}.",
        _CANCELLED,
        branded=True,
    ),
    _m(
        "demo_ready",
        "Demo ready",
        "The demo instance made for a booked demo is ready to use (DEMO_READY_EMAIL).",
        "The customer who asked, or the person who booked it",
        "{{ company }}",
        "{{ solution }}",
        "Your demo is ready: {{ solution }}",
        "Your demo is ready",
        "Hello {{ name }},\n\nYour demo of **{{ solution }}** is ready. Open it at [{{ demo_link }}]({{ demo_link }}).\n\n"
        "It is available until **{{ expires }}**.\n\n"
        "> Outgoing e-mail is turned off inside the demo: nothing it sends leaves it.\n\n"
        "[Open my demos]({{ link }})",
        _READY,
        branded=True,
    ),
    _m(
        "demo_ready_ar",
        "Demo ready (Arabic)",
        _SAME,
        "The customer who asked, or the person who booked it",
        "{{ company }}",
        "{{ solution }}",
        "عرضك جاهز: {{ solution }}",
        "عرضك جاهز",
        "مرحبًا {{ name }}،\n\nعرضك التجريبي لـ **{{ solution }}** جاهز. افتحه من [{{ demo_link }}]({{ demo_link }}).\n\n"
        "يبقى متاحًا حتى **{{ expires }}**.\n\n"
        "> البريد الصادر متوقف داخل العرض: لا تخرج منه أي رسالة.\n\n"
        "[افتح عروضي]({{ link }})",
        _READY,
        branded=True,
    ),
    _m(
        "subscription_ending",
        "Subscription ends soon",
        "A subscription ends soon: SUBSCRIPTION_REMINDER_DAYS before (a week, half a week), then every day.",
        "The head of the customer company",
        "{{ company }}",
        "Ends {{ ends }}",
        "{{ solution }} ends in {{ days }} days",
        "Your subscription ends soon",
        "Hello {{ name }},\n\nYour subscription to **{{ solution }}** ends on **{{ ends }}**, in {{ days }} days.\n\n"
        "At the end a backup is taken, then what it added is removed from your Odoo.\n\n"
        "To keep it, contact {{ contact }}.",
        _ENDING,
        branded=True,
    ),
    _m(
        "subscription_ending_ar",
        "Subscription ends soon (Arabic)",
        _SAME,
        "The head of the customer company",
        "{{ company }}",
        "ينتهي في {{ ends }}",
        "ينتهي {{ solution }} قريبًا (الأيام المتبقية: {{ days }})",
        "اشتراكك ينتهي قريبًا",
        "مرحبًا {{ name }}،\n\nينتهي اشتراكك في **{{ solution }}** في **{{ ends }}** (الأيام المتبقية: {{ days }}).\n\n"
        "عند الانتهاء تُؤخذ نسخة احتياطية، ثم يُزال ما أضافه إلى Odoo لديك.\n\n"
        "للإبقاء عليه، تواصل مع {{ contact }}.",
        _ENDING,
        branded=True,
    ),
    _m(
        "subscription_ended",
        "Subscription ended",
        "A subscription ended: a backup was taken, then the sold modules were uninstalled or the instance paused.",
        "The head of the customer company",
        "{{ company }}",
        "Ended {{ ended }}",
        "Your subscription to {{ solution }} " "ended",
        "Your subscription ended",
        "Hello {{ name }},\n\nYour subscription to **{{ solution }}** ended on {{ ended }}. A backup was taken "
        "first, so nothing is lost.\n\nTo continue, contact {{ contact }}.\n\n[Open your portal]({{ link }})",
        _ENDED,
        branded=True,
    ),
    _m(
        "subscription_ended_ar",
        "Subscription ended (Arabic)",
        _SAME,
        "The head of the customer company",
        "{{ company }}",
        "انتهى في {{ ended }}",
        "انتهى اشتراكك في {{ solution }}",
        "انتهى اشتراكك",
        "مرحبًا {{ name }}،\n\nانتهى اشتراكك في **{{ solution }}** في {{ ended }}. أُخذت نسخة احتياطية أولًا، "
        "فلم يضع شيء.\n\nللاستمرار، تواصل مع {{ contact }}.\n\n[افتح بوابتك]({{ link }})",
        _ENDED,
        branded=True,
    ),
)
