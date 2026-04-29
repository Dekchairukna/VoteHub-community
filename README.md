# VoteHub ชุมชน

ระบบเว็บโหวตออนไลน์ด้วย Flask/Python ใช้ได้กับโหวตคณะหมอลำ โครงการหมู่บ้าน การประกวด หรือหัวข้อทั่วไป

## ฟีเจอร์

- แอดมินล็อกอิน
- สร้างหัวข้อโหวตได้หลายหัวข้อ
- เพิ่มตัวเลือกโหวตพร้อมรายละเอียดและลิงก์รูปภาพ
- หน้าโหวตสาธารณะพร้อม QR Code
- ผู้โหวตกรอก ชื่อ-สกุล, หมู่ที่, บ้านเลขที่
- กันโหวตซ้ำ: 1 บ้านเลขที่ / 1 โหวต / 1 หัวข้อ
- ดูผลคะแนนและรายชื่อผู้โหวต
- Export Excel
- รองรับ SQLite ในเครื่อง และ PostgreSQL บน Railway ผ่าน DATABASE_URL

## รันในเครื่อง

```bash
cd votehub_community
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```

เปิดเว็บ: http://127.0.0.1:8000

แอดมินเริ่มต้น:

```text
username: admin
password: admin123
```

## ตั้งค่าบน Railway

แนะนำเพิ่ม Environment Variables:

```text
SECRET_KEY=ใส่รหัสลับยาวๆ
ADMIN_USERNAME=admin
ADMIN_PASSWORD=รหัสผ่านใหม่
```

ถ้าเพิ่ม PostgreSQL service ใน Railway ระบบจะใช้ `DATABASE_URL` อัตโนมัติ

## อัป GitHub

```bash
git init
git add .
git commit -m "Initial VoteHub community voting system"
git branch -M main
git remote add origin https://github.com/USERNAME/REPO_NAME.git
git push -u origin main
```

## Deploy Railway

1. New Project
2. Deploy from GitHub repo
3. เลือก repo นี้
4. เพิ่ม PostgreSQL service ถ้าต้องการฐานข้อมูลถาวร
5. Generate Domain ใน Settings > Networking



## เพิ่มตัวเลือกโดยผู้ใช้ทั่วไป

ระบบนี้กำหนดให้แอดมินเป็นคนสร้างหัวข้อโหวตเท่านั้น แต่ประชาชนหรือผู้ใช้ทั่วไปสามารถกดปุ่ม `+ เพิ่มตัวเลือกโหวต` ในหน้าหัวข้อโหวต เพื่อเพิ่มชื่อคณะหมอลำ / โครงการ / ผู้เข้าประกวด ได้เองโดยไม่ต้องล็อกอิน

รายการที่เพิ่มจากหน้าสาธารณะจะเปิดให้โหวตทันที และแอดมินยังสามารถเข้าไปแก้ไข ซ่อน หรือลบรายการได้จากหน้าแอดมิน
# VoteHub-community
