import json
import re
import subprocess
import time
from pathlib import Path

_SPEEDTEST_BIN = Path(__file__).parent / ".venv" / "bin" / "speedtest-cli"
_MAX_RETRIES = 3
_RETRY_DELAY = 10  # 秒

# 起動時に1回だけ解決してキャッシュする
_preferred_server_id: str | None = None


def _resolve_preferred_server() -> str | None:
    """東京→大阪の順で最初に見つかったサーバーIDを返す"""
    try:
        result = subprocess.run(
            [str(_SPEEDTEST_BIN), "--list"],
            capture_output=True, text=True, timeout=30,
        )
        for line in result.stdout.splitlines():
            if "Tokyo" in line or "Osaka" in line:
                m = re.match(r"^\s*(\d+)\)", line)
                if m:
                    return m.group(1)
    except Exception:
        pass
    return None


def init_server():
    """Bot起動時に呼び出してサーバーIDをキャッシュする（最大3回リトライ）"""
    global _preferred_server_id
    for attempt in range(1, 4):
        _preferred_server_id = _resolve_preferred_server()
        if _preferred_server_id:
            print(f"速度計測サーバー: ID={_preferred_server_id} (東京/大阪)")
            return
        if attempt < 3:
            time.sleep(5)
    print("速度計測サーバー: 自動選択（東京/大阪が見つかりませんでした）")


def run_speedtest() -> dict:
    cmd = [str(_SPEEDTEST_BIN), "--json", "--secure"]
    if _preferred_server_id:
        cmd += ["--server", _preferred_server_id]

    last_error = None
    for attempt in range(1, _MAX_RETRIES + 1):
        try:
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if result.returncode != 0:
                raise RuntimeError(result.stderr.strip() or "speedtest-cli がエラーを返しました")
            data = json.loads(result.stdout)
            return {
                "download": round(data["download"] / 1_000_000, 2),
                "upload":   round(data["upload"]   / 1_000_000, 2),
                "ping":     round(data["ping"],                  2),
                "server":   data.get("server", {}).get("name", ""),
            }
        except Exception as e:
            last_error = e
            if attempt < _MAX_RETRIES:
                time.sleep(_RETRY_DELAY)

    raise RuntimeError(f"計測失敗（{_MAX_RETRIES}回試行）: {last_error}")
