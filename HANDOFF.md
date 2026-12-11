# راهنمای تحویل و ادامه پروژه دوم مهندسی اینترنت (Handoff Guide)

این فایل برای هم‌گروهی نوشته شده تا در کمتر از ۵ دقیقه دقیقاً بداند **تا الان چه کارهایی انجام و تست شده** و **دقیقاً چه بخش‌هایی برای تکمیل پروژه دوم باقی مانده است**.

---

## ۱. وضعیت فعلی روی شاخه `project-2` (تکمیل‌شده — ۱۷ معیار از ۲۱ معیار ≈ ۷۰٪ پروژه)

تمام توضیحات مفهومی، کدها، نتایج تست‌ها و سؤالات احتمالی TA در فایل `IE_P2_Walkthrough_FA.docx` ثبت شده است.

| مرحله | موضوع | وضعیت | فایل‌های کلیدی و شواهد |
|---|---|---|---|
| **مرحله ۰** | محیط GNS3 VM، ایمیج `monet-ie-linux:2`، اسکریپت‌های خودترمیم و داشبورد `MedNet Ops` | ✅ کامل | `Start-Lab.cmd`، `Start-Dashboard.cmd`، `docker/Dockerfile.linux`، `dashboard/` |
| **مرحله ۱** | زیرساخت سلسله‌مراتبی DNS (Parent `WebServer`، Child `HTTPclientB`، Resolver `HTTPclient`) + سناریوهای ۱۱ تا ۱۴ | ✅ کامل و تست‌شده | `dns/`، `scripts/deploy_dns.py`، `scripts/verify_dns.py`، `captures/scenario11_dns_delegation.pcap`، `logs/phase1_dns_verification.log` |
| **مرحله ۲** | سامانه TCP مدیریت رخدادها (پورت `9100`، Framing ۴بایتی، هم‌زمانی، App ACK، Idempotency، SQLite WAL) + سناریوهای ۱ تا ۶، ۱۵ و ۱۷ | ✅ کامل و تست‌شده | `app/protocol.py`، `app/storage.py`، `app/tcp_*.py`، `app/tcp-ctl.sh`، `scripts/deploy_tcp.py`، `scripts/verify_tcp.py`، `captures/scenario2_3_tcp_framing.pcap`، `captures/scenario4_tcp_retry_ack.pcap`، `logs/phase2_tcp_verification.log` |
| **مرحله ۳** | سامانه مستقل UDP دستورالعمل‌های اضطراری (پورت `9200`، هم‌زمانی با `select`، Timeout/Retry، Dedup، ACKهای نامعتبر/تأخیردار) + سناریوهای ۷ تا ۱۰ | ✅ کامل و تست‌شده | `app/udp_*.py`، `app/udp-ctl.sh`، `scripts/deploy_udp.py`، `scripts/verify_udp.py`، `captures/scenario7_8_udp_retry_dedup.pcap`، `captures/scenario9_10_udp_concurrent_faults.pcap`، `logs/phase3_udp_verification.log` |

> **داشبورد `MedNet Ops`:** دی‌کدر زنده `DNS`، `INCIDENT` (TCP:9100) و `ALERT` (UDP:9200) در تب `Packet Flow` فعال است و تمام دکمه‌های تک‌کلیکی سناریوها و Failover لینک روترها در تب `Node Shell → Quick Commands` آماده شده است.

---

## ۲. چطور محیط را روی سیستم خودت بالا بیاوری؟

1. شاخه `project-2` را از ریپازیتوری کلون یا پول بگیر:
   ```bash
   git clone -b project-2 https://github.com/parhamKIY/Internet-engineering-project-1.git
   ```
2. توپولوژی آماده GNS3 (`lab/IE-P2-Lab.gns3project` روی همین ریپازیتوری یا داخل فایل ZIP تحویلی) را در GNS3 از مسیر `File → Import portable project` وارد کن و دو ایمیج Docker (`monet-ie-router:1` و `monet-ie-linux:2`) را از فایل `monet-ie-p2-images.tar.gz` داخل بسته ZIP با دستور `sudo docker image load -i monet-ie-p2-images.tar.gz` روی GNS3 VM بارگذاری کن.
3. **اجرای تک‌کلیکی روی ویندوز (اسکریپت‌های قابل‌حمل داخل همین پوشه):**
   - فایل `lab-config.cmd` را باز کن و اگر IP سرور GNS3 VM تو متفاوت است فقط `GNS3_VM_IP` را تغییر بده (مسیرهای `gns3.exe`، `vmrun.exe` و فایل `.gns3` پروژه ایمپورت‌شده **خودکار** پیدا می‌شوند).
   - با دابل‌کلیک روی `Start-Lab.cmd`، پورت 3080 پاک‌سازی می‌شود، GNS3 VM بالا می‌آید و پروژه خودکار در GNS3 باز می‌شود.
   - با دابل‌کلیک روی `Start-Dashboard.cmd`، داشبورد `MedNet Ops` در صورت نبودن روی GNS3 VM تو **خودکار نصب می‌شود** و روی `http://127.0.0.1:38120/` باز می‌شود!
4. به‌محض روشن کردن نودها، همه سرویس‌های DNS، TCP (`WebServer:9100`) و UDP (`HTTPclient:9200` و `HTTPclientB:9200`) خودکار بالا می‌آیند! (و تمام اسکریپت‌های `scripts/deploy_*.py` و `scripts/verify_*.py` از طریق `scripts/lab_env.py` هم IP سرور VM را از `lab-config.cmd` می‌خوانند و هم `Project ID` جدید را **خودکار از Docker کانتینرها** پیدا می‌کنند — نیازی به ویرایش هیچ فایل پایتونی نیست):
   ```bash
   python scripts/deploy_dns.py
   python scripts/deploy_tcp.py
   python scripts/deploy_udp.py
   ```
4. برای اطمینان از سلامت همه چیز می‌توانی تست‌های خودکار مراحل ۱ تا ۳ را اجرا کنی:
   ```bash
   python scripts/verify_dns.py
   python scripts/verify_tcp.py
   python scripts/verify_udp.py
   ```

---

## ۳. دقیقاً چه کارهایی برای مرحله ۴ باقی مانده است؟ (≈ ۳۰٪ نهایی — ۴ معیار باقی‌مانده)

بخش‌های زیر را مطابق `IE_P2.pdf` انجام بده و در پایان، فصل مرحله ۴ را به `scripts/build_walkthrough_docx.py` اضافه کن و روی همین شاخه `project-2` کامیت کن:

### الف) انتقال کنترل‌شده سرویس به بیمارستان دوم (بخش ۱۲ داک — معیارهای ۲۰ و ۲۱)
زیرساخت این بخش قبلاً آماده شده است (`app/` روی `HTTPclientB` مستقر است و دستور تغییر DNS آماده است):
1. قبل از انتقال، چند گزارش ثبت و وضعیت یکی را تغییر بده (`WebServer` فعال است).
2. روی `WebServer` سرور TCP را متوقف کن:
   ```sh
   /lab/app/tcp-ctl.sh stop
   ```
3. فایل‌های دیتابیس SQLite (`/lab/app/state/incidents.db*`) را از `WebServer` به `/lab/app/state/` در `HTTPclientB` منتقل کن (مثلاً با `scp` یا `docker cp` از طریق GNS3 VM).
4. روی `HTTPclientB` سرویس جایگزین TCP را روی همان پورت `9100` روشن کن:
   ```sh
   /lab/app/tcp-ctl.sh start && /lab/app/tcp-ctl.sh status
   ```
5. روی `WebServer` رکورد `dispatch.emergency.test` را به `backup.hospital-b.emergency.test` تغییر بده:
   ```sh
   /lab/dns/dns-ctl.sh switch-to-backup
   ```
6. پاسخ Authoritative (`@10.40.0.58`) و Resolver (`@10.40.0.4`) را **قبل و بعد از پایان TTL سی ثانیه‌ای** ثبت کن.
7. بعد از انقضای TTL، از `HTTPclient` با همان نام قبلی `dispatch.emergency.test` (بدون تغییر کد!):
   - `list` بزن و اثبات کن گزارش‌های قبل از انتقال و وضعیتشان حفظ شده‌اند،
   - یک گزارش جدید ثبت کن و وضعیت یکی از گزارش‌های قبلی را تغییر بده،
   - یکی از `request_id`های قبل از انتقال را دوباره بفرست و ثابت کن `duplicate=True` برمی‌گرداند (عدم تکرار)،
   - از روی `HTTPclientB` یک دستورالعمل جدید UDP با `python3 /lab/app/udp_sender.py send ...` به `hospital-a.emergency.test` بفرست و تأیید بگیر!
8. خروجی تست + فایل PCAP را در `logs/phase4_migration_combined.log` و `captures/` ذخیره کن (و در پایان اگر لازم بود با `switch-to-primary` برگردان حالت اولیه).

### ب) سناریوی ۱۶ و ۳ سناریوی ترکیبی با قطع لینک RIPv2 (بخش ۱۳ داک — معیار ۱۹)
در داشبورد روی `R1` دکمه‌های `Failover: disable direct link` (`ip link set eth0 down`) و `Recovery: re-enable direct link` (`ip link set eth0 up`) آماده هستند:
1. **سناریو ۱۶ + ترکیبی ۱۳.۱:** حین ارسال درخواست TCP و دستورالعمل UDP، لینک مستقیم `R1–R3` را قطع کن؛ رفتار قبل از همگرایی RIPv2 (عدم موفقیت کاذب / Timeout کنترل‌شده) و ادامه عملیات بعد از همگرایی از مسیر جایگزین `R1–R2–R3` (بدون ثبت تکراری) را ثبت و ضبط (PCAP) کن.
2. **ترکیبی ۱۳.۲:** هم‌زمان قطع لینک + قطع DNS زیردامنه (`HTTPclientB`: `/lab/dns/dns-ctl.sh stop`) و تحلیل اثر Cache روی دامنه اصلی و زیردامنه.
3. **ترکیبی ۱۳.۳:** ترکیب انتقال سرویس به `Hospital B` + قطع لینک و بازیابی مسیر + بررسی حفظ داده‌ها و عدم تکرار درخواست‌ها.

### ج) تحلیل نهایی Wireshark، مستند کوتاه پروتکل و تحویل نهایی (بخش‌های ۱۴، ۱۸ و ۲۰)
1. **مستند پروتکل (بخش ۱۸):** یک فایل کوتاه ۱ تا ۲ صفحه‌ای (مثلاً `PROTOCOL_SPEC.md` یا PDF) شامل قالب فریم TCP، لیست عملیات و کدهای خطا، ماشین حالت، قواعد `request_id`/Idempotency، قالب دیتاگرم‌های UDP و قواعد Timeout/Retry/ACK validation (تمام جزئیات دقیقش در `app/protocol.py`، `app/udp_protocol.py` و `IE_P2_Walkthrough_FA.docx` موجود است).
2. **تحلیل Wireshark (بخش ۱۴):** بررسی و اسکرین‌شات کوتاه از PCAPهای ضبط‌شده در `captures/` (DNS Delegation، TCP Framing/Coalesced، TCP RST + Retry + Duplicate ACK، UDP Retry/Dedup/Spoof، و Failover/Migration).
3. **تحویل نهایی و ویدیو (بخش ۲۰):** چک کردن جدول ۲۱ معیار ارزیابی صفحات ۲۹–۳۰ `IE_P2.pdf` و ضبط ویدیو با کمک داشبورد `MedNet Ops`.
4. **بخش‌های امتیازی (بخش ۱۷ — اختیاری):** در صورت وقت اضافه، می‌توانید موارد ۱۷.۱ (DNAT بیرونی روی `R3` از `EXTpc`)، ۱۷.۲ (Secondary Authoritative DNS با AXFR)، ۱۷.۳ (ذخیره‌سازی پایدار گیرنده UDP — **نکته: همین الان با `udp_receiver.db` پیاده‌سازی شده و فقط تست ری‌استارتش را نشان بدهید!**) و ۱۷.۴ (انتقال `udp_receiver.db` هنگام Migration) را اضافه کنید.
