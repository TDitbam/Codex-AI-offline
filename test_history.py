#!/usr/bin/env python
"""Test script for history database"""

import sys
from datetime import datetime

# ทดสอบสร้างฐานข้อมูลด้วยโค้ดที่ให้มา
from codex_offline.core.history import create_database, get_statistics, insert_work_log

def test():
    # สร้างฐานข้อมูลใหม่
    print("Creating database...")
    conn = create_database("history.db")
    
    # ตรวจสอบว่ามีตารางแล้ว
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [row[0] for row in cursor.fetchall()]
    print(f"Tables created: {tables}")
    
    # เพิ่มตัวอย่างข้อมูล 5 รายการ
    now = datetime.now().isoformat()
    
    test_data = [
        ("task_001", now, "สร้างระบบบันทึกประวัติการทำงาน", "ระบบ SQLite ทำงานได้ตามต้องการ",
         "[คำสั่ง] python -c 'print(\"Hello\")'", "history.py", "[เทสต์] สร้างไฟล์สำเร็จ", "เสร็จ", "qwen3.5:4b", None),
        ("task_002", now, "เพิ่มฟีเจอร์ติดตั้งซอฟต์แวร์อัตโนมัติ", "ใช้ pip และ venv ในการติดตั้ง",
         "[คำสั่ง] python -m pip install --upgrade pip", "setup.py", "", "เสร็จ", "qwen3.5:4b", None),
        ("task_003", now, "ปรับระบบจัดการเวอร์ชัน", "คำนวณ version_number() ใหม่ด้วย tuple difference",
         "[ไฟล์] codex_offline/core/copy_version.py", "", "ผ่าน", "qwen3.5:4b", None),
        ("task_004", now, "ตรวจสอบระบบจัดการการอัปเดต", "ตรวจสอบ GitHub API และการลงนาม",
         "[คำสั่ง] python -c 'import urllib.request'", "update.py", "", "เสร็จ", "qwen3.5:4b", None),
        ("task_005", now, "สร้างเอกสาร README", "เขียนคำอธิบายการทำงาน",
         "[ไฟล์] codex_offline/README.md", "", "เสร็จ", "qwen3.5:4b", None),
    ]
    
    for i, data in enumerate(test_data):
        insert_work_log(
            conn, 
            task_id=data[0],
            timestamp=data[1],
            question=data[2],
            answer=data[3],
            commands=data[4],
            files_modified=data[5],
            tests=data[6],
            status=data[7],
            model=data[8]
        )
    
    # ดึงข้อมูลกลับมาตรวจสอบ
    stats = get_statistics(conn)
    
    print(f"\nTotal logs: {stats['total_logs']}")
    print("\nRecent 5 logs:")
    for log in stats["recent_5_logs"]:
        print(f"ID: {log['id']}, Task: {log['task_id']}, Status: {log['status']}, Model: {log['model']}")
    
    conn.close()
    print("\nDatabase created successfully with 5 sample records!")

if __name__ == "__main__":
    test()
