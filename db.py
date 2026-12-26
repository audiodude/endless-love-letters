import os
import sqlite3

from letters import DATA_DIR

DB_PATH = os.path.join(DATA_DIR, 'endless_love_letters.db')


def connect():
    conn = sqlite3.connect(DB_PATH)
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('''CREATE TABLE IF NOT EXISTS favorites (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        content TEXT NOT NULL
    )''')
    return conn


def insert_favorite(conn, contents):
    cursor = conn.execute(
        'INSERT INTO favorites (content) VALUES (?)', (contents,))
    conn.commit()
    return cursor.lastrowid


def delete_favorite(conn, favorite_id):
    conn.execute('DELETE FROM favorites WHERE id = ?', (favorite_id,))
    conn.commit()


def get_favorites(conn):
    cursor = conn.execute(
        'SELECT id, content FROM favorites ORDER BY id DESC')
    return [{'id': row[0], 'content': row[1]} for row in cursor.fetchall()]
