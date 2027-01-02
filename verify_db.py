#!/usr/bin/env python
"""Verify the history database exists and show its contents"""

import sqlite3

# Connect to database in project root folder
conn = sqlite3.connect('history.db')
cursor = conn.cursor()

# Show tables
cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
tables = cursor.fetchall()
print(f"Tables in the database:")
for row in tables:
    print(f"  - {row[0]}")

# Count total logs
cursor.execute("SELECT COUNT(*) FROM work_log")
count = cursor.fetchone()[0]
print(f"\nTotal records in work_log: {count}")

# Show recent work_log records
cursor.execute("SELECT id, task_id, status, model FROM work_log ORDER BY id DESC LIMIT 5")
print(f"\nRecent 5 work_log records:")
for row in cursor.fetchall():
    print(f"ID:{row[0]}, Task:{row[1]}, Status:{row[2]}, Model:{row[3]}")

conn.close()
print("\nDatabase verification complete!")
