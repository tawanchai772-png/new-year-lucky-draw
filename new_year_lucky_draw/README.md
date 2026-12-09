# ระบบสุ่มจับรางวัลปีใหม่ (New Year Lucky Draw System)

เว็บแอปพลิเคชันสำหรับสุ่มจับรางวัลงานเลี้ยงปีใหม่ระดับองค์กร พร้อมฐานข้อมูล SQLite ระบบนำเข้า Excel/CSV/Google Sheets ระบบจัดการรูปภาพ และหน้าจอโปรเจกเตอร์

## วิธีเปิดใช้งานบนเครื่อง (Local)
1. แตกไฟล์ `.zip` และติดตั้งไลบรารี: `pip install -r requirements.txt`
2. รัน `python3 app.py` (หรือดับเบิลคลิก `run.bat` บน Windows / `bash run.sh` บน macOS/Linux)
3. เปิดเบราว์เซอร์ไปที่ `http://127.0.0.1:8080`

## วิธีนำขึ้น Cloud (Deploy Online)
โปรเจกต์รองรับตัวแปร `PORT` และ `0.0.0.0` พร้อมไฟล์ `requirements.txt`, `Procfile`, `Dockerfile` และ `render.yaml`:
- **Render.com / Railway.app**: อัปโหลดโฟลเดอร์ขึ้น GitHub แล้วเชื่อมต่อกับ Render หรือ Railway ระบบจะติดตั้งจาก `requirements.txt` และรัน `python3 app.py` ให้อัตโนมัติ
- **Docker / Google Cloud Run**: รัน `docker build -t lucky-draw .` และ `docker run -p 8080:8080 lucky-draw`
