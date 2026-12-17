"""Build a clean, living Persian RTL Word walkthrough (IE_P2_Walkthrough_FA.docx) for Project 2."""

import pathlib
import textwrap
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Cm, Pt, RGBColor

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT_DOCX = ROOT / "IE_P2_Walkthrough_FA.docx"
DNS_LOG = ROOT / "logs" / "phase1_dns_verification.log"
TCP_LOG = ROOT / "logs" / "phase2_tcp_verification.log"
UDP_LOG = ROOT / "logs" / "phase3_udp_verification.log"
PHASE4_LOG = ROOT / "logs" / "phase4_migration_combined.log"
BONUS_LOG = ROOT / "logs" / "phase5_bonus_verification.log"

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
    rtl_el = OxmlElement("w:rtl")
    rtl_el.set(qn("w:val"), "1" if rtl else "0")
    rPr.append(rtl_el)


def set_para_rtl(para, rtl=True, center=False):
    pPr = para._p.get_or_add_pPr()
    for existing in pPr.findall(qn("w:bidi")):
        pPr.remove(existing)
    bidi_el = OxmlElement("w:bidi")
    bidi_el.set(qn("w:val"), "1" if rtl else "0")
    pPr.append(bidi_el)
    if center:
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif rtl:
        para.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    else:
        para.alignment = WD_ALIGN_PARAGRAPH.LEFT


def wrap_code_lines(code_text, max_width=94):
    """Wrap overly long code/log lines cleanly on whitespace so Word never splits tokens mid-word."""
    out = []
    for raw_line in code_text.strip().splitlines():
        if len(raw_line) <= max_width:
            out.append(raw_line)
            continue
        indent = len(raw_line) - len(raw_line.lstrip(" "))
        sub_indent = " " * min(indent + 4, 12)
        wrapped = textwrap.wrap(
            raw_line,
            width=max_width,
            subsequent_indent=sub_indent,
            break_long_words=False,
            break_on_hyphens=False,
        )
        out.extend(wrapped if wrapped else [raw_line])
    return "\n".join(out)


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


def add_code_block(doc, title, code_text, font_pt=7.8, max_width=94):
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
    p.paragraph_format.left_indent = Cm(0.2)
    p.paragraph_format.right_indent = Cm(0.2)
    p.paragraph_format.line_spacing = 1.15
    set_para_shading_and_border(p, HEX_CODE_BG, "left", HEX_CODE_BORDER, "14")
    r = p.add_run(wrap_code_lines(code_text, max_width=max_width))
    set_run_font(r, FONT_CODE, font_pt, color=COLOR_DARK, rtl=False)


def add_table(doc, headers, rows, col_widths_cm=None, ltr_cols=None):
    ltr_cols = set(ltr_cols or ())
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    set_table_rtl(table)

    if col_widths_cm:
        total_dxa = int(round(sum(col_widths_cm) * 567))
        tblPr = table._tbl.tblPr
        for tag in ("w:tblW", "w:tblLayout"):
            old = tblPr.find(qn(tag))
            if old is not None:
                tblPr.remove(old)
        tblPr.append(parse_xml(f'<w:tblW {nsdecls("w")} w:w="{total_dxa}" w:type="dxa"/>'))
        tblPr.append(parse_xml(f'<w:tblLayout {nsdecls("w")} w:type="fixed"/>'))
        tblGrid = table._tbl.find(qn("w:tblGrid"))
        if tblGrid is not None:
            for gc in list(tblGrid):
                tblGrid.remove(gc)
            for w in col_widths_cm:
                gc = OxmlElement("w:gridCol")
                gc.set(qn("w:w"), str(int(round(w * 567))))
                tblGrid.append(gc)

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
                7.9 if is_ltr else 9.2,
                color=COLOR_DARK,
                rtl=not is_ltr,
            )

    if col_widths_cm:
        for row in table.rows:
            for i, w in enumerate(col_widths_cm):
                w_dxa = int(round(w * 567))
                tcPr = row.cells[i]._tc.get_or_add_tcPr()
                old_tcW = tcPr.find(qn("w:tcW"))
                if old_tcW is not None:
                    tcPr.remove(old_tcW)
                tcPr.append(parse_xml(f'<w:tcW {nsdecls("w")} w:w="{w_dxa}" w:type="dxa"/>'))

    sp = doc.add_paragraph()
    set_para_rtl(sp, True)
    sp.paragraph_format.space_before = Pt(0)
    sp.paragraph_format.space_after = Pt(4)


def build_doc():
    doc = Document()
    for section in doc.sections:
        section.top_margin = Cm(1.7)
        section.bottom_margin = Cm(1.7)
        section.left_margin = Cm(1.5)
        section.right_margin = Cm(1.5)
        sectPr = section._sectPr
        if sectPr.find(qn("w:bidi")) is None:
            sectPr.append(OxmlElement("w:bidi"))

    add_title_block(doc)

    # Progress summary table
    add_h1(doc, "وضعیت پیشرفت مراحل پروژه دوم")
    add_table(
        doc,
        ["مرحله", "موضوع", "وضعیت فعلی", "خروجی کلیدی"],
        [
            ["مرحله ۰", "آماده‌سازی محیط GNS3، ایمیج لینوکس v2، اسکریپت‌های اجرا و داشبورد", "انجام و تست شد", "monet-ie-linux:2 + Start-Lab.cmd + داشبورد MedNet Ops"],
            ["مرحله ۱", "زیرساخت سلسله‌مراتبی DNS (بخش ۵ و سناریوهای ۱۱ تا ۱۴)", "انجام و تست شد", "سرورهای BIND9 والد/فرزند + Unbound + کپچر Delegation"],
            ["مرحله ۲", "پروتکل و سرویس TCP مدیریت رخدادها + Framing + Idempotency + SQLite", "انجام و تست شد", "سوکت خالص TCP:9100 + SQLite WAL + تست ۸ سناریو + ۲ PCAP"],
            ["مرحله ۳", "سامانه مستقل ارسال و دریافت دستورالعمل اضطراری روی UDP (بخش ۹)", "انجام و تست شد", "UDP:9200 هم‌زمان + Dedup + ACK نامعتبر/تأخیردار + ۲ PCAP"],
            ["مرحله ۴", "انتقال کنترل‌شده سرویس، خرابی مسیر RIPv2، سناریوهای ترکیبی و تحویل نهایی", "انجام و تست شد", "migrate_service.py + verify_phase4.py + ۲ PCAP + مستندات پروتکل و Wireshark"],
            ["بخش امتیازی و داشبورد", "بخش‌های امتیازی ۱۷.۱، ۱۷.۳، ۱۷.۴ + مانیتور زنده P2 و Reset Lab یک‌کلیکی", "انجام و تست شد", "R3 DNAT (EXTpc) + udp_sender.db + resume پس از انتقال + ۳ PCAP جدید + MedNet Ops P2"],
        ],
        col_widths_cm=[2.1, 6.2, 2.8, 6.9],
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
        col_widths_cm=[6.5, 11.5],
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
        ["نود در GNS3", "آدرس IP", "سرویس و نقش DNS", "مسیر فایل‌ها در پروژه و کانتینر"],
        [
            [
                "WebServer\n(مرکز فرماندهی)",
                "10.40.0.58",
                "BIND9 (named)\nParent Authoritative\nدامنه emergency.test\n(recursion خاموش)",
                "dns/parent/named.conf\ndns/parent/db.emergency.test\ndns/parent/dns-ctl.sh\n-> Container: /lab/dns/",
            ],
            [
                "HTTPclientB\n(بیمارستان B)",
                "10.40.0.36",
                "BIND9 (named)\nChild Authoritative\nزیردامنه hospital-b.emergency.test\n(recursion خاموش)",
                "dns/child/named.conf\ndns/child/db.hospital-b.emergency.test\ndns/child/dns-ctl.sh\n-> Container: /lab/dns/",
            ],
            [
                "HTTPclient\n(بیمارستان A)",
                "10.40.0.4",
                "Unbound\nCaching DNS Resolver\nفقط stub-zone به 10.40.0.58",
                "dns/resolver/unbound.conf\ndns/resolver/dns-ctl.sh\n-> Container: /lab/dns/",
            ],
        ],
        col_widths_cm=[2.9, 2.3, 5.2, 7.6],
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
            ["reports.emergency.test", "CNAME", "30s", "dispatch.emergency.test.", "نام مستعار زنجیره‌ای سرویس (از reports به dispatch و center) (Parent)"],
            ["hospital-b.emergency.test", "NS", "90s", "ns1.hospital-b.emergency.test.", "واگذاری واقعی (Delegation) زیردامنه بیمارستان دوم (Parent)"],
            ["ns1.hospital-b.emergency.test", "A (Glue)", "90s", "10.40.0.36", "رکورد Glue در Parent برای شکستن حلقه وابستگی نام سرور زیردامنه"],
            ["node.hospital-b.emergency.test", "A", "90s", "10.40.0.36", "نام سیستم بیمارستان دوم (فقط در Child Zone)"],
            ["backup.hospital-b.emergency.test", "A", "90s", "10.40.0.36", "محل اجرای سرویس جایگزین هنگام انتقال سرویس (فقط در Child Zone)"],
            ["ttl-alias / ttl-target / ttl-alt", "CNAME / A", "30s / 90s", "ttl-alias -> ttl-target (10.40.0.58)", "رکوردهای مستقل آزمایش TTL (بخش ۵.۶) بدون اختلال در سرویس اصلی"],
        ],
        col_widths_cm=[4.7, 1.7, 1.8, 4.3, 5.5],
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
        "روی هر سه میزبان اسکریپت /lab/dns/dns-ctl.sh قرار دادیم تا در جلسه ارائه بدون دستکاری دستی فایل‌های Zone و بدون استرس خطای تایپی، تمام تغییرات و آزمایش‌های DNS را با یک دستور از Node Shell داشبورد یا کنسول GNS3 اجرا کنید:",
    )
    add_code_block(
        doc,
        "روی WebServer (10.40.0.58 — Parent Authoritative):",
        """/lab/dns/dns-ctl.sh status                    # Check BIND9 status
/lab/dns/dns-ctl.sh switch-to-backup          # dispatch -> backup.hospital-b (Sec 12)
/lab/dns/dns-ctl.sh switch-to-primary         # dispatch -> center.emergency.test
/lab/dns/dns-ctl.sh ttl-cname-alt             # TTL test 1: point ttl-alias to ttl-alt
/lab/dns/dns-ctl.sh ttl-a-change 10.40.0.62   # TTL test 2: change only A record
/lab/dns/dns-ctl.sh ttl-reset                 # Restore original TTL test records
/lab/dns/dns-ctl.sh neg-add negtest 10.40.0.60  # Scenario 13: add record after NXDOMAIN
/lab/dns/dns-ctl.sh neg-del negtest           # Remove negative-cache test record
/lab/dns/dns-ctl.sh stop | start              # Scenario 15: stop or start Parent DNS""",
    )
    add_code_block(
        doc,
        "روی HTTPclientB (10.40.0.36 — Child Authoritative) و HTTPclient (10.40.0.4 — Resolver):",
        """# On HTTPclientB (Child Authoritative - Scenario 14):
/lab/dns/dns-ctl.sh stop | start | status

# On HTTPclient (Unbound Caching Resolver):
/lab/dns/dns-ctl.sh status                    # Check Unbound status
/lab/dns/dns-ctl.sh flush                     # Flush emergency.test cache + infra cache
/lab/dns/dns-ctl.sh dump-cache                # Inspect live cached RRsets and TTLs""",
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
        col_widths_cm=[2.7, 6.1, 9.2],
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

    # =========================================================================
    # PHASE 2: TCP INCIDENT MANAGEMENT SYSTEM
    # =========================================================================
    add_h1(doc, "مرحله ۲ — طراحی و پیاده‌سازی سامانه TCP مدیریت رخدادها (بخش‌های ۶، ۷، ۸)")
    add_body(
        doc,
        "در این مرحله کل سامانه ثبت، پیگیری و تغییر وضعیت رخدادهای اضطراری را با سوکت خالص پایتون (socket.SOCK_STREAM روی پورت 9100، بدون هیچ فریم‌ورک وب یا REST) پیاده‌سازی کردیم. "
        "تمام کلاینت‌ها و ابزار مدیریتی فقط از نام DNS (به‌طور پیش‌فرض dispatch.emergency.test یا reports.emergency.test) استفاده می‌کنند و در هر اتصال جدید، نام را مجدداً از Resolver (10.40.0.4) می‌پرسند تا بعداً در سناریو ۱۵ و انتقال سرویس (بخش ۱۲) بدون تغییر کد عمل کنند.",
    )

    add_h2(doc, "۲.۱ فایل‌های پیاده‌سازی‌شده و محل استقرار")
    add_table(
        doc,
        ["فایل در پروژه (پوشه app و مسیر /lab/app)", "نقش و مسئولیت فنی"],
        [
            ["app/protocol.py", "تعریف فریم ۴بایتی طول (Length-Prefixed UTF-8 JSON)، سقف اندازه 1 MiB، کلاس FrameBuffer مجزا برای هر اتصال، اعتبارسنجی دقیق پیام‌ها و تولید هش SHA-256 برای تشخیص تعارض request_id."],
            ["app/storage.py", "ذخیره‌سازی پایدار SQLite در حالت WAL و synchronous=FULL با دو جدول incidents و processed_requests که هر SUBMIT و UPDATE را در یک تراکنش اتمیک BEGIN IMMEDIATE ثبت می‌کند."],
            ["app/tcp_server.py", "سرور چندکلاینتی TCP (یک Thread مستقل + بافر مجزا به ازای هر کلاینت)، لاگ ساختاریافته JSONL، خاموش شدن تمیز و تزریق خطای کنترل‌شده drop-before-ack / delay-ack."],
            ["app/tcp_client.py", "کلاینت بیمارستان‌ها (submit / status / list / hold-session) با Resolve مجدد DNS در هر اتصال، تفکیک CONFIRMED / DEFINITE_ERROR / UNCERTAIN و تلاش مجدد محدود با حفظ request_id."],
            ["app/tcp_admin.py", "ابزار مدیریتی مرکز فرماندهی (update / status / list) برای اعمال تغییر وضعیت فقط روی ترتیب مجاز RECEIVED به IN_PROGRESS و سپس RESOLVED."],
            ["app/tcp_fault_tester.py", "برنامه مستقل تولید خطا و سناریوهای آزمایشی (partial-hold، incomplete-eof، coalesced، oversize-frame، concurrent-dup، invalid-suite)."],
            ["app/tcp-ctl.sh", "اسکریپت کنترل تک‌دستوری روی کانتینر (start / stop / kill-hard / arm-drop-before-ack / dump-db / reset-db / logs)."],
            ["scripts/deploy_tcp.py و verify_tcp.py", "استقرار خودکار روی WebServer، HTTPclient و HTTPclientB + اجرای خودکار ۸ سناریو (۱ تا ۶، ۱۵ و ۱۷) و ذخیره لاگ و ۲ فایل PCAP."],
        ],
        col_widths_cm=[5.9, 12.1],
        ltr_cols={0},
    )
    add_body(
        doc,
        "فایل‌های /lab/app/ روی هر سه میزبان مستقر شده‌اند؛ اما فقط در WebServer (مرکز فرماندهی) داخل /lab/start-services.sh فعال شده تا با بوت شدن کانتینر خودکار روی پورت 9100 بالا بیاید. "
        "نسخه موجود روی HTTPclientB عمداً خاموش نگه داشته شده تا در مرحله انتقال کنترل‌شده سرویس (بخش ۱۲) بعد از انتقال دیتابیس فعال شود و هم‌زمان دو سرور روی داده مشترک ننویسند.",
    )

    add_h2(doc, "۲.۲ ساختار فریم و عملیات پروتکل (TCP پورت 9100)")
    add_code_block(
        doc,
        "قالب فریم روی سیم (Wire Framing) و نمونه پیام‌های درخواست / پاسخ:",
        """Wire Frame:
  [ 4-byte unsigned big-endian length N (1 <= N <= 1,048,576) ] + [ N bytes UTF-8 JSON ]

Request:
  {"type":"SUBMIT","request_id":"req-s1-101","payload":{"incident_id":"INC-101",
   "origin":"hospital-a","category":"CARDIAC","priority":"CRITICAL","description":"..."}}

ACK:
  {"type":"ACK","request_id":"req-s1-101","operation":"SUBMIT","duplicate":false,
   "message":"...","data":{"incident":{...}},"server_host":"WebServer","timestamp":"..."}

ERROR:
  {"type":"ERROR","request_id":"req-s1-bad","error_code":"INVALID_TRANSITION",
   "message":"...","server_host":"WebServer","timestamp":"..."}

Allowed State Machine (strict):  RECEIVED  -->  IN_PROGRESS  -->  RESOLVED""",
    )

    add_callout(
        doc,
        "چرا دقیقاً این طراحی مهندسی را برای TCP انتخاب کردیم؟",
        [
            (
                "فریم‌بندی Length-Prefixed ۴بایتی به‌جای جداکننده خط جدید (\\n)",
                "چون TCP یک جریان بایت است نه پیام‌محور، با هدر ۴بایتی طول می‌توانیم هم متن‌های چندخطی/فارسی داخل description را بی‌دردسر منتقل کنیم، هم پیام‌های تکه‌تکه‌شده (Fragmented)، چسبیده‌به‌هم (Coalesced) و نیمه‌کاره را با دقت بایت‌به‌بایت جدا کنیم و اگر هدر طول از 1 MiB بیشتر یا صفر بود، قبل از مصرف حافظه، همان اتصال را کنترل‌شده ببندیم.",
            ),
            (
                "یک Thread و یک FrameBuffer کاملاً مستقل برای هر اتصال",
                "اگر بیمارستان A نصف یک پیام را بفرستد و اتصال را باز نگه دارد، فقط بافر اختصاصی همان Thread منتظر ادامه می‌ماند و هیچ تداخلی با بایت‌های دریافتی بیمارستان B یا پاسخ‌دهی به آن پیش نمی‌آید (سناریو ۲).",
            ),
            (
                "تفکیک سه‌گانه نتیجه در کلاینت (CONFIRMED / DEFINITE_ERROR / UNCERTAIN)",
                "اگر سرور پاسخ ERROR بدهد (مثلاً فیلد ناقص یا تغییر وضعیت غیرمجاز)، خطا قطعی است و کلاینت هرگز آن را خودکار تکرار نمی‌کند (کد خروج 2). اما اگر پیش از رسیدن Application ACK اتصال قطع یا Timeout شود، عملیات ممکن است روی سرور Commit شده باشد؛ پس کلاینت با حفظ دقیق همان request_id تلاش مجدد محدود می‌کند و اگر باز هم پاسخی نگرفت وضعیت را «نامشخص / تأییدنشده» (کد خروج 3) اعلام می‌کند.",
            ),
            (
                "تراکنش اتمیک SQLite (BEGIN IMMEDIATE + WAL + synchronous=FULL)",
                "درج/تغییر در جدول incidents و ثبت نتیجه در processed_requests داخل یک تراکنش واحد انجام می‌شود. بنابراین حتی با توقف ناگهانی kill -9 (سناریو ۶) هرگز حالتی رخ نمی‌دهد که رخداد ثبت شده باشد ولی شناسه درخواستش ثبت نشده باشد یا برعکس؛ همچنین در ارسال هم‌زمان دو درخواست تکراری (سناریو ۵) قفل تراکنش تضمین می‌کند عملیات دقیقاً یک‌بار اجرا شود.",
            ),
            (
                "قلاب خطای یک‌بارمصرف drop-before-ack با TCP RST در سمت سرور",
                "برای سناریو ۴ وقتی دستور arm-drop-before-ack روی WebServer زده شود، سرور درخواست بعدی را کامل در SQLite ذخیره (Commit) می‌کند ولی بلافاصله قبل از ارسال فریم ACK با SO_LINGER=(1,0) اتصال را با RST می‌بندد. به این ترتیب کلاینت دقیقاً همان بسته اصلی را با همان request_id دوباره می‌فرستد و با پرچم duplicate=true نتیجه ثبت‌شده قبلی را می‌گیرد.",
            ),
        ],
        kind="why",
    )

    add_h2(doc, "۲.۳ دستورات آماده ارائه برای سامانه TCP")
    add_code_block(
        doc,
        "روی WebServer (مدیریت سرور، دیتابیس، تغییر وضعیت و تزریق خطا):",
        """/lab/app/tcp-ctl.sh status | start | stop | kill-hard
/lab/app/tcp-ctl.sh dump-db                     # Show incidents & processed_requests
/lab/app/tcp-ctl.sh arm-drop-before-ack         # Scenario 4: RST after commit, before ACK
python3 /lab/app/tcp_admin.py update --incident-id INC-DEMO-1 --status IN_PROGRESS
python3 /lab/app/tcp_admin.py update --incident-id INC-DEMO-1 --status RESOLVED""",
    )
    add_code_block(
        doc,
        "روی HTTPclient / HTTPclientB (ارسال گزارش، پیگیری و تست‌های Framing/خطا):",
        """python3 /lab/app/tcp_client.py submit --incident-id INC-DEMO-1 --origin hospital-a \\
    --category CARDIAC --priority CRITICAL --description "Demo alert" --request-id req-demo-1
python3 /lab/app/tcp_client.py list
python3 /lab/app/tcp_fault_tester.py partial-hold --incident-id INC-P \\
    --request-id req-p --hold-seconds 5
python3 /lab/app/tcp_fault_tester.py coalesced --prefix INC-C
python3 /lab/app/tcp_fault_tester.py concurrent-dup --op UPDATE --incident-id INC-DEMO-1 \\
    --request-id req-race --new-status IN_PROGRESS""",
    )

    add_h2(doc, "۲.۴ خلاصه نتایج تست‌های واقعی انجام‌شده (سناریوهای ۱ تا ۶، ۱۵ و ۱۷)")
    add_body(
        doc,
        "اسکریپت scripts/verify_tcp.py هر ۸ سناریوی TCP را زنده روی کانتینرهای GNS3 اجرا کرد و خروجی کامل آن در logs/phase2_tcp_verification.log و دو فایل ضبط بسته در captures/scenario2_3_tcp_framing.pcap و captures/scenario4_tcp_retry_ack.pcap ذخیره شده‌اند:",
    )

    add_table(
        doc,
        ["سناریو", "آزمایش اجراشده", "نتیجه واقعی مشاهده‌شده و شاهد"],
        [
            [
                "سناریو ۱\nعملکرد عادی",
                "ثبت گزارش از هر دو بیمارستان (هم از dispatch و هم زنجیره reports)، تغییر وضعیت مجاز و ارسال تغییر وضعیت‌های غیرمجاز و درخواست‌های نامعتبر",
                "گزارش‌های INC-101، INC-102 و INC-201 ثبت شدند؛ INC-101 به IN_PROGRESS و سپس RESOLVED رفت؛ پرش از RECEIVED به RESOLVED، برگشت به عقب و ۵ پیام نامعتبر همگی با DEFINITE_ERROR (تلاش=۱، بدون تکرار خودکار) رد شدند.",
            ],
            [
                "سناریو ۲\nهم‌زمانی و نیمه‌کاره",
                "ارسال نصف فریم از بیمارستان A و باز نگه داشتن اتصال به مدت ۴ ثانیه، هم‌زمان ثبت ۲ گزارش کامل از بیمارستان B، سپس تکمیل پیام A + تست قطع اتصال وسط فریم (incomplete-eof)",
                "هر دو گزارش بیمارستان B فوری CONFIRMED شدند؛ پس از ارسال نیمه دوم پیام A، گزارش INC-S2-A هم ثبت شد؛ پیام ناقصِ قطع‌شده (INC-S2-GHOST) ثبت نشد (NOT_FOUND). ضبط در scenario2_3_tcp_framing.pcap.",
            ],
            [
                "سناریو ۳\nترکیب پیام‌ها",
                "ارسال ۲ فریم چسبیده + ۱ فریم کامل و نصف بعدی + پیام معتبر/JSON خراب/نوع ناشناخته/پیام معتبر روی یک اتصال + تست فریم بزرگ‌تر از 1 MiB",
                "هر ۶ فریم معتبر ACK و هر ۲ فریم محتواخراب ERROR گرفتند و اتصال زنده ماند؛ فریم با طول غیرمجاز خطای FRAME_TOO_LARGE گرفت و فقط همان اتصال بسته شد در حالی که سرور سالم ماند.",
            ],
            [
                "سناریو ۴\nقطع قبل از ACK",
                "مسلح کردن arm-drop-before-ack روی WebServer و ثبت گزارش یک‌بار با retries=1 و یک‌بار با retries=3",
                "با retries=1 کلاینت دقیقاً وضعیت UNCERTAIN (کد ۳) داد و تکرار دستی همان request_id پاسخ duplicate=True گرفت؛ با retries=3 تلاش دوم خودکار وصل شد و با duplicate=True تأیید شد (فقط ۱ ردیف در SQLite). ضبط در scenario4_tcp_retry_ack.pcap.",
            ],
            [
                "سناریو ۵\nتکراری، تعارض و هم‌زمانی",
                "ارسال مجدد یکسان، ارسال همان request_id با محتوای متفاوت، ارسال incident_id تکراری با request_id جدید، دو Thread هم‌زمان UPDATE یکسان و تکرار UPDATE قدیمی پس از RESOLVED",
                "تکرار یکسان duplicate=True داد؛ تغییر محتوا REQUEST_ID_CONFLICT داد؛ incident تکراری DUPLICATE_INCIDENT_ID داد؛ در مسابقه ۲ Thread یکی duplicate=False و دیگری True شد؛ تکرار UPDATE قدیمی روی رخداد RESOLVED باعث برگشت وضعیت نشد.",
            ],
            [
                "سناریو ۶\nبازیابی پس از ری‌استارت",
                "توقف عادی (stop/start) و همچنین کشتن ناگهانی سرور با SIGKILL (kill -9) پس از ثبت INC-S6-KILL و سپس بررسی LIST و ارسال مجدد request_id قبلی",
                "در هر دو حالت (توقف عادی و kill -9) تمام رخدادها و جدول processed_requests کاملاً حفظ شدند و تکرار درخواست قبلی همچنان duplicate=True برگرداند.",
            ],
            [
                "سناریو ۱۵\nقطع DNS وسط TCP",
                "باز کردن اتصال TCP، توقف Parent BIND9 روی WebServer، ارسال پیام روی همان اتصال باز، سپس اتصال جدید با کش گرم و بعد از flush با کش سرد",
                "(الف) روی اتصال باز قبلی ثبت INC-S15 موفق بود؛ (ب) اتصال جدید با کش گرم Resolver موفق بود؛ (ج) پس از flush، اتصال جدید با خطای شفاف DNS (UNCERTAIN) شکست خورد؛ (د) پس از روشن شدن Parent DNS خودکار بازیابی شد.",
            ],
            [
                "سناریو ۱۷\nقطع مستقل سرویس TCP",
                "توقف سرور TCP روی پورت 9100 در حالی که شبکه و DNS سالم هستند و بررسی dig، ping و کلاینت TCP",
                "نام dispatch.emergency.test به 10.40.0.58 تبدیل شد (DNS سالم)، ping با 0% افت موفق بود (لایه ۳ سالم)، اما کلاینت TCP خطای ConnectionRefusedError گرفت (سرویس لایه ۷ خاموش).",
            ],
        ],
        col_widths_cm=[2.7, 6.1, 9.2],
    )

    if TCP_LOG.is_file():
        tlog = TCP_LOG.read_text(encoding="utf-8", errors="replace")
        thl = []
        for ln in tlog.splitlines():
            s = ln.strip()
            if any(
                s.startswith(p)
                for p in (
                    "[SCENARIO",
                    "Hospital A SUBMIT",
                    "Hospital B submitted",
                    "Invalid transitions",
                    "Part A",
                    "Part B",
                    "5a)",
                    "5b)",
                    "5c)",
                    "5e)",
                    "6a)",
                    "6b)",
                    "(a) ",
                    "(b) ",
                    "(c) ",
                    "(d) ",
                    "Saved capture",
                    "ALL PHASE 2",
                )
            ):
                thl.append(s)
        tsnippet = "\n".join(thl[:38])
    else:
        tsnippet = "(در انتظار تکمیل اجرای verify_tcp.py)"

    add_code_block(doc, "گزیده خروجی واقعی ثبت‌شده در logs/phase2_tcp_verification.log:", tsnippet)

    add_callout(
        doc,
        "اگر TA در جلسه ارائه درباره TCP پرسید چه بگوییم؟ (تقلب مفهومی سریع)",
        [
            (
                "چرا موفقیت تابع sendall() یا برقرار بودن TCP کافی نیست؟ (بخش ۷.۴)",
                "sendall() فقط یعنی بایت‌ها تحویل بافر کرنل سیستم خودمان شده؛ حتی TCP ACK لایه ۴ هم فقط یعنی کرنل مقصد بسته را گرفته، نه اینکه برنامه سرور آن را پردازش و در SQLite ذخیره کرده باشد. به همین دلیل فقط دریافت Application ACK (فریم JSON با type=ACK و request_id متناظر) موفقیت قطعی عملیات را تأیید می‌کند.",
            ),
            (
                "وقتی پیام ناقص وسط دو پیام معتبر می‌آید چه فرقی با خرابی Framing دارد؟ (بخش ۷.۲)",
                "اگر هدر ۴بایتی طول معتبر باشد (مرز پیام سالم است) ولی بدنه JSON خراب یا نوع عملیات ناشناخته باشد، سرور دقیقاً همان N بایت را مصرف می‌کند، یک فریم ERROR برمی‌گرداند و اتصال را باز نگه می‌دارد تا پیام‌های معتبر بعدی روی همان اتصال بدون اختلال پردازش شوند. اما اگر خود هدر طول نامعتبر باشد (صفر یا > 1 MiB)، دیگر مرز پیام‌های بعدی قابل تشخیص نیست پس فقط همان یک اتصال را تمیز می‌بندیم.",
            ),
            (
                "تفاوت ۳ حالت تکراری و تعارض در بخش ۷.۶ چیست؟",
                "(۱) همان request_id + همان محتوا ← تکرار سالم (Idempotent Retry): نتیجه ثبت‌شده قبلی با duplicate=true برمی‌گردد بدون تغییر دوباره وضعیت. (۲) همان request_id + محتوای متفاوت ← تعارض شناسه (REQUEST_ID_CONFLICT) و رد قطعی. (۳) request_id جدید + incident_id موجود ← جلوگیری از ثبت رخداد تکراری (DUPLICATE_INCIDENT_ID).",
            ),
            (
                "تفاوت سناریو ۱۵ (قطع DNS) با سناریو ۱۷ (قطع سرویس TCP) چیست؟",
                "در سناریو ۱۵ بعد از برقراری اتصال TCP، سوکت با چهارگانه (IP/Port مبدا و مقصد) کار می‌کند و دیگر کاری به DNS ندارد؛ پس اتصال بازِ فعلی ادامه می‌یابد، اتصال جدید تا قبل از انقضای TTL از کش Resolver جواب می‌گیرد و بعد از انقضای کش شکست می‌خورد. در سناریو ۱۷ هم IP (پینگ) و هم DNS کاملاً سالم‌اند، ولی چون هیچ پروسه‌ای روی پورت 9100 گوش نمی‌دهد، کرنل سرور با TCP RST (Connection Refused) جواب می‌دهد.",
            ),
        ],
        kind="qa",
    )

    # =========================================================================
    # PHASE 3: UDP EMERGENCY INSTRUCTION SERVICE
    # =========================================================================
    add_h1(doc, "مرحله ۳ — طراحی و پیاده‌سازی سامانه مستقل UDP دستورالعمل‌های اضطراری (بخش ۹)")
    add_body(
        doc,
        "در کنار سرویس TCP، یک سامانه کاملاً مستقل روی سوکت خالص UDP (پورت 9200) ساختیم که توقف سرویس TCP هیچ اثری روی آن ندارد (تست استقلال سناریو ۱۷). "
        "مرکز فرماندهی (WebServer — و بعداً محل جایگزین روی HTTPclientB) نقش فرستنده هم‌زمان دستورالعمل‌ها را دارد و هر دو بیمارستان (hospital-a.emergency.test و node.hospital-b.emergency.test) گیرنده‌های دائمی UDP هستند که بدون هیچ IP ثابت فقط از طریق DNS شناسایی می‌شوند.",
    )

    add_h2(doc, "۳.۱ فایل‌های سامانه UDP و محل استقرار")
    add_table(
        doc,
        ["فایل در پروژه (پوشه app و مسیر /lab/app)", "نقش و مسئولیت فنی"],
        [
            ["app/udp_protocol.py", "ساختار دیتاگرم‌های JSON برای INSTRUCTION، INSTRUCTION_ACK و INSTRUCTION_ERROR + اعتبارسنجی ۶ فیلد اجباری بخش ۹.۱ و هش SHA-256 برای تشخیص تعارض alert_id."],
            ["app/udp_receiver.py", "گیرنده دائمی بیمارستان روی UDP:9200 با جدول SQLite برای تشخیص تکراری (execution_count=1 و بازارسال ACK بدون اجرای دوباره)، رد تعارض ALERT_ID_CONFLICT و ۳ قلاب تزریق خطای کنترل‌شده."],
            ["app/udp_sender.py", "فرستنده هم‌زمان مبتنی بر یک سوکت SOCK_DGRAM و حلقه رویداد select() با Timeout و Retry محدود مستقل برای هر دستورالعمل، بررسی دقیق IP مبدأ و نام receiver در ACK، و مدیریت ACKهای نامعتبر/تکراری/دیرهنگام."],
            ["app/udp_fault_tester.py", "ابزار مستقل ارسال ACK جعلی/نامعتبر (شناسه اشتباه یا از بیمارستان اشتباه برای سناریو ۹) و تست تعارض محتوا روی alert_id تکراری."],
            ["app/udp-ctl.sh", "اسکریپت کنترل تک‌دستوری روی کانتینر (start / stop / status / dump-db / reset-db / arm-drop-first-instruction / arm-drop-first-ack / arm-delay-ack)."],
            ["scripts/deploy_udp.py و verify_udp.py", "استقرار و اتواستارت روی HTTPclient و HTTPclientB + اجرای خودکار سناریوهای ۷ تا ۱۰، بخش ۹.۴/۹.۵ و استقلال سناریو ۱۷ با ۲ فایل PCAP."],
        ],
        col_widths_cm=[5.9, 12.1],
        ltr_cols={0},
    )

    add_h2(doc, "۳.۲ ساختار دیتاگرم‌های UDP (پورت 9200)")
    add_code_block(
        doc,
        "قالب دیتاگرم‌های JSON (ارسال مستقیم در یک Datagram بدون لایه TCP):",
        """INSTRUCTION:
  {"type":"INSTRUCTION","alert_id":"ALT-S7","incident_id":"INC-101","priority":"CRITICAL",
   "destination":"hospital-a.emergency.test","instruction":"...","sender_host":"WebServer",
   "attempt":1,"timestamp":"..."}

INSTRUCTION_ACK:
  {"type":"INSTRUCTION_ACK","alert_id":"ALT-S7","incident_id":"INC-101","status":"ACCEPTED",
   "receiver":"hospital-a.emergency.test","receiver_host":"HTTPclient","duplicate":false,
   "message":"...","timestamp":"..."}

INSTRUCTION_ERROR:
  {"type":"INSTRUCTION_ERROR","alert_id":"ALT-S8","receiver":"hospital-a.emergency.test",
   "error_code":"ALERT_ID_CONFLICT","message":"...","timestamp":"..."}""",
    )

    add_callout(
        doc,
        "چرا دقیقاً این طراحی مهندسی را برای UDP انتخاب کردیم؟",
        [
            (
                "حلقه رویداد select() روی یک سوکت UDP مشترک برای چند دستورالعمل هم‌زمان",
                "همه دستورالعمل‌های هم‌زمان از یک سوکت ارسال می‌شوند و هرکدام تایمر، شمارنده تلاش (attempt) و وضعیت مستقل خود را دارند. به همین دلیل اگر بیمارستان A خاموش باشد (سناریو ۱۰) یا ACKش تأخیر داشته باشد (سناریو ۹)، ACK بیمارستان B بلافاصله تحویل و تأیید می‌شود بدون اینکه معطل بیمارستان A بماند.",
            ),
            (
                "اعتبارسنجی دوگانه ACK (تطبیق هم‌زمان alert_id + IP مبدأ + نام receiver)",
                "در UDP هر میزبانی می‌تواند یک بسته جعلی به پورت فرستنده بفرستد. فرستنده ما فقط زمانی ACK را می‌پذیرد که هم alert_id در لیست منتظران باشد، هم IP فرستنده بسته دقیقاً برابر IP Resolveشده مقصد باشد و هم فیلد receiver با نام بیمارستان هدف یکی باشد — بنابراین ACK جعلی از HTTPclientB به اسم hospital-a فوری رد می‌شود.",
            ),
            (
                "تفکیک دقیق «حذف دستورالعمل اول» (سناریو ۷) از «حذف ACK اول» (سناریو ۸)",
                "در سناریو ۷ گیرنده اولین دستورالعمل را اصلاً پردازش نمی‌کند، پس در تلاش دوم فرستنده، گیرنده آن را برای اولین‌بار اجرا می‌کند (duplicate=false). اما در سناریو ۸ گیرنده بار اول دستورالعمل را کامل اجرا کرده (execs=1) ولی اولین ACK را نمی‌فرستد؛ در تلاش دوم گیرنده تکراری بودن را تشخیص می‌دهد، عملیات را دوباره اجرا نمی‌کند (execs همچنان 1 می‌ماند!) و ACK را با duplicate=true بازارسال می‌کند.",
            ),
            (
                "رفتار شفاف در برابر ACK دیرهنگام پس از پایان تلاش‌ها (بخش ۹.۵)",
                "پس از پایان تعداد تلاش‌های مجاز، وضعیت دستورالعمل «تأییدنشده (UNCONFIRMED)» اعلام می‌شود (نه «عدم دریافت قطعی»، چون ممکن است گیرنده پردازش کرده و فقط ACK دیر رسیده باشد). اگر بعد از پایان بازه Retry یک ACK معتبر با تأخیر برسد، در پنجره post-linger با رویداد LATE_ACK_AFTER_EXHAUSTION ثبت و شفاف‌سازی می‌شود بدون اینکه ارسال مجدد یا اختلالی در سایر دستورالعمل‌ها ایجاد کند.",
            ),
        ],
        kind="why",
    )

    add_h2(doc, "۳.۳ دستورات آماده ارائه برای سامانه UDP")
    add_code_block(
        doc,
        "روی WebServer (فرستنده دستورالعمل‌ها):",
        """python3 /lab/app/udp_sender.py send --dest hospital-a.emergency.test --alert-id ALT-DEMO-1 \\
    --incident-id INC-DEMO-1 --priority CRITICAL --instruction "Prepare Trauma Bay 1"

python3 /lab/app/udp_sender.py batch --alerts-json '[
  {"alert_id":"ALT-B1","incident_id":"INC-DEMO-1","destination":"hospital-a.emergency.test",
   "priority":"CRITICAL","instruction":"Alert A"},
  {"alert_id":"ALT-B2","incident_id":"INC-DEMO-1","destination":"node.hospital-b.emergency.test",
   "priority":"HIGH","instruction":"Alert B"}
]'

/lab/app/udp-ctl.sh sender-logs 20""",
    )
    add_code_block(
        doc,
        "روی HTTPclient یا HTTPclientB (گیرنده بیمارستان و تزریق خطا):",
        """/lab/app/udp-ctl.sh status && /lab/app/udp-ctl.sh dump-db
/lab/app/udp-ctl.sh arm-drop-first-instruction   # Scenario 7: drop 1st instruction
/lab/app/udp-ctl.sh arm-drop-first-ack           # Scenario 8: drop 1st ACK after exec
/lab/app/udp-ctl.sh arm-delay-ack 2.5            # Scenario 9: delay ACK by 2.5s
/lab/app/udp-ctl.sh stop | start                 # Scenario 10: receiver outage""",
    )

    add_h2(doc, "۳.۴ خلاصه نتایج تست‌های واقعی انجام‌شده (سناریوهای ۷ تا ۱۰ و استقلال از TCP)")
    add_body(
        doc,
        "اسکریپت scripts/verify_udp.py تمام سناریوهای UDP را به‌صورت زنده اجرا کرد و خروجی کامل در logs/phase3_udp_verification.log و دو فایل ضبط بسته در captures/scenario7_8_udp_retry_dedup.pcap و captures/scenario9_10_udp_concurrent_faults.pcap ذخیره شده‌اند:",
    )

    add_table(
        doc,
        ["سناریو", "آزمایش اجراشده", "نتیجه واقعی مشاهده‌شده و شاهد"],
        [
            [
                "سناریو ۷\nحذف دستورالعمل اول",
                "مسلح کردن arm-drop-first-instruction روی Hospital A و ارسال ALT-S7 با timeout=1.5s و retries=3",
                "تلاش ۱ نادیده گرفته شد و Timeout خورد؛ تلاش ۲ موفق شد (CONFIRMED، attempts=2، duplicate=false) و execs=1 در دیتابیس گیرنده ثبت ماند. ضبط در scenario7_8_udp_retry_dedup.pcap.",
            ],
            [
                "سناریو ۸\nحذف اولین ACK + تعارض",
                "مسلح کردن arm-drop-first-ack روی Hospital A، ارسال ALT-S8 و سپس ارسال دستورالعمل متعارض با همان ALT-S8",
                "بار اول اجرا شد (execs=1) ولی ACK نفرستاد و Timeout خورد؛ تلاش ۲ با receiver_dedup=true و execs=1 و dups=1 تأیید شد! دستورالعمل متعارض با ALERT_ID_CONFLICT رد شد.",
            ],
            [
                "سناریو ۹\nهم‌زمانی + ACK خراب/تأخیردار",
                "ارسال هم‌زمان ALT-S9-A (با تأخیر ACK ۶ ثانیه) و ALT-S9-B + تزریق ACK با شناسه جعلی، ACK جعلی از IP اشتباه (Hospital B) و ACK تکراری + تست ACK دیرهنگام پس از پایان Retry",
                "ALT-S9-B فوری تأیید شد؛ هر ۳ ACK جعلی/اشتباه/تکراری دقیق رد و لاگ شدند و ALT-S9-A فقط با ACK واقعی خودش تأیید شد. در بخش B، ACK پس از انقضای Retry با LATE_ACK_AFTER_EXHAUSTION ثبت شد.",
            ],
            [
                "سناریو ۱۰\nقطع یک بیمارستان",
                "توقف سرویس UDP روی Hospital A در حالی که Hospital B فعال است و ارسال هم‌زمان به هر دو",
                "دستورالعمل Hospital B فوری روی تلاش ۱ CONFIRMED شد بدون معطلی؛ دستورالعمل Hospital A پس از ۳ تلاش به وضعیت UNCONFIRMED رفت. ضبط در scenario9_10_udp_concurrent_faults.pcap.",
            ],
            [
                "استقلال از TCP\n(تکمیل سناریو ۱۷)",
                "توقف کامل سرویس TCP روی WebServer و ارسال دستورالعمل UDP از WebServer به Hospital A",
                "با وجود خاموش بودن سرویس TCP، ارسال و دریافت دستورالعمل UDP (ALT-S17-INDEP) بدون هیچ مشکلی CONFIRMED شد.",
            ],
        ],
        col_widths_cm=[2.7, 6.1, 9.2],
    )

    if UDP_LOG.is_file():
        ulog = UDP_LOG.read_text(encoding="utf-8", errors="replace")
        uhl = []
        for ln in ulog.splitlines():
            s = ln.strip()
            if any(
                s.startswith(p)
                for p in (
                    "[SCENARIO",
                    "ALT-S7",
                    "ALT-S8",
                    "Verified Hospital A",
                    "Section 9.4",
                    "Part A",
                    "Part B",
                    "ALT-S10",
                    "Stopped TCP server",
                    "Saved capture",
                    "ALL PHASE 3",
                )
            ):
                uhl.append(s)
        usnippet = "\n".join(uhl[:32])
    else:
        usnippet = "(در انتظار تکمیل اجرای verify_udp.py)"

    add_code_block(doc, "گزیده خروجی واقعی ثبت‌شده در logs/phase3_udp_verification.log:", usnippet)

    add_callout(
        doc,
        "اگر TA در جلسه ارائه درباره UDP پرسید چه بگوییم؟ (تقلب مفهومی سریع)",
        [
            (
                "فرق واقعی نادیده گرفتن دستورالعمل در برنامه (سناریو ۷) با Packet Loss واقعی شبکه چیست؟ (بخش ۱۰.۳)",
                "در Packet Loss واقعی شبکه (مثلاً روی لینک خراب روتر)، بسته اصلاً به کارت شبکه مقصد نمی‌رسد و در Wireshark سمت گیرنده دیده نمی‌شود؛ اما در شبیه‌سازی کنترل‌شده سطح برنامه، دیتاگرم UDP به گیرنده می‌رسد (در Wireshark دیده می‌شود) ولی برنامه عمداً آن را پیش از پردازش Drop می‌کند تا رفتار Timeout و Retransmission فرستنده به شکل تکرارپذیر آزمایش شود.",
            ),
            (
                "چرا اعلام UNCONFIRMED در سناریو ۱۰ یا Timeout به معنی «نرسیدن قطعی» نیست؟ (بخش ۹.۳)",
                "چون در UDP فرستنده نمی‌تواند تشخیص دهد آیا خود INSTRUCTION در مسیر گم شده، گیرنده خاموش بوده، یا دستورالعمل واقعاً پردازش شده و فقط INSTRUCTION_ACK در راه برگشت گم یا تأخیر داشته (مثل سناریو ۸ و تست ACK دیرهنگام بخش ۹.۵). پس تنها تعبیر مهندسی درست «تأییدنشده (UNCONFIRMED)» است.",
            ),
            (
                "چطور جلوی این را گرفتید که ACK جعلی یا ACK یک دستورالعمل قبلی باعث تأیید اشتباه دستورالعمل جدید نشود؟ (بخش ۹.۵)",
                "فرستنده یک دیکشنری وضعیت به تفکیک alert_id دارد و هنگام دریافت هر دیتاگرم سه شرط را با هم چک می‌کند: (۱) وجود alert_id در جدول، (۲) برابری IP مبدأ بسته با IP Resolveشده بیمارستان هدف، و (۳) برابری فیلد receiver با نام دامنه مقصد. اگر alert قبلاً CONFIRMED شده باشد فقط DUPLICATE_ACK_IGNORED لاگ می‌شود و هیچ اثری روی alertهای منتظر دیگر ندارد.",
            ),
        ],
        kind="qa",
    )

    # =========================================================================
    # PHASE 4: MIGRATION, RIPv2 FAILOVER, COMBINED SCENARIOS & DELIVERY
    # =========================================================================
    add_h1(doc, "مرحله ۴ — انتقال کنترل‌شده سرویس، خرابی مسیر RIPv2، سناریوهای ترکیبی و تحویل نهایی")
    add_body(
        doc,
        "در مرحله ۴، چرخه کامل تاب‌آوری توزیع‌شده سامانه تکمیل شد: انتقال کنترل‌شده سرویس مدیریت رخدادها به بیمارستان دوم (بخش ۱۲)، "
        "تحلیل هم‌زمانی خطاهای TCP/UDP با خرابی لینک RIPv2 و کش قدیمی DNS (بخش ۱۳ و سناریو ۱۶)، مجموعه تست خودکار محلی با سوکت واقعی (tests/)، "
        "مستند رسمی پروتکل (PROTOCOL_SPEC.md — بخش ۱۸) و راهنمای تحلیل ترافیک Wireshark (WIRESHARK_ANALYSIS.md — بخش ۱۴).",
    )

    add_h2(doc, "۴.۱ ابزارها و فایل‌های اضافه‌شده در مرحله ۴")
    add_table(
        doc,
        ["فایل", "کاربرد و پوشش بندهای IE_P2.pdf"],
        [
            ["app/tcp-ctl.sh (checkpoint-db)", "تخلیه امن WAL فایل SQLite پیش از انتقال دیتابیس (PRAGMA wal_checkpoint(TRUNCATE))."],
            ["scripts/migrate_service.py", "انتقال کنترل‌شده سرویس بین WebServer و HTTPclientB (توقف سرور مبدأ، کپی incidents.db*، شروع سرور مقصد و تغییر رکورد CNAME با dns-ctl.sh)."],
            ["scripts/verify_phase4.py", "اجرای خودکار سناریوهای ۱۲ (۱۲.۱ تا ۱۲.۳)، ۱۶، ۱۳.۱، ۱۳.۲، ۱۳.۳ و تست امتیازی ۱۷.۳ به همراه ضبط ۲ فایل PCAP."],
            ["tests/test_protocols_local.py", "تست واحد/یکپارچه سوکت واقعی (TCP Framing، هم‌زمانی، تعارض شناسه، Crash/Restart، Migration، UDP Retry/Dedup/Spoof/Late ACK)."],
            ["PROTOCOL_SPEC.md", "مستند مختصر ۹بخشی پروتکل مطابق بخش ۱۸ برای نوشتن کلاینت مستقل توسط ارزیاب."],
            ["WIRESHARK_ANALYSIS.md", "جدول ۱۳ردیفه تحلیل بسته‌های بخش ۱۴ با فیلترهای دقیق Wireshark و شماره فریم‌های PCAPهای واقعی."],
            ["اسکریپت‌های ویندوز و tcp_client.py", "تشخیص خودکار VMX در OneDrive و IP با MAC/ARP، حذف CRLF در sync-dashboard-env.ps1، عبور از stub استور در install-dashboard-vm.ps1، صبر ۲۵ثانیه‌ای در cleanup-windows.ps1 و ثبت resolved_ip در خطای اتصال TCP."],
        ],
        col_widths_cm=[5.9, 12.1],
        ltr_cols={0},
    )

    add_h2(doc, "۴.۲ روند اجرای انتقال کنترل‌شده سرویس و سناریوهای ترکیبی")
    add_code_block(
        doc,
        "۱) اجرای تست خودکار محلی (بدون نیاز به GNS3 VM):",
        """python -m unittest discover -s tests -v""",
    )
    add_code_block(
        doc,
        "۲) انتقال کنترل‌شده سرویس به بیمارستان B (یا بازگشت به مرکز فرماندهی):",
        """python scripts/migrate_service.py to-backup
python scripts/migrate_service.py status
python scripts/migrate_service.py to-primary --sync-back --flush-resolver""",
    )
    add_code_block(
        doc,
        "۳) اجرای کامل سناریوهای زنده مرحله ۴ روی GNS3 VM:",
        """python scripts/verify_phase4.py""",
    )

    if PHASE4_LOG.is_file():
        p4_lines = PHASE4_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        p4_filtered = [
            ln for ln in p4_lines
            if not ln.startswith("    11:") and not ln.strip().startswith("cache")
        ]
        p4_snippet = "\n".join(p4_filtered[:40])
    else:
        p4_snippet = "(پس از راه‌اندازی GNS3 VM و اجرای python scripts/verify_phase4.py خروجی زنده در logs/phase4_migration_combined.log ثبت می‌شود)"
    add_code_block(doc, "گزیده خروجی واقعی سناریوهای مرحله ۴ (logs/phase4_migration_combined.log):", p4_snippet)

    add_callout(
        doc,
        "نکات کلیدی مرحله ۴ برای ارائه پیش ارزیاب (TA)",
        [
            (
                "چرا در تست قطع لینک R1–R3 با Docker باید هر دو سر لینک (R1:eth0 و R3:eth0) را down کرد؟",
                "در شبکه‌سازی Docker/veth زیر GNS3، پایین آوردن یک سرِ کابل (مثلاً فقط R1:eth0) سیگنال Carrier Down را به کانتینر سمت دیگر (R3:eth0) منتقل نمی‌کند؛ پس R3 تا انقضای تایمر ۱۸۰ ثانیه‌ای RIP مسیر مستقیم را نگه می‌دارد. پایین آوردن هر دو سرِ لینک دقیقاً معادل قطع شدن فیزیکی لینک روی هر دو روتر است تا همگرایی RIPv2 روی مسیر جایگزین R1–R2–R3 سریع و واقعی رخ دهد.",
            ),
            (
                "در سناریو ۱۳.۲ (انتقال سرویس + کش قدیمی DNS) چرا کلاینت بلافاصله به بیمارستان B وصل نمی‌شود؟",
                "چون Unbound رکورد dispatch.emergency.test → center.emergency.test (10.40.0.58) را با TTL=30s در کش دارد. پس از انتقال، تا پایان TTL کلاینت همچنان به 10.40.0.58 وصل می‌شود و ConnectionRefusedError می‌گیرد که آن را صادقانه UNCERTAIN گزارش می‌کند. به‌محض انقضای TTL، همان دستور با همان نام dispatch.emergency.test و همان request_id به 10.40.0.36 وصل شده و duplicate=true می‌گیرد.",
            ),
            (
                "در سناریو ۱۳.۳ اگر تعداد تلاش‌های UDP پیش از همگرایی RIPv2 تمام شود چه می‌شود؟",
                "فرستنده پس از اتمام max_retries وضعیت را UNCONFIRMED اعلام می‌کند (نه خطای قطعی). پس از همگرایی مسیر R1–R2–R3، ارسال مجدد کنترل‌شده با همان --alert-id قبلی انجام می‌شود؛ گیرنده در udp_receiver.db تشخیص تکراری می‌دهد و بدون اجرای دوباره (execution_count=1)، تأییدیه را با duplicate=true برمی‌گرداند.",
            ),
        ],
        kind="qa",
    )

    # =========================================================================
    # PHASE 5: BONUS EXTENSIONS (17.1, 17.3, 17.4) & LIVE P2 DASHBOARD
    # =========================================================================
    add_h1(doc, "بخش ۵ — قابلیت‌های امتیازی (۱۷.۱، ۱۷.۳، ۱۷.۴) و ارتقای داشبورد زنده MedNet Ops")
    add_body(
        doc,
        "برای پوشش بخش‌های امتیازی سند پروژه (بخش ۱۷) و کاهش کامل ریسک خطای انسانی در ارائه زنده، دو ارتقای کلیدی انجام شد: "
        "(۱) جایگزینی پایش قدیمی HTTP داشبورد با پایش زنده و غیرمزاحم تمام سرویس‌های پروژه دوم به همراه دکمه یک‌کلیکی Reset Lab و بازرس فریم‌های INCIDENT/ALERT؛ "
        "(۲) پیاده‌سازی دسترسی شبکه خارجی از طریق DNAT روی روتر R3 (بخش ۱۷.۱) و ماندگاری کامل وضعیت فرستنده UDP در SQLite و بازیابی پس از انتقال سرویس به بیمارستان B بدون اجرای تکراری (بخش‌های ۱۷.۳ و ۱۷.۴).",
    )

    add_h2(doc, "۵.۱ خلاصه فایل‌ها و قابلیت‌های اضافه‌شده")
    add_table(
        doc,
        ["فایل / مسیر", "نقش و پوشش بندهای IE_P2.pdf"],
        [
            ["dns/r3/saved-firewall.nft\ndns/parent/db.emergency.test", "قوانین ماندگار PREROUTING DNAT روی R3 (198.51.100.1:9100 → 10.40.0.58:9100 و 198.51.100.1:53/udp → 10.40.0.4:53) و رکورد A برای public.emergency.test (امتیازی ۱۷.۱)."],
            ["scripts/deploy_bonus.py", "استقرار قواعد nftables روی R3 و کلاینت خالص TCP (protocol.py، tcp_client.py) به همراه nameserver 198.51.100.1 روی EXTpc."],
            ["app/udp_sender.py\napp/udp-ctl.sh", "افزودن کلاس SenderAlertStore (جدول sent_alerts در /lab/app/state/udp_sender.db با WAL و synchronous=FULL) و زیرفرمان‌های pending و resume (امتیازی ۱۷.۳ و ۱۷.۴)."],
            ["scripts/migrate_service.py", "توسعه انتقال دیتابیس برای checkpoint و کپی هم‌زمان udp_sender.db* در کنار incidents.db* هنگام مهاجرت سرویس به HTTPclientB (امتیازی ۱۷.۴)."],
            ["scripts/verify_bonus.py", "راستی‌آزمایی خودکار ۱۷.۱ (با کپچر دوسویه eth3/eth2 روی R3 و جدول conntrack)، ۱۷.۳ فرستنده، و ۱۷.۴ مهاجرت + بازیابی UDP بدون اجرای تکراری."],
            ["dashboard/server.py\ndashboard/static/*\nscripts/reset_lab.py", "پایش زنده ۷ سرویس P2 (با خوانش غیرمزاحم کش Unbound از unbound-control تا TTL/کش تست TA به‌هم نخورد)، نشانگر خطای مسلح‌شده، بازرس JSON برای INCIDENT/ALERT و دکمه Reset Lab."],
        ],
        col_widths_cm=[5.6, 12.4],
        ltr_cols={0},
    )

    add_h2(doc, "۵.۲ دستورات اجرا و راستی‌آزمایی بخش‌های امتیازی و Reset Lab")
    add_code_block(
        doc,
        "استقرار، راستی‌آزمایی زنده بخش‌های امتیازی و بازنشانی سریع وضعیت پایه ارائه:",
        """python scripts/deploy_bonus.py
python scripts/verify_bonus.py
python scripts/reset_lab.py""",
    )

    if BONUS_LOG.is_file():
        b_lines = BONUS_LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        b_snippet = "\n".join(b_lines[:42])
    else:
        b_snippet = "(خروجی زنده پس از اجرای python scripts/verify_bonus.py در logs/phase5_bonus_verification.log ثبت می‌شود)"
    add_code_block(doc, "گزیده خروجی واقعی بخش‌های امتیازی (logs/phase5_bonus_verification.log):", b_snippet)

    add_callout(
        doc,
        "نکات کلیدی ارائه برای بخش‌های امتیازی ۱۷.۱، ۱۷.۳ و ۱۷.۴",
        [
            (
                "در بخش ۱۷.۱ چطور مطمئن می‌شویم ارتباط EXTpc واقعاً از NAT/DNAT عبور کرده و تقلب روتینگ نشده؟",
                "EXTpc در شبکه 198.51.100.0/30 است و تنها به IP عمومی 198.51.100.1 (نام public.emergency.test) وصل می‌شود. در کپچر سمت بیرون R3 (eth3) آدرس مقصد 198.51.100.1:9100 و در کپچر سمت داخل R3 (eth2) آدرس مقصد ترجمه‌شده 10.40.0.58:9100 دیده می‌شود؛ شمارنده بسته‌های nftables و جدول conntrack نیز ترجمه را ثابت می‌کنند.",
            ),
            (
                "در بخش ۱۷.۴ پس از انتقال مرکز فرماندهی به HTTPclientB (آدرس 10.40.0.36)، چرا بیمارستان A پیام ازسرگرفته‌شده را دوباره اجرا نمی‌کند؟",
                "زیرا وضعیت هشدار UNCONFIRMED (ALT-B174) همراه با همان alert_id اصلی داخل udp_sender.db به HTTPclientB منتقل شده است. وقتی HTTPclientB دستور udp_sender.py resume را می‌زند، گیرنده بیمارستان A در udp_receiver.db می‌بیند ALT-B174 قبلاً با همین هش محتوا اجرا شده (execution_count=1)، پس فقط duplicate_hits را به ۱ می‌رساند و ACK با duplicate=true برمی‌گرداند.",
            ),
            (
                "آیا مانیتور زنده داشبورد MedNet Ops در تست‌های TTL و کش سرد DNS تداخل ایجاد می‌کند؟",
                "خیر؛ برای DNS Resolver از فرمان مدیریتی unbound-control dump_cache استفاده کرده‌ایم که صرفاً حافظه کش فعلی و TTL باقی‌مانده را بدون ارسال هیچ کوئری DNS می‌خواند. بنابراین نه کش سرد گرم می‌شود و نه بسته‌ای در کپچر لینک‌ها تزریق می‌گردد.",
            ),
        ],
        kind="qa",
    )

    doc.save(OUT_DOCX)
    print(f"Generated Persian walkthrough Word doc -> {OUT_DOCX} ({OUT_DOCX.stat().st_size} bytes)")


if __name__ == "__main__":
    build_doc()
