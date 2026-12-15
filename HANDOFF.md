# راهنمای تحویل و وضعیت پروژه دوم مهندسی اینترنت (Handoff & Runbook)

این فایل وضعیت دقیق پروژه روی شاخه `project-2` و مراحل اجرای زنده روی **GNS3 VM** را توضیح می‌دهد.

---

## ۱. وضعیت فعلی روی شاخه `project-2` (کدنویسی، تست محلی و مستندات کامل ✅)

| مرحله | موضوع | وضعیت | فایل‌های کلیدی و شواهد |
|---|---|---|---|
| **مرحله ۰** | محیط GNS3 VM، ایمیج `monet-ie-linux:2`، اسکریپت‌های خودترمیم و داشبورد `MedNet Ops` | ✅ کامل | `Start-Lab.cmd`، `Start-Dashboard.cmd`، `docker/Dockerfile.linux`، `dashboard/` |
| **مرحله ۱** | زیرساخت سلسله‌مراتبی DNS (Parent `WebServer`، Child `HTTPclientB`، Resolver `HTTPclient`) + سناریوهای ۱۱ تا ۱۴ | ✅ کامل و تست‌شده روی GNS3 | `dns/`، `scripts/deploy_dns.py`، `scripts/verify_dns.py`، `captures/scenario11_dns_delegation.pcap`، `logs/phase1_dns_verification.log` |
| **مرحله ۲** | سامانه TCP مدیریت رخدادها (پورت `9100`، Framing ۴بایتی، هم‌زمانی، App ACK، Idempotency، SQLite WAL) + سناریوهای ۱ تا ۶، ۱۵ و ۱۷ | ✅ کامل و تست‌شده روی GNS3 و لوکال | `app/protocol.py`، `app/storage.py`، `app/tcp_*.py`، `app/tcp-ctl.sh`، `scripts/verify_tcp.py`، `captures/scenario2_3_tcp_framing.pcap`، `captures/scenario4_tcp_retry_ack.pcap`، `logs/phase2_tcp_verification.log` |
| **مرحله ۳** | سامانه مستقل UDP دستورالعمل‌های اضطراری (پورت `9200`، هم‌زمانی با `select`، Timeout/Retry، Dedup، ACKهای نامعتبر/تأخیردار) + سناریوهای ۷ تا ۱۰ | ✅ کامل و تست‌شده روی GNS3 و لوکال | `app/udp_*.py`، `app/udp-ctl.sh`، `scripts/verify_udp.py`، `captures/scenario7_8_udp_retry_dedup.pcap`، `captures/scenario9_10_udp_concurrent_faults.pcap`، `logs/phase3_udp_verification.log` |
| **مرحله ۴** | انتقال کنترل‌شده سرویس (`migrate_service.py`)، خرابی لینک `RIPv2` و سناریوهای ترکیبی ۱۲، ۱۳.۱–۱۳.۳، ۱۶ (`verify_phase4.py`)، تست محلی (`tests/`)، مستند پروتکل (`PROTOCOL_SPEC.md`) و تحلیل Wireshark (`WIRESHARK_ANALYSIS.md`) | ✅ کامل و تست‌شده روی GNS3 و لوکال | `scripts/migrate_service.py`، `scripts/verify_phase4.py`، `logs/phase4_migration_combined.log`، `captures/scenario12_13_2_migration.pcap`، `captures/scenario16_13_1_13_3_rip_failover.pcap`، `tests/test_protocols_local.py`، `PROTOCOL_SPEC.md`، `WIRESHARK_ANALYSIS.md` |

---

## ۲. راه‌اندازی روی سیستم جدید (گام‌های باقی‌مانده برای اجرا و ضبط ویدئو)

1. **ایمپورت GNS3 VM در VMware Workstation:**
   - فایل `GNS3 VM.ova` را در VMware Workstation باز (`Open / Import`) کن.
   - پس از روشن شدن، IP نمایش‌داده‌شده در صفحه کنسول GNS3 VM را در فایل `lab-config.cmd` (مقدار `GNS3_VM_IP`) قرار بده.
2. **بارگذاری دو ایمیج Docker روی GNS3 VM:**
   - فایل `monet-ie-p2-images.tar.gz` را از هم‌گروهی بگیر و روی GNS3 VM بارگذاری کن:
     ```sh
     sudo docker image load -i monet-ie-p2-images.tar.gz
     ```
3. **ایمپورت توپولوژی در GNS3:**
   - در GNS3 از مسیر `File → Import portable project` فایل `lab/IE-P2-Lab.gns3project` را وارد کن.
4. **اجرا و تست خودکار مرحله ۴ + ذخیره لاگ و PCAPهای نهایی:**
   - با `Start-Lab.cmd` لاب را بالا بیاور و نودها را روشن کن.
   - در ترمینال ریپوزیتوری دستورات زیر را اجرا کن:
     ```powershell
     python scripts/deploy_dns.py
     python scripts/deploy_tcp.py
     python scripts/deploy_udp.py
     python scripts/verify_phase4.py
     ```
   - این اسکریپت به‌صورت خودکار خروجی زنده را در `logs/phase4_migration_combined.log` و بسته‌ها را در `captures/scenario12_13_2_migration.pcap` و `captures/scenario16_13_1_13_3_rip_failover.pcap` ذخیره می‌کند.
   - در صورت نصب بودن `python-docx`، با `python scripts/build_walkthrough_docx.py` فایل Word فارسی هم با لاگ واقعی مرحله ۴ به‌روزرسانی می‌شود.
5. **ضبط ویدئوی تحویل (بخش ۲۰.۱ داک):**
   - با کمک داشبورد `MedNet Ops` (`Start-Dashboard.cmd` → `http://127.0.0.1:38120/`) سناریوهای بخش‌های ۱۱، ۱۲ و ۱۳ را همراه با نمایش Wireshark/Packet Flow و لاگ‌ها ضبط کن.
