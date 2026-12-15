"""Generate a comprehensive, conversational first-person Persian Word report
(IE_P2_Presentation_Report_FA.docx) explaining the entire Project 2 journey
for presentation prep and study.
"""

import pathlib
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT_DOCX = ROOT / "IE_P2_Presentation_Report_FA.docx"

FONT_FA = "Vazirmatn"
FONT_CODE = "Consolas"

COLOR_PRIMARY = RGBColor(0x0D, 0x7A, 0x6F)   # Deep Teal
COLOR_DARK = RGBColor(0x15, 0x20, 0x24)      # Obsidian Slate
COLOR_MUTED = RGBColor(0x56, 0x67, 0x6E)     # Muted Slate
COLOR_CORAL = RGBColor(0xB8, 0x3D, 0x1D)     # Accent Coral

HEX_PRIMARY = "0D7A6F"
HEX_PRIMARY_SOFT = "E6F5F3"
HEX_CALLOUT_QA = "FDF2EC"
HEX_CALLOUT_QA_BORDER = "D84E2A"
HEX_CALLOUT_WHY = "EEF6FB"
HEX_CALLOUT_WHY_BORDER = "1C6EA4"
HEX_CODE_BG = "F4F6F7"
HEX_CODE_BORDER = "B8C7CC"
HEX_TABLE_ALT = "F8FAF9"
HEX_BORDER = "D4DEDC"


def set_run_font(run, font_name=FONT_FA, size_pt=10.5, bold=False, color=COLOR_DARK, rtl=True):
    run.bold = bold
    run.font.size = Pt(size_pt)
    run.font.name = font_name
    run.font.color.rgb = color
    rPr = run._r.get_or_add_rPr()
    rFonts = rPr.find(qn("w:rFonts"))
    if rFonts is None:
        rFonts = OxmlElement("w:rFonts")
        rPr.insert(0, rFonts)
    for attr in ("ascii", "hAnsi", "cs", "eastAsia"):
        rFonts.set(qn(f"w:{attr}"), font_name)
    for existing in rPr.findall(qn("w:rtl")):
        rPr.remove(existing)
    if rtl:
        rPr.append(OxmlElement("w:rtl"))


def set_para_rtl(para, rtl=True):
    pPr = para._p.get_or_add_pPr()
    for existing in pPr.findall(qn("w:bidi")):
        pPr.remove(existing)
    if rtl:
        pPr.append(OxmlElement("w:bidi"))
        para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    else:
        para.alignment = WD_ALIGN_PARAGRAPH.LEFT


def set_para_shading_and_border(para, fill_hex, border_side="right", border_hex=HEX_PRIMARY, border_sz="18"):
    pPr = para._p.get_or_add_pPr()
    pPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))
    pPr.append(
        parse_xml(
            f'<w:pBdr {nsdecls("w")}>'
            f'<w:{border_side} w:val="single" w:sz="{border_sz}" w:space="8" w:color="{border_hex}"/>'
            f"</w:pBdr>"
        )
    )


def set_table_rtl(table):
    tblPr = table._tbl.tblPr
    if tblPr.find(qn("w:bidiVisual")) is None:
        tblPr.append(OxmlElement("w:bidiVisual"))
    tblPr.append(
        parse_xml(
            f'<w:tblBorders {nsdecls("w")}>'
            f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{HEX_BORDER}"/>'
            f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{HEX_PRIMARY}"/>'
            f'<w:left w:val="none"/><w:right w:val="none"/>'
            f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{HEX_BORDER}"/>'
            f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{HEX_BORDER}"/>'
            f"</w:tblBorders>"
        )
    )


def shade_cell(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))
    tcPr.append(
        parse_xml(
            f'<w:tcMar {nsdecls("w")}>'
            f'<w:top w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/>'
            f'<w:left w:w="110" w:type="dxa"/><w:right w:w="110" w:type="dxa"/>'
            f"</w:tcMar>"
        )
    )


def add_title_block(doc):
    p = doc.add_paragraph()
    set_para_rtl(p, True)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run("گزارش‌کار کامل و راهنمای ارائه پروژه دوم مهندسی اینترنت")
    set_run_font(r, FONT_FA, 18, bold=True, color=COLOR_PRIMARY, rtl=True)

    p2 = doc.add_paragraph()
    set_para_rtl(p2, True)
    p2.paragraph_format.space_before = Pt(0)
    p2.paragraph_format.space_after = Pt(8)
    r2 = p2.add_run("طراحی و پیاده‌سازی سامانه توزیع‌شده مقاوم در برابر اختلال برای مدیریت رخدادهای اضطراری — از صفر تا ارائه")
    set_run_font(r2, FONT_FA, 10.5, bold=False, color=COLOR_MUTED, rtl=True)

    p3 = doc.add_paragraph()
    set_para_rtl(p3, True)
    p3.paragraph_format.space_after = Pt(12)
    set_para_shading_and_border(p3, HEX_PRIMARY_SOFT, "right", HEX_PRIMARY, "20")
    r3 = p3.add_run(
        "این گزارش رو دقیقاً به ترتیب کاری که توی پروژه دوم انجام دادیم نوشتم؛ با لحن ساده و خودمونی که هم برای مرور قبل از جلسه ارائه عالی باشه و هم دقیقاً بدونم هر بخش چطور پیاده‌سازی شده، چه فایل‌هایی داره، چرا هر تصمیم مهندسی رو گرفتیم و جلوی ارزیاب (TA) چطور تستش کنم و توضیحش بدم."
    )
    set_run_font(r3, FONT_FA, 9.8, color=COLOR_DARK, rtl=True)


def add_h1(doc, text):
    p = doc.add_paragraph()
    set_para_rtl(p, True)
    p.paragraph_format.space_before = Pt(14)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.keep_with_next = True
    pPr = p._p.get_or_add_pPr()
    pPr.append(parse_xml(f'<w:pBdr {nsdecls("w")}><w:bottom w:val="single" w:sz="8" w:space="3" w:color="{HEX_PRIMARY}"/></w:pBdr>'))
    r = p.add_run(text)
    set_run_font(r, FONT_FA, 13.5, bold=True, color=COLOR_PRIMARY, rtl=True)


def add_h2(doc, text):
    p = doc.add_paragraph()
    set_para_rtl(p, True)
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.keep_with_next = True
    r = p.add_run(text)
    set_run_font(r, FONT_FA, 11.2, bold=True, color=COLOR_DARK, rtl=True)


def add_body(doc, text, bold_prefix=None):
    p = doc.add_paragraph()
    set_para_rtl(p, True)
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(5)
    p.paragraph_format.line_spacing = 1.32
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        set_run_font(rb, FONT_FA, 10.2, bold=True, color=COLOR_DARK, rtl=True)
    r = p.add_run(text)
    set_run_font(r, FONT_FA, 10.2, bold=False, color=COLOR_DARK, rtl=True)
    return p


def add_bullet(doc, lead, text):
    p = doc.add_paragraph()
    set_para_rtl(p, True)
    p.paragraph_format.left_indent = Cm(0.2)
    p.paragraph_format.right_indent = Cm(0.45)
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(3.5)
    p.paragraph_format.line_spacing = 1.28
    rb = p.add_run("•  " + lead)
    set_run_font(rb, FONT_FA, 10.0, bold=True, color=COLOR_PRIMARY, rtl=True)
    rt = p.add_run(text)
    set_run_font(rt, FONT_FA, 10.0, bold=False, color=COLOR_DARK, rtl=True)


def add_code_block(doc, title, code_text):
    if title:
        pt = doc.add_paragraph()
        set_para_rtl(pt, True)
        pt.paragraph_format.space_before = Pt(5)
        pt.paragraph_format.space_after = Pt(2)
        pt.paragraph_format.keep_with_next = True
        r = pt.add_run(title)
        set_run_font(r, FONT_FA, 9.5, bold=True, color=COLOR_MUTED, rtl=True)

    p = doc.add_paragraph()
    set_para_rtl(p, False)
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.line_spacing = 1.15
    set_para_shading_and_border(p, HEX_CODE_BG, "left", HEX_CODE_BORDER, "12")
    r = p.add_run(code_text.strip())
    set_run_font(r, FONT_CODE, 8.6, bold=False, color=COLOR_DARK, rtl=False)


def add_callout(doc, title, items, kind="why"):
    fill = HEX_CALLOUT_WHY if kind == "why" else HEX_CALLOUT_QA
    bhex = HEX_CALLOUT_WHY_BORDER if kind == "why" else HEX_CALLOUT_QA_BORDER
    tcolor = RGBColor(0x12, 0x52, 0x7A) if kind == "why" else COLOR_CORAL

    pt = doc.add_paragraph()
    set_para_rtl(pt, True)
    pt.paragraph_format.space_before = Pt(7)
    pt.paragraph_format.space_after = Pt(2)
    pt.paragraph_format.keep_with_next = True
    set_para_shading_and_border(pt, fill, "right", bhex, "18")
    rt = pt.add_run(title)
    set_run_font(rt, FONT_FA, 10.4, bold=True, color=tcolor, rtl=True)

    for idx, (head, body) in enumerate(items):
        p = doc.add_paragraph()
        set_para_rtl(p, True)
        p.paragraph_format.space_before = Pt(1)
        p.paragraph_format.space_after = Pt(6 if idx == len(items) - 1 else 2.5)
        p.paragraph_format.line_spacing = 1.26
        set_para_shading_and_border(p, fill, "right", bhex, "18")
        rh = p.add_run(head + ": ")
        set_run_font(rh, FONT_FA, 9.7, bold=True, color=COLOR_DARK, rtl=True)
        rb = p.add_run(body)
        set_run_font(rb, FONT_FA, 9.7, bold=False, color=COLOR_DARK, rtl=True)


def add_table(doc, headers, rows, col_widths_cm=None, ltr_cols=None):
    ltr_cols = set(ltr_cols or ())
    table = doc.add_table(rows=len(rows) + 1, cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_rtl(table)

    hdr_cells = table.rows[0].cells
    for c_idx, htext in enumerate(headers):
        shade_cell(hdr_cells[c_idx], HEX_PRIMARY)
        p = hdr_cells[c_idx].paragraphs[0]
        set_para_rtl(p, True)
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(2)
        r = p.add_run(htext)
        set_run_font(r, FONT_FA, 9.3, bold=True, color=RGBColor(0xFF, 0xFF, 0xFF), rtl=True)

    for r_idx, row_vals in enumerate(rows):
        cells = table.rows[r_idx + 1].cells
        bg = HEX_TABLE_ALT if r_idx % 2 == 1 else "FFFFFF"
        for c_idx, val in enumerate(row_vals):
            shade_cell(cells[c_idx], bg)
            p = cells[c_idx].paragraphs[0]
            is_ltr = c_idx in ltr_cols
            set_para_rtl(p, not is_ltr)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.line_spacing = 1.15
            r = p.add_run(val)
            set_run_font(
                r,
                FONT_CODE if is_ltr else FONT_FA,
                8.5 if is_ltr else 9.2,
                color=COLOR_DARK,
                rtl=not is_ltr,
            )

    if col_widths_cm:
        for row in table.rows:
            for i, w in enumerate(col_widths_cm):
                row.cells[i].width = Cm(w)

    sp = doc.add_paragraph()
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def build_report():
    doc = Document()
    for section in doc.sections:
        section.top_margin = Cm(1.8)
        section.bottom_margin = Cm(1.8)
        section.left_margin = Cm(1.8)
        section.right_margin = Cm(1.8)

    add_title_block(doc)

    # =========================================================================
    # CHAPTER 1: BIG PICTURE
    # =========================================================================
    add_h1(doc, "۱. داستان کلی پروژه چیه و از کجا شروع کردیم؟")
    add_body(
        doc,
        "توی پروژه اول، ما زیرساخت شبکه سه تا مرکز (بیمارستان اول، بیمارستان دوم و مرکز فرماندهی) رو با سه تا روتر مثلثی R1، R2 و R3، مسیریابی پویای RIPv2 و آدرس‌دهی VLSM توی رنج 10.40.0.0/24 بالا آورده بودیم؛ به‌طوری که اگر لینک مستقیم یکی از بیمارستان‌ها به مرکز فرماندهی قطع می‌شد، بعد از همگرایی RIPv2 ترافیک از مسیر جایگزین (از طریق بیمارستان دیگه) رد می‌شد.",
    )
    add_body(
        doc,
        "توی پروژه دوم اومدیم روی همون زیرساخت آماده، یک سامانه واقعی و مقاوم در برابر اختلال در لایه کاربرد (Application Layer) ساختیم. یعنی چی؟ یعنی فقط کافی نبود دو تا برنامه با سوکت به هم سلام‌علیک کنن؛ سیستم باید طوری طراحی می‌شد که وسط قطعی لینک، کرش ناگهانی سرور، تکه‌تکه شدن یا چسبیدن پیام‌های TCP، گم شدن دیتاگرم‌های UDP، کش قدیمی DNS یا حتی انتقال کل سرویس از مرکز فرماندهی به بیمارستان دوم، هیچ گزارشی گم نشه، هیچ عملیاتی دو بار اجرا نشه و هیچ‌وقت به دروغ به کاربر نگه «موفق شد» وقتی واقعاً مطمئن نیست.",
    )

    add_h2(doc, "نقشه نودها و آدرس‌دهی ما توی توپولوژی")
    add_table(
        doc,
        ["نود در GNS3", "آدرس IP", "دروازه (Gateway)", "نقش دقیقش در پروژه دوم"],
        [
            ["WebServer\n(مرکز فرماندهی)", "10.40.0.58/29", "10.40.0.57 (R3)", "سرور اصلی TCP (پورت 9100) + فرستنده دستورالعمل‌های UDP + سرور Parent Authoritative DNS برای دامنه emergency.test"],
            ["HTTPclient\n(بیمارستان A)", "10.40.0.4/27", "10.40.0.1 (R1)", "کلاینت TCP بیمارستان اول + گیرنده UDP (پورت 9200) + Caching DNS Resolver (Unbound روی 10.40.0.4:53)"],
            ["HTTPclientB\n(بیمارستان B)", "10.40.0.36/28", "10.40.0.33 (R2)", "کلاینت TCP بیمارستان دوم + گیرنده UDP (پورت 9200) + سرور Child Authoritative DNS برای hospital-b.emergency.test + سرور جایگزین TCP در زمان انتقال"],
            ["EXTpc\n(شبکه بیرونی)", "198.51.100.2/30", "198.51.100.1 (R3)", "میزبان شبیه‌سازی‌شده شبکه بیرونی پشت NAT/PAT روتر R3"],
            ["روترهای R1، R2، R3", "10.40.0.64/30\n.68/30 و .72/30", "مثلثی با RIPv2", "روترهای کانتینری FRR 10.3؛ لینک مستقیم R1–R3 روی eth0↔eth0، لینک R2–R3 روی eth0↔eth1 و لینک R1–R2 روی eth1↔eth1"],
        ],
        col_widths_cm=[3.2, 2.8, 3.0, 8.2],
        ltr_cols={1, 2},
    )

    # =========================================================================
    # CHAPTER 2: PHASE 0 - INFRASTRUCTURE & DASHBOARD
    # =========================================================================
    add_h1(doc, "۲. فاز صفر: چطور محیط لاب، ایمیج‌ها و داشبورد رو آماده کردیم؟")
    add_body(
        doc,
        "به جای اینکه برای هر برنامه یک ماشین مجازی سنگین بسازیم، توی فایل پروژه GNS3 (که الان نسخه قابل‌حملش توی lab/IE-P2-Lab.gns3project هست، با ۱۷ نود و ۱۷ لینک) روترها رو با ایمیج Docker به اسم monet-ie-router:1 (دارای FRR 10.3) و هر چهار سیستم لینوکسی رو با ایمیج monet-ie-linux:2 بالا آوردیم.",
    )
    add_bullet(
        doc,
        "چرا ایمیج monet-ie-linux:2 رو ساختیم؟ ",
        "توی ایمیج پایه پروژه اول (monet-ie-linux:1) سرویس‌های DNS و ابزارهای تشخیصی نبودن. ما با docker/Dockerfile.linux بسته‌های bind9، bind9-utils، bind9-dnsutils (برای dig و nslookup)، unbound، sqlite3، procps، netcat-openbsd و openssh-client رو نصب کردیم تا هر کانتینر سبک و کامل باشه.",
    )
    add_bullet(
        doc,
        "راه‌اندازی خودکار سرویس‌ها موقع بوت کانتینر: ",
        "توی کانتینرها فایل /etc/network/interfaces طوری تنظیم شده که بعد از بالا اومدن شبکه، اسکریپت /lab/start-services.sh رو صدا بزنه. این فایل روی هر کانتینر اول /etc/resolv.conf رو تنظیم می‌کنه روی nameserver 10.40.0.4 (تا هیچ‌کس به فایل hosts تکیه نکنه)، و بعد سرویس DNS و سرویس TCP یا UDP مربوط به همون نود رو خودکار استارت می‌کنه.",
    )
    add_bullet(
        doc,
        "داشبورد MedNet Ops (پوشه dashboard/): ",
        "برای اینکه روز ارائه و موقع تست، مدام بین ۶ تا پنجره کنسول سرگردان نشیم، یک داشبورد وب روی GNS3 VM ساختیم که با Start-Dashboard.cmd روی http://127.0.0.1:38120/ باز میشه. توی dashboard/packets.py براش دی‌کدر اختصاصی نوشتیم که علاوه بر IP/TCP/UDP/ARP/RIP، بسته‌های DNS، پروتکل خودمون روی TCP:9100 (با برچسب INCIDENT) و دیتاگرم‌های UDP:9200 (با برچسب ALERT) رو هم زنده رمزگشایی و نمایش میده. توی dashboard/static/guide.js هم دکمه‌های آماده Quick Commands گذاشتیم که هر سناریو رو بشه با یک کلیک اجرا کرد.",
    )
    add_bullet(
        doc,
        "رفع خطاهای محیطی ویندوز و قابل‌حمل کردن لانچرها: ",
        "موقع آوردن پروژه روی سیستم جدید چند تا گیر واقعی ویندوز رو برطرف کردیم: مسیر GNS3 VM داخل OneDrive رو در scripts/find-env.ps1 اضافه کردیم (همراه با تشخیص خودکار IP از روی MAC در ARP)، مشکل compute_id روی نودهای داکر رو به \"vm\" برگردوندیم، در scripts/install-dashboard-vm.ps1 میانبر خالی WindowsApps\\python.exe رو دور زدیم تا از tar.exe استفاده کنه، در scripts/sync-dashboard-env.ps1 با tr -d '\\r' خطای CRLF فایل env رو حذف کردیم، و در scripts/cleanup-windows.ps1 صبر ۲۵ ثانیه‌ای گذاشتیم تا gns3server و GNS3 VM موقع ری‌استارت تمیز بسته بشن و پورت 3080 گیر نکنه.",
    )

    # =========================================================================
    # CHAPTER 3: PHASE 1 - DNS
    # =========================================================================
    add_h1(doc, "۳. فاز اول: چطور ساختار سلسله‌مراتبی DNS رو طراحی و پیاده کردیم؟")
    add_body(
        doc,
        "اولین اصل داک پروژه این بود که هیچ برنامه‌ای حق نداره IP مقصد رو توی کد هاردکد کنه یا از فایل /etc/hosts تقلب کنه؛ همه‌چیز باید از مسیر DNS خصوصی (بدون وابستگی به اینترنت عمومی) حل بشه. پس اومدیم سه تا نقش مجزا روی سه سیستم گذاشتیم:",
    )
    add_bullet(doc, "۱. Parent Authoritative روی WebServer (10.40.0.58): ", "با نرم‌افزار BIND9 (فایل‌های dns/parent/) دامنه اصلی emergency.test رو مدیریت می‌کنه. بازگشتی بودن (recursion) روش خاموشه تا نقش سرور Authoritative خالص داشته باشه.")
    add_bullet(doc, "۲. Child Authoritative روی HTTPclientB (10.40.0.36): ", "باز هم با BIND9 (فایل‌های dns/child/) مسئول واقعی زیردامنه واگذارشده hospital-b.emergency.test هست. رکوردهای node و backup فقط توی فایل Zone همین سرور تعریف شدن، نه توی سرور مرکز فرماندهی!")
    add_bullet(doc, "۳. Caching Resolver روی HTTPclient (10.40.0.4): ", "با نرم‌افزار Unbound (فایل‌های dns/resolver/unbound.conf) نقش Resolver کش‌کننده رو برای کل شبکه بازی می‌کنه.")

    add_h2(doc, "چطور مطمئن شدیم Delegation واقعیه و تقلب نشده؟")
    add_body(
        doc,
        "توی تنظیمات Parent (dns/parent/db.emergency.test)، برای زیردامنه hospital-b فقط یک رکورد NS به اسم ns1.hospital-b.emergency.test و یک رکورد Glue از نوع A به آدرس 10.40.0.36 گذاشتیم (تا حلقه وابستگی نشه). از اون طرف توی unbound.conf روی Resolver هم فقط و فقط یک stub-zone برای دامنه مادر emergency.test به آدرس 10.40.0.58 دادیم و اسم بیمارستان دوم رو اصلاً توی Resolver ننوشتیم! بنابراین وقتی کسی از Resolver آدرس node.hospital-b.emergency.test رو می‌پرسه، Resolver میره پیش Parent (10.40.0.58)، Parent یک پاسخ Referral میده (ANSWER=0، ولی توی AUTHORITY میگه برو از ns1.hospital-b بپرس و توی ADDITIONAL آدرس Glue یعنی 10.40.0.36 رو میده)، و Resolver خودش مستقیم میره سراغ 10.40.0.36 و جواب نهایی رو با پرچم Authoritative [AA] می‌گیره.",
    )

    add_h2(doc, "جدول رکوردهای DNS و دلیل انتخاب TTLها")
    add_table(
        doc,
        ["نام کامل", "نوع", "TTL", "مقدار", "چرا این شکلی تنظیم شده؟"],
        [
            ["emergency.test", "SOA / NS", "90s\n(Neg: 30s)", "ns1.emergency.test.", "عدد Minimum توی SOA همون ۳۰ ثانیه‌ست که تعیین می‌کنه پاسخ منفی NXDOMAIN چند ثانیه توی کش بمونه."],
            ["center.emergency.test\nhospital-a.emergency.test", "A", "90s", "10.40.0.58\n10.40.0.4", "هویت فیزیکی سیستم مرکز فرماندهی و بیمارستان اول."],
            ["dispatch.emergency.test\nreports.emergency.test", "CNAME", "30s", "center.emergency.test.\ndispatch.emergency.test.", "نام منطقی سرویس؛ TTL رو ۳۰ ثانیه گذاشتیم تا هنگام انتقال سرویس (بخش ۱۲) تغییرش سریع دیده بشه."],
            ["hospital-b.emergency.test\nns1.hospital-b.emergency.test", "NS\nA (Glue)", "90s", "ns1.hospital-b...\n10.40.0.36", "واگذاری واقعی زیردامنه به سرور بیمارستان دوم."],
            ["node.hospital-b.emergency.test\nbackup.hospital-b.emergency.test", "A", "90s", "10.40.0.36", "فقط در Zone بیمارستان B هستن؛ اولی هویت سیستم و دومی نقش سرور جایگزینه."],
            ["ttl-alias → ttl-target / ttl-alt", "CNAME / A", "30s / 90s", "10.40.0.58 / .4", "رکوردهای آزمایشی بخش ۵.۶ برای مقایسه انقضای مستقل CNAME (۳۰ ثانیه) و A (۹۰ ثانیه)."],
        ],
        col_widths_cm=[4.2, 1.7, 1.8, 3.6, 5.9],
        ltr_cols={0, 1, 2, 3},
    )

    add_callout(
        doc,
        "ترفندهای مهم Unbound و اسکریپت کنترلی dns-ctl.sh",
        [
            ("چرا local-zone: \"test.\" nodefault و module-config: \"iterator\" گذاشتیم؟", "چون پسوند .test طبق استاندارد اینترنتی رزرو شده و Unbound به‌صورت پیش‌فرض بدون پرس‌وجو NXDOMAIN میده؛ همچنین بدون ماژول iterator می‌ره سراغ کلیدهای DNSSEC ریشه اینترنت که توی شبکه خصوصی وجود نداره."),
            ("چرا prefetch: no و serve-expired: no و infra-host-ttl: 5؟", "طبق داک، Prefetch و Serve-Stale نباید رفتار TTL رو مبهم کنن. تنظیم infra-host-ttl: 5 هم باعث میشه وقتی سرور DNS بیمارستان دوم در سناریو ۱۴ خاموش و دوباره روشن شد، Resolver مثل حالت پیش‌فرض ۹۰۰ ثانیه (۱۵ دقیقه) اون رو خراب فرض نکنه و ظرف ۵ ثانیه خودکار بازیابی بشه."),
            ("ابزار آماده dns-ctl.sh چیکار می‌کنه؟", "روی هر سه نود با /lab/dns/dns-ctl.sh می‌تونیم بدون ویرایش دستی فایل‌ها کارهایی مثل switch-to-backup، switch-to-primary، ttl-cname-alt، ttl-a-change، neg-add، flush و dump-cache رو با یک دستور اجرا کنیم."),
        ],
        kind="why",
    )

    # =========================================================================
    # CHAPTER 4: PHASE 2 - TCP PROTOCOL
    # =========================================================================
    add_h1(doc, "۴. فاز دوم: سامانه TCP مدیریت رخدادها (پورت ۹۱۰۰)")
    add_body(
        doc,
        "توی این بخش، برنامه ثبت و پیگیری گزارش‌ها رو از صفر با سوکت خالص پایتون (socket.SOCK_STREAM روی پورت 9100، بدون هیچ وب‌سرور یا REST API) توی پوشه app/ پیاده کردیم. این فایل‌ها روی هر سه میزبان هستن، ولی سرویس سرور به‌طور پیش‌فرض فقط روی WebServer روشنه و روی HTTPclientB خاموش نگه‌داشته شده تا هم‌زمان دو تا سرور روی دیتابیس جداگانه ننویسن.",
    )

    add_h2(doc, "چطور مشکل مرز پیام‌ها (Message Framing) و هم‌زمانی TCP رو حل کردیم؟")
    add_body(
        doc,
        "همون‌طور که توی داک تأکید شده، TCP پیام‌محور نیست و فقط یک جریان بایت (Byte Stream) تحویل میده؛ یعنی ممکنه نصف یک پیام بیاد، یا دو سه تا پیام بچسبن به هم و یکجا بیان. ما توی app/protocol.py یک قالب مشخص گذاشتیم: اول یک هدر ۴ بایتی unsigned big-endian (با struct.pack('>I', N)) که طول دقیق پیام رو به بایت میگه (حداقل ۱ و حداکثر ۱ مگابایت = 1,048,576 بایت)، و پشتش دقیقاً N بایت JSON با کدگذاری UTF-8.",
    )
    add_bullet(
        doc,
        "بافر مستقل برای هر اتصال (FrameBuffer): ",
        "توی app/tcp_server.py هر کلاینتی که وصل میشه یک Thread اختصاصی و یک FrameBuffer جداگانه می‌گیره. پس اگر بیمارستان A نصف پیامش رو بفرسته و کانکشن رو باز نگه داره، سرور اصلاً معطلش نمی‌مونه و هم‌زمان درخواست‌های بیمارستان B رو فوری جواب میده (سناریو ۲).",
    )
    add_bullet(
        doc,
        "تفکیک خطای محتوایی از خرابی Framing: ",
        "اگر هدر ۴ بایتی سالم باشه (پس مرز پیام مشخصه) ولی داخل JSON خراب باشه یا نوع پیام ناشناخته باشه، سرور اون پیام رو رد می‌کنه، یک فریم ERROR برمی‌گردونه و کانکشن رو باز نگه می‌داره تا پیام‌های معتبر بعدی روی همون اتصال سالم پردازش بشن. اما اگر خود هدر طول نامعتبر باشه (صفر یا بزرگ‌تر از 1 MiB)، دیگه مرز پیام‌های بعدی قابل تشخیص نیست؛ پس سرور خطای FRAME_TOO_LARGE میده و فقط همون یک کانکشن رو تمیز می‌بنده (سناریو ۳).",
    )

    add_h2(doc, "ماشین حالت، شناسه درخواست (request_id) و جلوگیری از تکرار")
    add_body(
        doc,
        "هر گزارش یک incident_id داره که هویت خود رخداده، و وضعیتش فقط حق داره به ترتیب RECEIVED → IN_PROGRESS → RESOLVED جلو بره (هر پرش یا برگشتی با خطای INVALID_TRANSITION رد میشه و داده قبلی دست‌نخورده می‌مونه). اما هر عملیات شبکه‌ای که کلاینت می‌فرسته یک request_id یکتا هم داره که اگر ارتباط قطع شد و کلاینت تلاش مجدد کرد، دقیقاً با همون request_id اولیه بفرسته.",
    )
    add_bullet(
        doc,
        "پشتیبانی کامل از ۵ حالت جدول ۷.۶ در SQLite (app/storage.py): ",
        "توی یک فایل دیتابیس SQLite با حالت WAL و synchronous=FULL، دو تا جدول incidents و processed_requests داریم و هر SUBMIT یا UPDATE داخل یک تراکنش اتمیک BEGIN IMMEDIATE انجام میشه. موقع چک کردن request_id: (۱) اگر جدیده، اجرا و با duplicate=false ثبت میشه؛ (۲) اگر قبلاً با همین محتوا (هش SHA-256 یکسان) ثبت شده، بدون اجرای دوباره همون ACK قبلی رو با duplicate=true برمی‌گردونه؛ (۳) اگر همون request_id با محتوای متفاوت بیاد، خطای REQUEST_ID_CONFLICT میده؛ (۴) اگر دو Thread هم‌زمان یک درخواست رو بفرستن، قفل تراکنش باعث میشه اولی اجرا کنه و دومی duplicate=true بگیره؛ (۵) اگر برای یک incident_id موجود یک request_id جدید بیاد، خطای DUPLICATE_INCIDENT_ID میده.",
    )
    add_bullet(
        doc,
        "تفکیک سه‌گانه نتیجه در کلاینت (app/tcp_client.py): ",
        "کلاینت هیچ‌وقت با برگشتن sendall() نمی‌گه عملیات موفق شد! فقط وقتی فریم Application ACK رو گرفت میگه CONFIRMED (کد خروج 0). اگر از سرور ERROR گرفت میگه DEFINITE_ERROR (کد 2) و دیگه خودکار تکرارش نمی‌کنه. اما اگر وسط کار کانکشن قطع یا Timeout شد، تا تعداد تلاش مجاز (--retries) با همون request_id دوباره DNS رو Resolve و تلاش می‌کنه و اگر باز هم جواب نگرفت میگه UNCERTAIN (کد 3) — چون ممکنه سرور ثبت کرده باشه ولی ACK نرسیده باشه.",
    )
    add_bullet(
        doc,
        "تست کرش، خطای کنترل‌شده و ابزار مستقل: ",
        "توی tcp-ctl.sh دستور arm-drop-before-ack گذاشتیم که سرور گزارش رو تو SQLite ثبت می‌کنه ولی دقیقاً قبل از فرستادن App ACK، با SO_LINGER=(1,0) یک بسته TCP RST می‌فرسته تا سناریو ۴ تکرارپذیر تست بشه. دستور kill-hard هم با kill -9 کرش ناگهانی سرور (سناریو ۶) رو شبیه‌سازی می‌کنه و می‌بینیم بعد از استارت مجدد، هم گزارش‌ها سر جاشون هستن و هم تکرار request_id قبلی باعث ثبت تکراری نمیشه. برنامه tcp_fault_tester.py هم مستقل از کلاینت اصلی، فریم‌های تکه‌تکه، چسبیده، ناقص و نامعتبر رو می‌فرسته.",
    )

    # =========================================================================
    # CHAPTER 5: PHASE 3 - UDP
    # =========================================================================
    add_h1(doc, "۵. فاز سوم: سامانه مستقل دستورالعمل‌های اضطراری روی UDP (پورت ۹۲۰۰)")
    add_body(
        doc,
        "در کنار سیستم TCP، یک سرویس کاملاً مستقل با سوکت UDP (socket.SOCK_DGRAM روی پورت 9200) ساختیم که توقف سرویس TCP هیچ ربطی بهش نداره (این رو توی سناریو ۱۷ ثابت کردیم: وقتی سرور TCP خاموش بود، دستورالعمل‌های UDP همچنان راحت ارسال و تأیید شدن).",
    )
    add_bullet(
        doc,
        "مدیریت هم‌زمان چند دستورالعمل با select() (app/udp_sender.py): ",
        "فرستنده روی یک سوکت UDP غیرمسدود (non-blocking) و یک حلقه select() چند تا دستورالعمل هم‌زمان به بیمارستان‌های مختلف رو مدیریت می‌کنه. هر alert_id برای خودش تایمر Timeout، شمارنده تلاش (attempt) و وضعیت مستقل داره. بنابراین وقتی توی سناریو ۱۰ بیمارستان A خاموشه، دستورالعمل بیمارستان B همون تلاش اول تأیید میشه و معطل بیمارستان A نمی‌مونه، و برای بیمارستان A هم بعد از اتمام تلاش‌ها وضعیت UNCONFIRMED اعلام میشه (نه «نرسیدن قطعی»!).",
    )
    add_bullet(
        doc,
        "اعتبارسنجی سه‌گانه ACK در فرستنده (بخش ۹.۵): ",
        "برای اینکه یک ACK جعلی یا تکراری یا مال دستورالعمل قبلی سیستم رو گول نزنه، فرستنده فقط وقتی ACK رو قبول می‌کنه که هر ۳ شرط برقرار باشن: (۱) alert_id تو لیست منتظران باشه، (۲) IP مبدأ بسته UDP دقیقاً برابر IP Resolveشده همون بیمارستان هدف باشه، و (۳) فیلد receiver داخل JSON برابر نام دامنه مقصد باشه. ACKهای تکراری بعد از تایید نادیده گرفته میشن (DUPLICATE_ACK_IGNORED)، و اگر یک ACK معتبر بعد از اتمام بازه تلاش‌ها دیر برسه با رویداد LATE_ACK_AFTER_EXHAUSTION ثبت میشه.",
    )
    add_bullet(
        doc,
        "جلوگیری از اجرای دوباره در گیرنده + ذخیره پایدار (app/udp_receiver.py): ",
        "هر دو بیمارستان A و B دیتابیس /lab/app/state/udp_receiver.db دارن. وقتی یک INSTRUCTION میاد، فقط بار اول اجرا میشه (execution_count = 1). اگر ACK اول تو شبکه گم بشه (سناریو ۸) و فرستنده دوباره همون alert_id رو بفرسته، گیرنده می‌فهمه تکراریه، دیگه اجراش نمی‌کنه (execution_count همون 1 می‌مونه، فقط duplicate_hits زیاد میشه) و ACK رو با duplicate=true پس می‌فرسته. اگر همون alert_id با متن متفاوت بیاد با ALERT_ID_CONFLICT رد میشه. ضمناً چون تو SQLite ذخیره میشه، حتی اگر گیرنده وسط کار ری‌استارت بشه (بخش امتیازی ۱۷.۳)، باز هم دیتابیس سر جاشه و تکراری اجرا نمی‌کنه!",
    )
    add_bullet(
        doc,
        "قلاب‌های خطای کنترل‌شده UDP: ",
        "توی /lab/app/udp-ctl.sh سه تا قلاب یک‌بارمصرف داریم: arm-drop-first-instruction (بسته میاد ولی برنامه نادیده‌ش می‌گیره — سناریو ۷)، arm-drop-first-ack (یک بار اجرا می‌کنه ولی اولین ACK رو نمی‌فرسته — سناریو ۸) و arm-delay-ack (ارسال ACK رو چند ثانیه به تأخیر میندازه — سناریو ۹). ابزار udp_fault_tester.py هم می‌تونه از ماشین اشتباه ACK جعلی بفرسته (spoof-ack) یا تعارض alert_id بسازه.",
    )

    # =========================================================================
    # CHAPTER 6: PHASE 4 - MIGRATION & RIPV2 FAILOVER
    # =========================================================================
    add_h1(doc, "۶. فاز چهارم: انتقال سرویس، قطع لینک RIPv2 و سناریوهای ترکیبی")
    add_body(
        doc,
        "توی فاز چهارم تمام قابلیت‌های تاب‌آوری توزیع‌شده رو به هم وصل کردیم و به صورت زنده روی GNS3 VM تست گرفتیم تا مطمئن بشیم کل سیستم توی شرایط بحرانی ترکیبی هم درست کار می‌کنه.",
    )

    add_h2(doc, "۶.۱ انتقال کنترل‌شده سرویس به بیمارستان دوم (بخش ۱۲ و سناریو ۱۳.۲)")
    add_body(
        doc,
        "فرض کن مرکز فرماندهی باید موقتاً سرویس رو منتقل کنه روی بیمارستان دوم (HTTPclientB به آدرس 10.40.0.36). برای اینکه وسط انتقال هیچ داده‌ای ناسازگار نشه، اسکریپت scripts/migrate_service.py (دستور to-backup) این ۴ کار رو به ترتیب انجام میده:",
    )
    add_bullet(doc, "۱. توقف سرویس اصلی و Checkpoint دیتابیس: ", "روی WebServer با /lab/app/tcp-ctl.sh stop سرور خاموش میشه و با دستور جدید checkpoint-db (یعنی PRAGMA wal_checkpoint(TRUNCATE)) کل فایل WAL توی incidents.db تخلیه میشه.")
    add_bullet(doc, "۲. انتقال امن وضعیت و درخواست‌های قبلی: ", "فایل‌های incidents.db* از WebServer به /lab/app/state/ روی HTTPclientB منتقل میشن تا هم تمام گزارش‌ها و وضعیتشون حفظ بشه، و هم جدول processed_requests منتقل بشه.")
    add_bullet(doc, "۳. روشن کردن سرویس جایگزین روی همون پورت ۹۱۰۰: ", "روی HTTPclientB سرور TCP استارت میشه (/lab/app/tcp-ctl.sh start).")
    add_bullet(doc, "۴. تغییر رکورد DNS بدون تغییر کد کلاینت: ", "روی WebServer دستور /lab/dns/dns-ctl.sh switch-to-backup اجرا میشه که رکورد CNAME مربوط به dispatch.emergency.test رو از center.emergency.test. تغییر میده به backup.hospital-b.emergency.test..")

    add_body(
        doc,
        "حالا توی سناریو ۱۳.۲ چه اتفاق جذابی میفته؟ قبل از انتقال یک گزارش می‌فرستیم که روی WebServer ثبت بشه ولی ACKش نرسه (UNCERTAIN)، و هم‌زمان کش Resolver با IP قدیمی (10.40.0.58) پر باشه. بلافاصله بعد از انتقال و تغییر DNS، تا وقتی TTL سی‌ثانیه‌ای کش تموم نشده، کلاینت با اسم dispatch.emergency.test باز هم به 10.40.0.58 وصل میشه و چون پورت 9100 روش بسته شده ConnectionRefusedError می‌گیره و صادقانه UNCERTAIN اعلام می‌کنه (اینجا توی app/tcp_client.py یک باگ جزئی رو هم برطرف کردیم که resolved_ip حتی موقع خطای اتصال ثبت بشه). بعد از گذشت ۳۰ ثانیه که TTL منقضی شد، همون دستور با همون نام dispatch.emergency.test و همون request_id خودکار به 10.40.0.36 (HTTPclientB) وصل میشه و با duplicate=true تأیید می‌گیره، بدون ثبت گزارش تکراری! از همون HTTPclientB هم می‌تونیم با udp_sender.py دستورالعمل جدید UDP به hospital-a.emergency.test بفرستیم.",
    )

    add_h2(doc, "۶.۲ قطع مسیر ارتباطی R1–R3 و همگرایی RIPv2 (سناریوهای ۱۶، ۱۳.۱ و ۱۳.۳)")
    add_body(
        doc,
        "توی آزمایش‌های قطع لینک مستقیم بین بیمارستان اول و مرکز فرماندهی (R1–R3)، یک نکته فنی خیلی مهم وجود داره: توی کانتینرهای Docker زیر GNS3، اگر فقط eth0 روتر R1 رو down کنیم، روتر R3 چون لینک فیزیکی براش قطع نمیشه تا انقضای تایمر ۱۸۰ ثانیه‌ای RIP نمی‌فهمه مسیر برگشت قطع شده. بنابراین برای شبیه‌سازی قطع واقعی لینک، هر دو سر کابل یعنی eth0 روی R1 و eth0 روی R3 رو هم‌زمان down می‌کنیم تا هر دو روتر سریعاً مسیر مستقیم 10.40.0.68/30 رو از دست بدن و RIPv2 روی مسیر جایگزین R1 → R2 → R3 همگرا بشه.",
    )
    add_bullet(doc, "سناریو ۱۶ و ۱۳.۱ (TCP): ", "بیمارستان A گزارش می‌فرسته و سرور ثبت می‌کنه ولی قبل از App ACK اتصال قطع و لینک R1–R3 هم از کار میفته. قبل از همگرایی RIPv2 کلاینت با خطای Network is unreachable در زمان محدود وضعیت UNCERTAIN میده (هیچ موفق کاذبی اعلام نمی‌کنه). به‌محض همگرایی RIPv2 از مسیر R1 → R2 → R3، کلاینت با همون request_id دوباره تلاش می‌کنه، از مسیر جایگزین به سرور می‌رسه و بدون ثبت گزارش تکراری پاسخ duplicate=true می‌گیره. با وصل مجدد لینک هم مسیر مستقیم (متریک ۱) خودکار برمی‌گرده.")
    add_bullet(doc, "سناریو ۱۳.۳ (UDP + خرابی مسیر): ", "مرکز فرماندهی هم‌زمان دو دستورالعمل به Hospital A (با قلاب حذف اولین ACK) و Hospital B می‌فرسته و وسط انتظار لینک R1–R3 قطع میشه. Hospital B از مسیر R3–R2 فوری تأیید میشه. Hospital A قبل از همگرایی به سقف تلاش محدود می‌رسه و UNCONFIRMED میشه؛ بعد از همگرایی RIPv2 از طریق R1–R2–R3 با شروع مجدد کنترل‌شده با همون alert_id قبلی، گیرنده Hospital A تشخیص تکراری میده و با execution_count=1 پاسخ duplicate=true برمی‌گردونه.")

    # =========================================================================
    # CHAPTER 7: VERIFICATION, FILES & PRESENTATION CHEATSHEET
    # =========================================================================
    add_h1(doc, "۷. مستندات، تست‌های ضبط‌شده و نقشه ارائه جلوی ارزیاب")
    add_body(
        doc,
        "تمام کدها هم با تست محلی لوکال (tests/test_protocols_local.py — ۴ تست یکپارچه سوکت واقعی روی loopback بدون نیاز به GNS3) و هم به‌صورت زنده روی کانتینرهای GNS3 VM تست شدن و تمام ۷ فایل PCAP و ۴ فایل لاگ توی پوشه‌های captures/ و logs/ ذخیره شدن. علاوه بر این، دو سند مجزا هم برای تحویل نهایی نوشتیم:",
    )
    add_bullet(doc, "مستند رسمی پروتکل (PROTOCOL_SPEC.md): ", "پوشش کامل ۹ بند بخش ۱۸ داک (پورت‌ها، فرمت باینری Framing، لیست پیام‌ها، کدهای خطا، قواعد ID، رفتار Timeout/Retry، نحوه فعال‌سازی خطاهای آزمایشی و نمونه JSON درخواست/پاسخ).")
    add_bullet(doc, "راهنمای تحلیل Wireshark (WIRESHARK_ANALYSIS.md): ", "تطبیق تمام ۱۳ ردیف جدول بخش ۱۴ داک به فایل‌های .pcap موجود، فیلترهای دقیق Wireshark، شماره فریم‌های واقعی و توضیح مفهومی تفاوت‌های کلیدی (فرق TCP ACK با App ACK، یکی نبودن تعداد TCP Segment با تعداد پیام‌ها، فرق Retransmission در UDP و TCP، و فرق ترافیک Client↔Resolver با Resolver↔Authoritative).")

    add_h2(doc, "جدول سریع کل فایل‌های پروژه (برای پیدا کردن هر بخش در جلسه ارائه)")
    add_table(
        doc,
        ["مسیر فایل", "کاربرد دقیقش چیه؟"],
        [
            ["app/protocol.py و storage.py", "فریم‌بندی ۴ بایتی، FrameBuffer، اعتبارسنجی، ماشین حالت و ذخیره اتمیک SQLite WAL (جداول incidents و processed_requests)."],
            ["app/tcp_server.py، tcp_client.py، tcp_admin.py", "سرور چندنخی TCP:9100، کلاینت بیمارستان با DNS پویا و Retry، و CLI مدیریتی تغییر وضعیت."],
            ["app/tcp_fault_tester.py و tcp-ctl.sh", "ساخت فریم نیمه‌کاره/چسبیده/oversize/نامعتبر + کنترل سرور و قلاب‌های arm-drop-before-ack، kill-hard، checkpoint-db."],
            ["app/udp_protocol.py، udp_sender.py، udp_receiver.py", "پروتکل مستقل UDP:9200، ارسال هم‌زمان با select()، تطبیق ۳گانه ACK و دیتابیس dedup گیرنده (udp_receiver.db)."],
            ["app/udp_fault_tester.py و udp-ctl.sh", "تزریق ACK جعلی/تعارض و قلاب‌های حذف دستور اول، حذف ACK اول و تأخیر ACK."],
            ["dns/parent/، dns/child/، dns/resolver/", "فایل‌های تنظیمات BIND9 (دامنه اصلی و زیردامنه) و Unbound (Caching Resolver) + اسکریپت‌های dns-ctl.sh."],
            ["scripts/deploy_*.py و verify_*.py", "استقرار یک‌دست داخل کانتینرها و اجرای خودکار سناریوهای مراحل ۱ تا ۴ + scripts/migrate_service.py برای انتقال سرویس."],
            ["tests/test_protocols_local.py", "تست خودکار لوکال با سوکت واقعی بدون نیاز به GNS3 VM."],
            ["dashboard/ و Start-Dashboard.cmd", "داشبورد وب MedNet Ops با دی‌کدر زنده DNS/INCIDENT/ALERT و دکمه‌های Quick Commands."],
            ["captures/*.pcap و logs/*.log", "۷ فایل ضبط بسته Wireshark و ۴ فایل خروجی واقعی اجرای زنده سناریوها روی GNS3 VM."],
        ],
        col_widths_cm=[5.6, 11.6],
        ltr_cols={0},
    )

    add_callout(
        doc,
        "چک‌لیست طلایی ۵ دقیقه‌ای برای جلسه ارائه پیش TA",
        [
            ("۱. اگر TA گفت یک پیام تکه‌تکه یا دو پیام چسبیده بفرست", "از داشبورد روی HTTPclient دکمه‌های Test S2 (partial-hold) و Test S3 (coalesced) رو بزن و توی tcp_server.log و Packet Flow نشون بده که هر فریم جداگانه ACK یا ERROR گرفته و اتصال نبسته."),
            ("۲. اگر TA گفت نشون بده sendall یا TCP ACK کافی نیست", "توی WebServer دکمه Fault S4 (arm-drop-before-ack) رو بزن و از HTTPclient با --retries 1 بفرست: سرور Commit می‌کنه ولی TCP RST می‌فرسته؛ کلاینت UNCERTAIN میده و با تکرار همون request_id جواب duplicate=true می‌گیره (توی captures/scenario4_tcp_retry_ack.pcap فریم‌های ۵، ۶ و ۱۲ بهترین شاهدش هستن)."),
            ("۳. اگر TA گفت DNS Delegation واقعی رو ثابت کن", "روی HTTPclient بزن /lab/dns/dns-ctl.sh flush و بعد dig @10.40.0.58 node.hospital-b.emergency.test +norecurse تا ANSWER=0 و Referral+Glue رو ببینه؛ بعد dig @10.40.0.4 همون نام رو بزن تا از Child (10.40.0.36) جواب بگیره و بار دوم TTL کش کم بشه."),
            ("۴. اگر TA گفت سرویس رو منتقل کن و قطع لینک بساز", "از PowerShell بزن python scripts/migrate_service.py to-backup و قبل/بعد ۳۰ ثانیه تست کن؛ برای قطع لینک هم هم‌زمان روی R1 و R3 اینترفیس eth0 رو down کن و نشون بده بعد از همگرایی RIPv2، کلاینت بدون تغییر یک خط کد از مسیر R1–R2–R3 ادامه میده."),
        ],
        kind="qa",
    )

    doc.save(OUT_DOCX)
    print(f"Generated presentation report -> {OUT_DOCX} ({OUT_DOCX.stat().st_size} bytes)")


if __name__ == "__main__":
    build_report()
