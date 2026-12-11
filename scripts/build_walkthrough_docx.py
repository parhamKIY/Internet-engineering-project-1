"""Build a clean, living Persian RTL Word walkthrough (IE_P2_Walkthrough_FA.docx) for Project 2."""

import pathlib
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT_DOCX = ROOT / "IE_P2_Walkthrough_FA.docx"
DNS_LOG = ROOT / "logs" / "phase1_dns_verification.log"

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
    shd = parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>')
    pPr.append(shd)
    pBdr = parse_xml(
        f'<w:pBdr {nsdecls("w")}>'
        f'<w:{border_side} w:val="single" w:sz="{border_sz}" w:space="8" w:color="{border_hex}"/>'
        f'</w:pBdr>'
    )
    pPr.append(pBdr)


def set_table_rtl(table):
    tblPr = table._tbl.tblPr
    if tblPr.find(qn("w:bidiVisual")) is None:
        tblPr.append(OxmlElement("w:bidiVisual"))
    borders = parse_xml(
        f'<w:tblBorders {nsdecls("w")}>'
        f'<w:top w:val="single" w:sz="4" w:space="0" w:color="{HEX_BORDER}"/>'
        f'<w:bottom w:val="single" w:sz="6" w:space="0" w:color="{HEX_PRIMARY}"/>'
        f'<w:left w:val="none"/>'
        f'<w:right w:val="none"/>'
        f'<w:insideH w:val="single" w:sz="4" w:space="0" w:color="{HEX_BORDER}"/>'
        f'<w:insideV w:val="single" w:sz="4" w:space="0" w:color="{HEX_BORDER}"/>'
        f'</w:tblBorders>'
    )
    tblPr.append(borders)


def shade_cell(cell, fill_hex):
    tcPr = cell._tc.get_or_add_tcPr()
    tcPr.append(parse_xml(f'<w:shd {nsdecls("w")} w:fill="{fill_hex}"/>'))
    tcMar = parse_xml(
        f'<w:tcMar {nsdecls("w")}>'
        f'<w:top w:w="80" w:type="dxa"/><w:bottom w:w="80" w:type="dxa"/>'
        f'<w:left w:w="110" w:type="dxa"/><w:right w:w="110" w:type="dxa"/>'
        f'</w:tcMar>'
    )
    tcPr.append(tcMar)


def add_title_block(doc):
    p = doc.add_paragraph()
    set_para_rtl(p, True)
    p.paragraph_format.space_before = Pt(4)
    p.paragraph_format.space_after = Pt(2)
    r = p.add_run("دفترچه فنی و راهنمای قدم‌به‌قدم پروژه دوم مهندسی اینترنت")
    set_run_font(r, FONT_FA, 18, bold=True, color=COLOR_PRIMARY, rtl=True)

    p2 = doc.add_paragraph()
    set_para_rtl(p2, True)
    p2.paragraph_format.space_before = Pt(0)
    p2.paragraph_format.space_after = Pt(8)
    r2 = p2.add_run("گزارش زنده کارهای انجام‌شده، فایل‌ها، دلیل تصمیم‌های فنی و نکات کلیدی ارائه پیش ارزیاب (TA)")
    set_run_font(r2, FONT_FA, 10.5, bold=False, color=COLOR_MUTED, rtl=True)

    p3 = doc.add_paragraph()
    set_para_rtl(p3, True)
    p3.paragraph_format.space_after = Pt(12)
    set_para_shading_and_border(p3, HEX_PRIMARY_SOFT, "right", HEX_PRIMARY, "20")
    r3 = p3.add_run(
        "این سند یک «جزوه درسی» نیست؛ یک دفترچه عملی است که هم‌زمان با پیشرفت پروژه کامل می‌شود تا هر عضو گروه دقیقاً بداند: "
        "(۱) چه کاری در هر مرحله انجام دادیم، (۲) هر فایل و کد دقیقاً کجاست، (۳) چرا این روش را انتخاب کردیم، و (۴) در جلسه ارائه چطور تستش کنیم و به سؤال‌های TA جواب دهیم."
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


def add_body(doc, text, bold_prefix=None, space_after=4):
    p = doc.add_paragraph()
    set_para_rtl(p, True)
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(space_after)
    p.paragraph_format.line_spacing = 1.25
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        set_run_font(rb, FONT_FA, 10, bold=True, color=COLOR_DARK, rtl=True)
    r = p.add_run(text)
    set_run_font(r, FONT_FA, 10, color=COLOR_DARK, rtl=True)
    return p


def add_bullet(doc, bold_prefix, text):
    p = doc.add_paragraph()
    set_para_rtl(p, True)
    p.paragraph_format.right_indent = Cm(0.55)
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(3)
    p.paragraph_format.line_spacing = 1.22
    rb0 = p.add_run("• ")
    set_run_font(rb0, FONT_FA, 10, bold=True, color=COLOR_PRIMARY, rtl=True)
    if bold_prefix:
        rb = p.add_run(bold_prefix)
        set_run_font(rb, FONT_FA, 10, bold=True, color=COLOR_DARK, rtl=True)
    r = p.add_run(text)
    set_run_font(r, FONT_FA, 10, color=COLOR_DARK, rtl=True)


def add_callout(doc, title, items, kind="why"):
    fill = HEX_PRIMARY_SOFT if kind == "why" else HEX_CALLOUT_QA
    border = HEX_PRIMARY if kind == "why" else HEX_CALLOUT_QA_BORDER
    tcolor = COLOR_PRIMARY if kind == "why" else COLOR_CORAL

    p = doc.add_paragraph()
    set_para_rtl(p, True)
    p.paragraph_format.space_before = Pt(6)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.right_indent = Cm(0.2)
    p.paragraph_format.left_indent = Cm(0.2)
    p.paragraph_format.line_spacing = 1.25
    set_para_shading_and_border(p, fill, "right", border, "18")

    rt = p.add_run(title + "\n")
    set_run_font(rt, FONT_FA, 10.2, bold=True, color=tcolor, rtl=True)
    for idx, (head, desc) in enumerate(items):
        rh = p.add_run(f"◂ {head}: ")
        set_run_font(rh, FONT_FA, 9.6, bold=True, color=COLOR_DARK, rtl=True)
        suffix = "\n" if idx < len(items) - 1 else ""
        rd = p.add_run(desc + suffix)
        set_run_font(rd, FONT_FA, 9.6, color=COLOR_DARK, rtl=True)


def add_code_block(doc, title, code_text):
    if title:
        pt = doc.add_paragraph()
        set_para_rtl(pt, True)
        pt.paragraph_format.space_before = Pt(5)
        pt.paragraph_format.space_after = Pt(2)
        pt.paragraph_format.keep_with_next = True
        r = pt.add_run(title)
        set_run_font(r, FONT_FA, 9.3, bold=True, color=COLOR_MUTED, rtl=True)

    p = doc.add_paragraph()
    set_para_rtl(p, False)
    p.paragraph_format.space_before = Pt(1)
    p.paragraph_format.space_after = Pt(6)
    p.paragraph_format.left_indent = Cm(0.25)
    p.paragraph_format.right_indent = Cm(0.25)
    p.paragraph_format.line_spacing = 1.12
    set_para_shading_and_border(p, HEX_CODE_BG, "left", HEX_CODE_BORDER, "14")
    r = p.add_run(code_text.strip())
    set_run_font(r, FONT_CODE, 8.6, color=COLOR_DARK, rtl=False)


def add_table(doc, headers, rows, col_widths_cm=None, ltr_cols=None):
    ltr_cols = set(ltr_cols or ())
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    set_table_rtl(table)

    hdr_cells = table.rows[0].cells
    for i, htext in enumerate(headers):
        shade_cell(hdr_cells[i], HEX_PRIMARY)
        p = hdr_cells[i].paragraphs[0]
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


def build_doc():
    doc = Document()
    for section in doc.sections:
        section.top_margin = Cm(1.8)
        section.bottom_margin = Cm(1.8)
        section.left_margin = Cm(1.8)
        section.right_margin = Cm(1.8)

    add_title_block(doc)

    # Progress summary table
    add_h1(doc, "وضعیت پیشرفت مراحل پروژه دوم")
    add_table(
        doc,
        ["مرحله", "موضوع", "وضعیت فعلی", "خروجی کلیدی"],
        [
            ["مرحله ۰", "آماده‌سازی محیط GNS3، ایمیج لینوکس v2، اسکریپت‌های اجرا و داشبورد", "انجام و تست شد", "monet-ie-linux:2 + Start-Lab.cmd + داشبورد MedNet Ops"],
            ["مرحله ۱", "زیرساخت سلسله‌مراتبی DNS (بخش ۵ و سناریوهای ۱۱ تا ۱۴)", "انجام و تست شد", "BIND9 Parent/Child + Unbound Resolver + PCAP Delegation"],
            ["مرحله ۲", "پروتکل و سرویس TCP مدیریت رخدادها + Framing + Idempotency + SQLite", "در نوبت بعدی", "سرور/کلاینت سوکت خالص TCP + ذخیره پایدار"],
            ["مرحله ۳", "سامانه ارسال و دریافت دستورالعمل اضطراری روی UDP", "در نوبت بعدی", "فرستنده/گیرنده UDP با ACK، Timeout، Retry و Dedup"],
            ["مرحله ۴", "تزریق خطا، انتقال کنترل‌شده سرویس، سناریوهای ترکیبی و کنترل پنل ارائه", "در نوبت بعدی", "پوشش کامل ۲۱ سناریو + مستند پروتکل بخش ۱۸ + داشبورد P2"],
        ],
        col_widths_cm=[2.0, 6.2, 2.8, 6.2],
    )

    # =========================================================================
    # PHASE 0
    # =========================================================================
    add_h1(doc, "مرحله ۰ — زیرساخت آماده از پروژه اول و تغییرات محیطی")
    add_body(
        doc,
        "پروژه دوم روی همان توپولوژی مثلثی سه روتر (R1، R2، R3 با FRR و RIPv2) و شبکه داخلی 10.40.0.0/24 ساخته می‌شود. "
        "به جای تغییر دادن آدرس‌دهی یا ساخت دوباره شبکه، پروژه آماده GNS3 (با ۱۷ نود و ۱۷ لینک) روی GNS3 VM مستقر شد و دو ارتقای کلیدی برای پروژه دوم انجام دادیم:",
    )
    add_bullet(
        doc,
        "راه‌اندازی پایدار GNS3 VM بدون خطای Hyper-V: ",
        "در ویندوز ۱۱ با WSL2 روشن، گزینه vhv.enable=TRUE در VMware باعث خطای بوت می‌شد. این گزینه را FALSE کردیم و GNS3 VM را از طریق موتور رسمی Remote GNS3 VM به آدرس 192.168.86.128:80 متصل کردیم. اسکریپت‌های Start-Lab.cmd، Start-GNS3-VM.cmd و Start-Dashboard.cmd را هم طوری نوشتیم که قبل از اجرا، پردازش‌های گیرکرده، پورت 3080 و پل‌های جامانده VM را خودکار پاک‌سازی کنند و پروژه را مستقیم در GNS3 باز کنند.",
    )
    add_bullet(
        doc,
        "ارتقای ایمیج میزبان‌های لینوکسی به monet-ie-linux:2: ",
        "ایمیج قبلی (monet-ie-linux:1) بر پایه Debian 13 بود ولی سرورهای DNS و ابزار dig نداشت. با فایل docker/Dockerfile.linux ایمیج monet-ie-linux:2 را ساختیم و بسته‌های bind9، bind9-utils، bind9-dnsutils (dig/nslookup/host)، unbound، sqlite3، procps، netcat-openbsd و openssh-client را نصب کردیم و هر ۴ میزبان لینوکسی (WebServer، HTTPclient، HTTPclientB، EXTpc) را به آن منتقل کردیم.",
    )
    add_bullet(
        doc,
        "ساده‌سازی و بازطراحی داشبورد ارائه (MedNet Ops): ",
        "ظاهر و چیدمان داشبورد را کاملاً از نو طراحی کردیم (نوار ابزار بالایی، تم فیروزه‌ای/مرجانی) و شلوغی‌های غیرمفید در ارائه مثل نمودار Throughput و ستون‌های RX/TX را حذف کردیم تا موقع ارائه فقط نقشه توپولوژی، وضعیت نودها، ضبط بسته و ترمینال یک‌کلیکی دم دست باشد.",
    )

    add_table(
        doc,
        ["فایل در پوشه پروژه ویندوز", "نقش و زمان استفاده"],
        [
            ["Start-Lab.cmd", "اصلی‌ترین فایل شروع کار: پاک‌سازی پورت 3080 و نودهای جامانده، روشن کردن GNS3 VM و باز کردن خودکار پروژه در GNS3."],
            ["Start-Dashboard.cmd", "ایجاد تونل SSH امن و باز کردن داشبورد MedNet Ops در مرورگر روی http://127.0.0.1:38120."],
            ["docker/Dockerfile.linux", "دستورالعمل ساخت ایمیج monet-ie-linux:2 شامل BIND9، Unbound، dig، SQLite و ابزارهای شبکه."],
            ["scripts/cleanup-windows.ps1 و prepare-vmx.ps1", "اسکریپت‌های کمکی خودترمیم که از خطاهای روز ارائه (پورت اشغال، Another GNS3 is running، قفل VMX) جلوگیری می‌کنند."],
        ],
        col_widths_cm=[6.5, 10.7],
        ltr_cols={0},
    )

    # =========================================================================
    # PHASE 1: DNS
    # =========================================================================
    add_h1(doc, "مرحله ۱ — طراحی و پیاده‌سازی زیرساخت سلسله‌مراتبی DNS (بخش ۵ داک)")
    add_body(
        doc,
        "هدف این مرحله این است که هیچ برنامه‌ای در پروژه دوم به IP ثابت یا فایل /etc/hosts وابسته نباشد. "
        "به‌جای آن، یک ساختار سلسله‌مراتبی واقعی و خصوصی بدون هیچ وابستگی به اینترنت عمومی ساختیم که شامل یک Parent Authoritative برای دامنه اصلی emergency.test، "
        "یک Child Authoritative واقعی برای زیردامنه واگذارشده hospital-b.emergency.test و یک Caching Resolver مستقل در بیمارستان A است.",
    )

    add_h2(doc, "۱.۱ نگاشت نودها، نقش‌های DNS و محل فایل‌ها")
    add_table(
        doc,
        ["نود در GNS3", "آدرس IP", "سرویس و نقش DNS", "فایل‌ها در ویندوز ← داخل کانتینر"],
        [
            [
                "WebServer\n(مرکز فرماندهی)",
                "10.40.0.58",
                "BIND9 (named)\nParent Authoritative\nدامنه emergency.test\n(recursion خاموش)",
                "dns/parent/named.conf\ndns/parent/db.emergency.test\ndns/parent/dns-ctl.sh\n← /lab/dns/",
            ],
            [
                "HTTPclientB\n(بیمارستان B)",
                "10.40.0.36",
                "BIND9 (named)\nChild Authoritative\nزیردامنه hospital-b.emergency.test\n(recursion خاموش)",
                "dns/child/named.conf\ndns/child/db.hospital-b.emergency.test\ndns/child/dns-ctl.sh\n← /lab/dns/",
            ],
            [
                "HTTPclient\n(بیمارستان A)",
                "10.40.0.4",
                "Unbound\nCaching DNS Resolver\nفقط stub-zone به 10.40.0.58",
                "dns/resolver/unbound.conf\ndns/resolver/dns-ctl.sh\n← /lab/dns/",
            ],
        ],
        col_widths_cm=[3.0, 2.4, 5.2, 6.6],
        ltr_cols={1, 3},
    )
    add_body(
        doc,
        "تمام فایل‌های داخل کانتینر در مسیر پایدار /lab/dns/ ذخیره شده‌اند و در /lab/start-services.sh هر سه میزبان قلاب شده‌اند تا با هر بار روشن شدن نودها: "
        "(۱) فایل /etc/resolv.conf روی nameserver 10.40.0.4 تنظیم شود، و (۲) سرویس DNS همان میزبان خودکار بالا بیاید. "
        "همچنین فایل /etc/hosts روی هر سه میزبان عمداً هیچ ورودی برای emergency.test ندارد تا Name Resolution واقعاً از مسیر DNS انجام شود.",
    )

    add_h2(doc, "۱.۲ رکوردهای تعریف‌شده در Zoneها و مقادیر TTL")
    add_table(
        doc,
        ["نام رکورد", "نوع", "TTL", "مقدار / مقصد", "نقش و محل نگهداری"],
        [
            ["emergency.test", "SOA / NS", "90s\n(Neg: 30s)", "ns1.emergency.test.", "اطلاعات مدیریتی دامنه اصلی و TTL کش منفی (Parent)"],
            ["ns1.emergency.test", "A", "90s", "10.40.0.58", "آدرس سرور DNS مرکز فرماندهی (Parent)"],
            ["center.emergency.test", "A", "90s", "10.40.0.58", "نام سیستم میزبان مرکز فرماندهی (Parent)"],
            ["hospital-a.emergency.test", "A", "90s", "10.40.0.4", "نام سیستم بیمارستان اول (Parent)"],
            ["dispatch.emergency.test", "CNAME", "30s", "center.emergency.test.", "نام ثابت سرویس مدیریت رخدادها — هنگام Migration تغییر می‌کند (Parent)"],
            ["reports.emergency.test", "CNAME", "30s", "dispatch.emergency.test.", "نام مستعار زنجیره‌ای سرویس (reports → dispatch → center) (Parent)"],
            ["hospital-b.emergency.test", "NS", "90s", "ns1.hospital-b.emergency.test.", "واگذاری واقعی (Delegation) زیردامنه بیمارستان دوم (Parent)"],
            ["ns1.hospital-b.emergency.test", "A (Glue)", "90s", "10.40.0.36", "رکورد Glue در Parent برای شکستن حلقه وابستگی نام سرور زیردامنه"],
            ["node.hospital-b.emergency.test", "A", "90s", "10.40.0.36", "نام سیستم بیمارستان دوم (فقط در Child Zone)"],
            ["backup.hospital-b.emergency.test", "A", "90s", "10.40.0.36", "محل اجرای سرویس جایگزین هنگام انتقال سرویس (فقط در Child Zone)"],
            ["ttl-alias / ttl-target / ttl-alt", "CNAME / A", "30s / 90s", "ttl-alias → ttl-target (10.40.0.58)", "رکوردهای مستقل آزمایش TTL (بخش ۵.۶) بدون اختلال در سرویس اصلی"],
        ],
        col_widths_cm=[4.5, 1.7, 1.8, 4.0, 5.2],
        ltr_cols={0, 1, 2, 3},
    )

    add_callout(
        doc,
        "چرا دقیقاً این تنظیمات فنی را انتخاب کردیم؟ (نکات مهندسی کلیدی)",
        [
            (
                "استفاده از stub-zone به‌جای forward-zone در Unbound",
                "اگر forward-zone می‌گذاشتیم، Resolver درخواست بازگشتی (RD=1) به Parent می‌فرستاد که چون Parent recursion ندارد رد می‌شد؛ و اگر سرور زیردامنه را دستی در Unbound تعریف می‌کردیم، Delegation دور زده می‌شد. با stub-zone برای emergency.test فقط ریشه دامنه خصوصی معرفی می‌شود و وقتی نامی مثل node.hospital-b.emergency.test پرسیده می‌شود، Parent یک Referral (رکورد NS + Glue 10.40.0.36) برمی‌گرداند و Unbound خودش مستقیم به 10.40.0.36 مراجعه می‌کند.",
            ),
            (
                "تنظیم local-zone: \"test.\" nodefault و module-config: \"iterator\"",
                "Unbound به‌طور پیش‌فرض دامنه رزروشده .test را طبق RFC 6761 خالی فرض می‌کند و بلافاصله NXDOMAIN می‌دهد؛ همچنین ماژول validator به‌دنبال کلیدهای DNSSEC ریشه اینترنت می‌گردد. با این دو خط، زیرساخت DNS صددرصد خصوصی و مستقل از اینترنت شد.",
            ),
            (
                "خاموش کردن prefetch، serve-expired و qname-minimisation",
                "طبق بخش ۵.۶ داک، Prefetch و Serve-Stale می‌توانند باعث ابهام در مشاهده انقضای TTL شوند؛ خاموش کردنشان باعث می‌شود شمارش معکوس TTL و انقضای دقیق در ثانیه ۳۰ و ۹۰ کاملاً شفاف دیده شود. همچنین خاموش کردن qname-minimisation باعث می‌شود در Wireshark یک Referral تمیز و تک‌بسته‌ای برای زیردامنه دیده شود.",
            ),
            (
                "تفاوت TTL برای CNAME (۳۰ ثانیه)، A (۹۰ ثانیه) و Negative Cache (۳۰ ثانیه)",
                "این اختلاف ۳برابری باعث می‌شود در آزمایش دوم بخش ۵.۶، پس از ثانیه ۳۰ رکورد CNAME دوباره از Parent گرفته شود (TTL برگردد روی ~30) در حالی که رکورد A هنوز از کش Resolver با IP قدیمی و TTL باقی‌مانده (~57 ثانیه) پاسخ داده می‌شود — بهترین اثبات عملی استقلال TTL هر رکورد در کش.",
            ),
            (
                "تنظیم infra-host-ttl: 5 و flush_infra در Unbound",
                "در تست واقعی سناریو ۱۴ متوجه شدیم Unbound به‌طور پیش‌فرض سرور بالادستی خاموش‌شده را ۹۰۰ ثانیه (۱۵ دقیقه!) در infra-cache از کارافتاده نگه می‌دارد. با کاهش infra-host-ttl به ۵ ثانیه و افزودن flush_infra به دستور flush، بلافاصله پس از روشن شدن مجدد DNS بیمارستان دوم، سرویس بدون معطلی بازیابی می‌شود.",
            ),
        ],
        kind="why",
    )

    add_h2(doc, "۱.۳ اسکریپت‌های کنترلی آماده برای روز ارائه (dns-ctl.sh)")
    add_body(
        doc,
        "روی هر سه میزبان اسکریپت /lab/dns/dns-ctl.sh قرار دادیم تا در جلسه ارائه بدون دستکاری دستی فایل‌های Zone و بدون استرس خطای تایپی، تمام تغییرات و آزمایش‌های DNS را با یک دستور اجرا کنید:",
    )
    add_code_block(
        doc,
        "دستورات پرکاربرد در جلسه ارائه (از Node Shell در داشبورد یا کنسول GNS3):",
        """# روی WebServer (10.40.0.58 - Parent Authoritative):
/lab/dns/dns-ctl.sh status               # وضعیت BIND9
/lab/dns/dns-ctl.sh switch-to-backup     # تغییر dispatch -> backup.hospital-b.emergency.test (بخش 12)
/lab/dns/dns-ctl.sh switch-to-primary    # بازگشت dispatch -> center.emergency.test
/lab/dns/dns-ctl.sh ttl-cname-alt        # تغییر CNAME آزمایشی به ttl-alt (سناریو 12 - آزمایش 1)
/lab/dns/dns-ctl.sh ttl-a-change 10.40.0.62  # تغییر فقط رکورد A آزمایشی (سناریو 12 - آزمایش 2)
/lab/dns/dns-ctl.sh ttl-reset            # برگرداندن رکوردهای TTL به حالت اولیه
/lab/dns/dns-ctl.sh neg-add negtest 10.40.0.60   # ساخت رکورد پس از NXDOMAIN (سناریو 13)
/lab/dns/dns-ctl.sh neg-del negtest      # حذف رکورد آزمایشی Negative Caching
/lab/dns/dns-ctl.sh stop | start         # خاموش/روشن کردن Parent DNS (سناریو 15)

# روی HTTPclientB (10.40.0.36 - Child Authoritative):
/lab/dns/dns-ctl.sh stop | start | status  # خاموش کردن DNS زیردامنه برای سناریو 14

# روی HTTPclient (10.40.0.4 - Caching Resolver):
/lab/dns/dns-ctl.sh status               # وضعیت Unbound
/lab/dns/dns-ctl.sh flush                # پاک کردن کش emergency.test قبل از شروع آزمایش تازه
/lab/dns/dns-ctl.sh dump-cache           # نمایش محتوای زنده کش Resolver و TTLهای باقی‌مانده""",
    )

    add_h2(doc, "۱.۴ خلاصه نتایج تست‌های واقعی انجام‌شده (سناریوهای ۱۱ تا ۱۴)")
    add_body(
        doc,
        "اسکریپت scripts/verify_dns.py تمام آزمایش‌های زیر را به‌صورت زنده روی کانتینرها اجرا کرد و خروجی کامل آن در logs/phase1_dns_verification.log و فایل ضبط بسته در captures/scenario11_dns_delegation.pcap ذخیره شده است:",
    )

    if DNS_LOG.is_file():
        log_text = DNS_LOG.read_text(encoding="utf-8", errors="replace")
        # Extract concise verified highlights from the real log (excluding stale pre-fix S14 line)
        highlights = []
        seen = set()
        for line in log_text.splitlines():
            s = line.strip()
            if not s or s.endswith("-> backup.hospital-b.emergency.test:"):
                continue
            keep = any(
                s.startswith(prefix)
                for prefix in (
                    "[WebServer",
                    "[HTTPclient",
                    "Cold answer",
                    "Warm answer",
                    "Authoritative  :",
                    "Resolver (old)",
                    "Resolver (new)",
                    "Resolver (t=0)",
                    "Resolver (t=33)",
                    "Resolver (t=93)",
                    "Saved capture",
                    "(a) Parent ",
                    "(b) Cached ",
                    "(c) Uncached ",
                    "(d) After Child restart",
                    "backup.hospital-b.emergency.test. 90",
                )
            )
            if not keep and ("status: NXDOMAIN" in s or "status: SERVFAIL" in s):
                keep = True
            if keep and s not in seen:
                seen.add(s)
                highlights.append(s)
        snippet = "\n".join(highlights[:36])
    else:
        snippet = "(در انتظار تکمیل اجرای verify_dns.py)"

    add_table(
        doc,
        ["سناریو", "آزمایش انجام‌شده", "نتیجه مشاهده‌شده و شاهد"],
        [
            [
                "تست پایه + پرچم‌ها",
                "بررسی تمام رکوردهای بخش ۵.۲ و ۵.۳ + مقایسه پاسخ مستقیم (@10.40.0.58) با Resolver (@10.40.0.4) و socket.gethostbyname در پایتون",
                "پاسخ مستقیم دارای پرچم aa (Authoritative Answer) و TTL ثابت است؛ پاسخ Resolver بدون پرچم aa است و در کوئری دوم TTL کاهش می‌یابد (پاسخ از کش بدون مراجعه به Parent).",
            ],
            [
                "سناریو ۱۱\nDelegation",
                "تخلیه کش، کوئری node.hospital-b.emergency.test و ضبط ترافیک پورت ۵۳ روی Resolver",
                "Parent با ANSWER: 0 و AUTHORITY: NS + ADDITIONAL: Glue (10.40.0.36) ارجاع (Referral) داد؛ Resolver به 10.40.0.36 وصل شد، جواب را گرفت و در کوئری دوم هیچ ترافیک بالادستی ارسال نشد. ذخیره در captures/scenario11_dns_delegation.pcap.",
            ],
            [
                "سناریو ۱۲\nTTL مستقل",
                "آزمایش ۱: تغییر CNAME (30s) و انتظار واقعی تا انقضا.\nآزمایش ۲: تغییر فقط رکورد A (90s) و بررسی در t=0، t=33s و t=93s.",
                "در آزمایش ۱ پس از پایان ۳۰ ثانیه، Resolver به مقصد جدید رفت. در آزمایش ۲ در ثانیه ۳۳، CNAME دوباره Refresh شد (TTL≈30) اما IP همچنان از کش A قبلی (باقی‌مانده ~57s) آمد و پس از پایان ۹۰ ثانیه IP جدید 10.40.0.62 برگشت.",
            ],
            [
                "سناریو ۱۳\nNegative Cache",
                "پرس‌وجوی نام ناموجود negtest.emergency.test (دریافت NXDOMAIN)، سپس افزودن رکورد در Parent و مقایسه قبل/بعد از ۳۰ ثانیه",
                "بلافاصله پس از ساخت رکورد، Authoritative پاسخ NOERROR (10.40.0.60) داد ولی Resolver تا پایان TTL منفی ۳۰ ثانیه همچنان NXDOMAIN داد؛ پس از انقضا، NOERROR برگشت.",
            ],
            [
                "سناریو ۱۴\nقطع DNS زیردامنه",
                "کش کردن node.hospital-b، توقف Child BIND9 روی 10.40.0.36 و تست ۳ نوع کوئری",
                "دامنه اصلی (center.emergency.test): موفق (NOERROR). رکورد کش‌شده زیردامنه (node.hospital-b): موفق از کش (TTL=87). رکورد کش‌نشده زیردامنه (backup.hospital-b): خطای Timeout / SERVFAIL چون سرور مسئول 10.40.0.36 خاموش است. پس از روشن کردن مجدد Child، بدون نیاز به flush خودکار بازیابی و موفق شد.",
            ],
        ],
        col_widths_cm=[2.6, 5.8, 8.8],
    )

    add_code_block(doc, "گزیده خروجی واقعی ثبت‌شده در logs/phase1_dns_verification.log:", snippet)

    add_callout(
        doc,
        "اگر TA در جلسه ارائه درباره DNS پرسید چه بگوییم؟ (تقلب مفهومی سریع)",
        [
            (
                "فرق نام سیستم، نام سرور DNS و نام سرویس چیست؟ (بخش ۵.۳)",
                "در بیمارستان دوم هر سه نام node، ns1 و backup به IP یکسان 10.40.0.36 اشاره دارند، ولی نقش منطقی‌شان جداست: node هویت خود ماشین میزبان است، ns1 نقش زیرساختی سرور نام‌گذاری است (در رکورد NS و Glue استفاده می‌شود)، و backup نقش سرویس جایگزین است تا اگر فردا سرویس به ماشین دیگری رفت فقط A رکورد backup یا CNAME رکورد dispatch عوض شود نه کد برنامه‌ها.",
            ),
            (
                "از کجا بفهمیم جواب از Cache آمده نه از Authoritative؟",
                "دو نشانه قطعی در خروجی dig و Wireshark: (۱) نبودن پرچم aa در هدر پاسخ Resolver (در حالی که پاسخ مستقیم سرور Authoritative پرچم aa دارد)، و (۲) کاهش تدریجی عدد TTL در پرس‌وجوهای پشت‌سرهم + نبودن بسته خروجی از Resolver به 10.40.0.58 یا 10.40.0.36 در Wireshark.",
            ),
            (
                "فرق واقعی NXDOMAIN، پاسخ منفی کش‌شده و SERVFAIL چیست؟ (بخش ۵.۷)",
                "NXDOMAIN یعنی سرور مسئول در دسترس بوده و رسماً اعلام کرده این نام وجود ندارد. پاسخ منفی کش‌شده یعنی Resolver همان NXDOMAIN قبلی را تا پایان TTL فیلد Minimum در رکورد SOA (اینجا ۳۰ ثانیه) نگه داشته و حتی اگر نام همین الان اضافه شود، تا انقضای کش همچنان NXDOMAIN می‌دهد. اما SERVFAIL (یا Timeout) یعنی سرور مسئول در دسترس نیست یا نتوانست پاسخ بدهد (مثل وقتی Child DNS را در سناریو ۱۴ خاموش کردیم).",
            ),
            (
                "چرا در آزمایش ۲ (تغییر رکورد A) بعد از ۳۳ ثانیه هنوز IP قدیمی آمد؟",
                "چون کش DNS هر Resource Record را با TTL مستقل خودش ذخیره می‌کند. زنجیره ttl-alias (CNAME با TTL=30s) و ttl-target (A با TTL=90s) جداگانه کش می‌شوند. در ثانیه ۳۳ فقط CNAME منقضی و دوباره از Parent گرفته شد، اما Resolver برای هدف آن (ttl-target) هنوز یک رکورد A معتبر با حدود ۵۷ ثانیه زمان باقی‌مانده در کش داشت، پس تا پایان ۹۰ ثانیه دوباره برای رکورد A به Parent مراجعه نکرد.",
            ),
        ],
        kind="qa",
    )

    # Placeholder note for upcoming phases
    add_h1(doc, "مراحل بعدی (در ادامه کار به همین فایل اضافه می‌شوند)")
    add_bullet(doc, "مرحله ۲ — سامانه TCP مدیریت رخدادها: ", "طراحی پروتکل Length-Prefixed JSON، مدیریت چند کلاینت هم‌زمان با بافر مجزا، Application ACK، تشخیص تکراری و تعارض شناسه با SQLite، و تست سناریوهای ۱ تا ۶ و ۱۵ و ۱۷.")
    add_bullet(doc, "مرحله ۳ — سامانه UDP دستورالعمل‌های اضطراری: ", "طراحی فرستنده هم‌زمان و گیرنده با ACK، Timeout، Retry محدود، تشخیص تکراری و مدیریت ACKهای نامعتبر/تأخیردار (سناریوهای ۷ تا ۱۰).")
    add_bullet(doc, "مرحله ۴ — انتقال سرویس، سناریوهای ترکیبی و داشبورد ارائه: ", "انتقال کنترل‌شده به بیمارستان B (بخش ۱۲)، ۳ سناریوی ترکیبی با قطع لینک RIPv2 (بخش ۱۳)، مستند پروتکل (بخش ۱۸)، بخش‌های امتیازی و افزودن پنل کنترل زنده به داشبورد.")

    doc.save(OUT_DOCX)
    print(f"Generated Persian walkthrough Word doc -> {OUT_DOCX} ({OUT_DOCX.stat().st_size} bytes)")


if __name__ == "__main__":
    build_doc()
