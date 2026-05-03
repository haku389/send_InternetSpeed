import sqlite3
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "speedtest.db"


def init_db():
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS measurements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                download_mbps REAL NOT NULL,
                upload_mbps REAL NOT NULL,
                ping_ms REAL NOT NULL,
                server_name TEXT DEFAULT ''
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS channel_settings (
                channel_id INTEGER PRIMARY KEY,
                auto_enabled INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.commit()


def insert_measurement(download_mbps: float, upload_mbps: float, ping_ms: float, server_name: str = ""):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT INTO measurements (timestamp, download_mbps, upload_mbps, ping_ms, server_name) VALUES (?, ?, ?, ?, ?)",
            (datetime.now().isoformat(), download_mbps, upload_mbps, ping_ms, server_name),
        )
        conn.commit()


def get_stats_all():
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("""
            SELECT
                COUNT(*),
                AVG(download_mbps), MAX(download_mbps), MIN(download_mbps),
                AVG(upload_mbps),   MAX(upload_mbps),   MIN(upload_mbps),
                AVG(ping_ms),       MAX(ping_ms),       MIN(ping_ms)
            FROM measurements
        """).fetchone()
    return row


def get_daily_data():
    """今日の計測データを時間ごとに平均して返す"""
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("""
            SELECT
                CAST(strftime('%H', timestamp) AS INTEGER) AS hour,
                AVG(download_mbps), AVG(upload_mbps), AVG(ping_ms)
            FROM measurements
            WHERE date(timestamp) = date('now', 'localtime')
            GROUP BY hour
            ORDER BY hour
        """).fetchall()
    return rows


def get_weekly_data():
    """過去7日間のデータを時間帯ごとに集計（どの時間が速いか統計用）"""
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute("""
            SELECT
                CAST(strftime('%H', timestamp) AS INTEGER) AS hour,
                AVG(download_mbps), AVG(upload_mbps), AVG(ping_ms),
                COUNT(*) AS sample_count
            FROM measurements
            WHERE date(timestamp) >= date('now', 'localtime', '-6 days')
            GROUP BY hour
            ORDER BY hour
        """).fetchall()
    return rows


def get_latest():
    with sqlite3.connect(DB_PATH) as conn:
        return conn.execute(
            "SELECT timestamp, download_mbps, upload_mbps, ping_ms, server_name FROM measurements ORDER BY timestamp DESC LIMIT 1"
        ).fetchone()


def get_auto_enabled(channel_id: int) -> bool:
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute(
            "SELECT auto_enabled FROM channel_settings WHERE channel_id = ?", (channel_id,)
        ).fetchone()
    return bool(row[0]) if row else False


def set_auto_enabled(channel_id: int, enabled: bool):
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO channel_settings (channel_id, auto_enabled) VALUES (?, ?)",
            (channel_id, 1 if enabled else 0),
        )
        conn.commit()


def get_auto_channels() -> list[int]:
    """自動計測がONになっているチャンネルIDの一覧を返す"""
    with sqlite3.connect(DB_PATH) as conn:
        rows = conn.execute(
            "SELECT channel_id FROM channel_settings WHERE auto_enabled = 1"
        ).fetchall()
    return [row[0] for row in rows]
