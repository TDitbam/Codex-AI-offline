"""บันทึกประวัติการทำงานทั้งหมดเข้า SQLite ใน codex_offline/core/history.py

ระบบนี้จะเก็บประวัติการใช้งาน AI, คำสั่งที่รัน, และการแก้ไขไฟล์ต่าง ๆ 
เพื่อให้สามารถเรียกดูย้อนหลังและวิเคราะห์รูปแบบการทำงานได้
"""
import sqlite3
from datetime import datetime
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent


def create_database(db_path="history.db"):
    """สร้างฐานข้อมูล SQLite สำหรับบันทึกประวัติการทำงาน
    
    Args:
        db_path: เส้นทางการไฟล์ฐานข้อมูล (กำหนดค่าเริ่มต้นใน main.py)
        
    Returns:
        connection: การเชื่อมต่อฐานข้อมูลที่พร้อมใช้งาน
    """
    if not isinstance(db_path, str):
        db_path = "history.db"
    
    conn = sqlite3.connect(PROJECT_DIR / db_path)
    conn.row_factory = sqlite3.Row
    
    cursor = conn.cursor()
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS work_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp TEXT NOT NULL,
            task_id TEXT NOT NULL,
            question TEXT,
            answer TEXT,
            commands TEXT,
            files_modified TEXT,
            tests TEXT,
            status TEXT,
            model TEXT,
            user_input TEXT,
            ai_response TEXT,
            memory_usage REAL,
            cpu_usage REAL,
            disk_usage REAL,
            hang_count INTEGER
        )
    """)
    
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS task_summary (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            summary TEXT,
            duration_seconds REAL,
            total_commands INTEGER,
            files_modified_count INTEGER
        )
    """)
    
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_log_timestamp ON work_log(timestamp)
    """)
    
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_log_task_id ON work_log(task_id)
    """)
    
    conn.commit()
    return conn


def insert_work_log(conn, task_id, timestamp, question, answer, commands, 
                   files_modified, tests, status, model, user_input=None, 
                   ai_response=None, memory_usage=None, cpu_usage=None,
                   disk_usage=None, hang_count=None):
    """เพิ่มบันทึกงานที่ใหม่ ๆ
    
    Args:
        conn: การเชื่อมต่อฐานข้อมูล
        task_id: รหัสประจำงานที่ทำการ (UUID)
        timestamp: เวลาเกิดเหตุการณ์
        question: คำถามของผู้ใช้
        answer: คำตอบของ AI
        commands: รายการคำสั่งที่รัน
        files_modified: ไฟล์ที่แก้ไขหรือสร้าง
        tests: ผลการทดสอบ
        status: สถานะงาน
        model: ชื่อโมเดลที่ใช้
        user_input: สิ่งที่ผู้ใช้กรอก
        ai_response: การตอบสนองของ AI
        memory_usage: การใช้หน่วยความจำ (GB)
        cpu_usage: การใช้ CPU (%)
        disk_usage: การใช้พื้นที่ดิสก์ (GB)
        hang_count: จำนวนโปรแกรมที่หยุดตอบสนอง
    """
    cursor = conn.cursor()
    
    query = """INSERT INTO work_log 
               (timestamp, task_id, question, answer, commands, files_modified, 
                tests, status, model, user_input, ai_response, memory_usage, 
                cpu_usage, disk_usage, hang_count) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"""
    
    cursor.execute(query, (timestamp, task_id, question, answer, commands,
                          files_modified, tests, status, model, user_input,
                          ai_response, memory_usage, cpu_usage, disk_usage, hang_count))
    
    conn.commit()
    return cursor.lastrowid


def insert_summary(conn, created_at, summary, duration_seconds, total_commands, files_modified_count):
    """เพิ่มสรุปงานที่ทำ
    
    Args:
        conn: การเชื่อมต่อฐานข้อมูล
        created_at: เวลาเริ่มต้นของงาน
        summary: สรุปงาน
        duration_seconds: ระยะเวลาการทำงาน (วินาที)
        total_commands: จำนวนคำสั่งทั้งหมดที่รัน
        files_modified_count: จำนวนไฟล์ที่แก้ไข
    """
    cursor = conn.cursor()
    
    query = """INSERT INTO task_summary 
               (created_at, summary, duration_seconds, total_commands, files_modified_count) 
               VALUES (?, ?, ?, ?, ?)"""
    
    cursor.execute(query, (created_at, summary, duration_seconds, total_commands, files_modified_count))
    conn.commit()
    return cursor.lastrowid


def get_work_by_task(conn, task_id):
    """ดึงประวัติงานจากtask_id
    
    Args:
        conn: การเชื่อมต่อฐานข้อมูล
        task_id: รหัสงาน
        
    Returns:
        dict: ข้อมูลงานที่เก็บไว้
    """
    cursor = conn.cursor()
    cursor.execute("""
        SELECT timestamp, question, answer, commands, files_modified, 
               tests, status, model, memory_usage, cpu_usage, disk_usage, hang_count
        FROM work_log WHERE task_id = ? ORDER BY id DESC LIMIT 10
        """, (task_id,))
    
    rows = cursor.fetchall()
    
    if not rows:
        return {}
    
    return {
        "timestamp": str(rows[0]["timestamp"]),
        "question": str(rows[0]["question"]),
        "answer": str(rows[0]["answer"]),
        "commands": str(rows[0]["commands"]),
        "files_modified": str(rows[0]["files_modified"]),
        "tests": str(rows[0]["tests"]),
        "status": str(rows[0]["status"]),
        "model": str(rows[0]["model"]),
        "memory_usage": rows[0]["memory_usage"],
        "cpu_usage": rows[0]["cpu_usage"],
        "disk_usage": rows[0]["disk_usage"],
        "hang_count": rows[0]["hang_count"],
    }


def get_recent_logs(conn, limit=10):
    """ดึงบันทึกงานล่าสุด
    
    Args:
        conn: การเชื่อมต่อฐานข้อมูล
        limit: จำนวนรายการที่ดึง
        
    Returns:
        list: รายการประวัติงานที่ใหม่สุด
    """
    cursor = conn.cursor()
    cursor.execute("""
        SELECT id, timestamp, task_id, question, answer, status, model
        FROM work_log 
        ORDER BY timestamp DESC 
        LIMIT ?
    """, (limit,))
    
    rows = cursor.fetchall()
    return [dict(row) for row in rows]


def get_statistics(conn):
    """ดึงสถิติการบันทึกงาน
    
    Args:
        conn: การเชื่อมต่อฐานข้อมูล
        
    Returns:
        dict: สถิติต่าง ๆ
    """
    cursor = conn.cursor()
    
    # จำนวนบันึกรวม
    cursor.execute("SELECT COUNT(*) FROM work_log")
    total_count = cursor.fetchone()[0]
    
    # งานล่าสุดที่ 5 รายการ
    cursor.execute("""
        SELECT id, timestamp, task_id, question, status, model
        FROM work_log 
        ORDER BY timestamp DESC 
        LIMIT 5
    """)
    recent_logs = [dict(row) for row in cursor.fetchall()]
    
    # งานล่าสุดที่เก็บไว้ (30 รายการ)
    cursor.execute("""
        SELECT id, created_at, summary, duration_seconds
        FROM task_summary
        ORDER BY created_at DESC
        LIMIT 30
    """)
    recent_summaries = [dict(row) for row in cursor.fetchall()]
    
    return {
        "total_logs": total_count,
        "recent_5_logs": recent_logs,
        "recent_summaries": recent_summaries,
    }


def close_database(conn):
    """ปิดการเชื่อมต่อฐานข้อมูล"""
    conn.close()


if __name__ == "__main__":
    import json
    
    # ทดสอบสร้างฐานข้อมูล
    print("Testing database creation...")
    
    # ทดสอบด้วยโค้ดที่ให้มา
    from codex_offline.core.history import create_database
    create_database("history.db")
    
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
         "[คำสั่ง] python -c 'print(\\\"Hello\\')'", "history.py",
         "[เทสต์] สร้างไฟล์สำเร็จ", "เสร็จ", "qwen3.5:4b", None, 1.5, 5.2, 2.1),
        ("task_002", now, "เพิ่มฟีเจอร์ติดตั้งซอฟต์แวร์อัตโนมัติ", "ใช้ pip และ venv ในการติดตั้ง",
         "[คำสั่ง] python -m pip install --upgrade pip", "setup.py", "", "เสร็จ", "qwen3.5:4b", None, 1.5, 5.2, 2.1),
        ("task_003", now, "ปรับระบบจัดการเวอร์ชัน", "คำนวณ version_number() ใหม่ด้วย tuple difference",
         "[ไฟล์] codex_offline/core/copy_version.py", "", "ผ่าน", "qwen3.5:4b", None, 1.5, 5.2, 2.1),
        ("task_004", now, "ตรวจสอบระบบจัดการการอัปเดต", "ตรวจสอบ GitHub API และการลงนาม",
         "[คำสั่ง] python -c 'import urllib.request'", "update.py", "", "เสร็จ", "qwen3.5:4b", None, 1.5, 5.2, 2.1),
        ("task_005", now, "สร้างเอกสาร README", "เขียนคำอธิบายการทำงาน",
         "[ไฟล์] codex_offline/README.md", "", "เสร็จ", "qwen3.5:4b", None, 1.5, 5.2, 2.1),
    ]
    
    for i, data in enumerate(test_data):
        insert_work_log(
            conn, data[0], data[1], data[2], data[3], data[4],
            data[5], data[6], data[7], data[8], data[9], data[10], data[11], data[12], data[13]
        )
    
    # ดึงข้อมูลกลับมาตรวจสอบ
    stats = get_statistics(conn)
    
    print(f"\nTotal logs: {stats['total_logs']}")
    print("\nRecent 5 logs:")
    for log in stats["recent_5_logs"]:
        print(f"ID: {log['id']}, Task: {log['task_id']}, Status: {log['status']}, Model: {log['model']}")
    
    # ปิดฐานข้อมูล
    close_database(conn)
    
    print("\nDatabase created successfully with 5 sample records!")
