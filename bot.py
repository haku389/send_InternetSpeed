import asyncio
import base64
import hashlib
import hmac
import json
import subprocess
from urllib.parse import quote
import os
import sys
import time
from datetime import datetime

# launchd経由起動時もログがファイルに即時書き込まれるようにする
sys.stdout.reconfigure(line_buffering=True)
sys.stderr.reconfigure(line_buffering=True)

import discord
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from discord import app_commands
from dotenv import load_dotenv

import database as db
import graphs
import speedtest_runner

load_dotenv()
TOKEN = os.getenv("DISCORD_TOKEN")
CHANNEL_IDS = [
    int(cid.strip())
    for cid in os.getenv("DISCORD_CHANNEL_ID", "0").split(",")
    if cid.strip().isdigit()
]
SECRET_KEY = os.getenv("SECRET_KEY", "")
WORKER_URL = os.getenv("WORKER_URL", "").rstrip("/")
HOME_SSID = os.getenv("HOME_SSID", "").strip()


def _get_current_ssid() -> str:
    """現在接続中のWi-Fi SSIDを返す。未接続またはEthernetの場合は空文字。"""
    try:
        result = subprocess.run(
            ["networksetup", "-getairportnetwork", "en0"],
            capture_output=True, text=True, timeout=5,
        )
        # 出力例: "Current Wi-Fi Network: MyNetwork"
        line = result.stdout.strip()
        if "Current Wi-Fi Network: " in line:
            return line.split("Current Wi-Fi Network: ", 1)[1].strip()
    except Exception:
        pass
    return ""


def _is_home_network() -> bool:
    """HOME_SSIDが未設定なら常にTrue。設定済みなら自宅Wi-Fiと一致するか確認。"""
    if not HOME_SSID:
        return True
    return _get_current_ssid() == HOME_SSID


def _generate_speedtest_token(user_id: int, channel_id: int, username: str) -> str:
    payload = {
        "user_id": str(user_id),
        "channel_id": str(channel_id),
        "username": username,
        "exp": int(time.time()) + 900,  # 15分有効
    }
    payload_b64 = base64.b64encode(json.dumps(payload).encode()).decode()
    sig = hmac.new(SECRET_KEY.encode(), payload_b64.encode(), hashlib.sha256).hexdigest()
    return f"{payload_b64}.{sig}"


class SpeedBot(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        super().__init__(intents=intents)
        self.tree = app_commands.CommandTree(self)
        self.scheduler = AsyncIOScheduler()

    async def setup_hook(self):
        self.scheduler.add_job(
            self._auto_measure,
            CronTrigger(minute=0),       # 毎時0分に実行
            id="auto_measure",
            coalesce=True,               # スリープ後の再起動時に重複実行しない
            misfire_grace_time=1800,     # 30分以内に復帰した場合は実行する
        )
        self.scheduler.start()
        await self.tree.sync()

    async def on_ready(self):
        print(f"Bot起動: {self.user} ({datetime.now().strftime('%Y-%m-%d %H:%M:%S')})")
        auto_channels = db.get_auto_channels()
        print(f"自動計測ON チャンネル数: {len(auto_channels)}")

    async def _auto_measure(self):
        if not _is_home_network():
            current = _get_current_ssid() or "未接続"
            print(f"自宅Wi-Fi以外のため計測スキップ（現在: {current}）")
            return
        channel_ids = db.get_auto_channels()
        if not channel_ids:
            return
        for cid in channel_ids:
            channel = self.get_channel(cid)
            if channel is None:
                try:
                    channel = await self.fetch_channel(cid)
                except Exception as e:
                    print(f"チャンネル取得失敗 ({cid}): {e}")
                    continue
            await _run_and_post(channel)


client = SpeedBot()


def _build_result_embed(result: dict, *, is_manual: bool) -> discord.Embed:
    dl, ul, ping = result["download"], result["upload"], result["ping"]
    if dl >= 100:
        color, icon = discord.Color.green(), "🚀"
    elif dl >= 30:
        color, icon = discord.Color.blue(), "✅"
    else:
        color, icon = discord.Color.orange(), "⚠️"

    label = "手動計測" if is_manual else "自動計測"
    embed = discord.Embed(
        title=f"{icon} ネットワーク速度レポート",
        description=f"**{datetime.now().strftime('%Y/%m/%d %H:%M')}** | {label}",
        color=color,
    )
    embed.add_field(name="⬇️ ダウンロード", value=f"**{dl} Mbps**", inline=True)
    embed.add_field(name="⬆️ アップロード", value=f"**{ul} Mbps**", inline=True)
    embed.add_field(name="📡 レイテンシ",   value=f"**{ping} ms**", inline=True)
    if result["server"]:
        embed.set_footer(text=f"サーバー: {result['server']}")
    return embed


async def _run_and_post(channel: discord.TextChannel):
    """自動計測用：チャンネルに計測中→結果を投稿する"""
    msg = await channel.send(embed=discord.Embed(title="⏳ 速度計測中...", color=discord.Color.yellow()))
    try:
        result = await asyncio.get_event_loop().run_in_executor(None, speedtest_runner.run_speedtest)
    except Exception as e:
        await msg.edit(embed=discord.Embed(title="❌ 計測エラー", description=str(e), color=discord.Color.red()))
        return
    db.insert_measurement(result["download"], result["upload"], result["ping"], result["server"])
    await msg.edit(embed=_build_result_embed(result, is_manual=False))


# ── スラッシュコマンド ─────────────────────────────────────────

@client.tree.command(name="speedtest", description="回線速度を計測します。@ユーザーを指定すると相手にリクエストを送れます")
@app_commands.describe(user="計測をリクエストしたいユーザー（省略すると自分を計測）")
async def cmd_speedtest(interaction: discord.Interaction, user: discord.Member = None):
    if not WORKER_URL or not SECRET_KEY:
        await interaction.response.send_message(
            embed=discord.Embed(title="❌ 設定エラー", description="`WORKER_URL` と `SECRET_KEY` が .env に設定されていません。", color=discord.Color.red())
        )
        return

    target = user or interaction.user
    is_self = target.id == interaction.user.id

    token = _generate_speedtest_token(target.id, interaction.channel_id, target.display_name)
    url = f"{WORKER_URL}/test?t={quote(token, safe='')}"

    if is_self:
        embed = discord.Embed(
            title="🌐 速度計測",
            description=f"以下のリンクをブラウザで開くと計測が始まります（**15分以内**）\n\n[**📊 計測を開始する**]({url})",
            color=discord.Color.blue(),
        )
        embed.set_footer(text=f"実行者: {target.display_name}")
        await interaction.response.send_message(embed=embed)
    else:
        embed = discord.Embed(
            title="📨 速度計測リクエスト",
            description=(
                f"{interaction.user.mention} から速度計測のリクエストが届いています！\n\n"
                f"以下のリンクをブラウザで開くと計測が始まります（**15分以内**）\n\n"
                f"[**📊 計測を開始する**]({url})"
            ),
            color=discord.Color.green(),
        )
        embed.set_footer(text=f"リクエスト送信者: {interaction.user.display_name}")
        await interaction.response.send_message(content=target.mention, embed=embed)


@client.tree.command(name="auto", description="このチャンネルの自動計測をON/OFFします")
@app_commands.describe(state="on または off")
@app_commands.choices(state=[
    app_commands.Choice(name="ON  — 毎時0分にこのチャンネルへ自動計測", value="on"),
    app_commands.Choice(name="OFF — このチャンネルの自動計測を停止",    value="off"),
])
async def cmd_auto(interaction: discord.Interaction, state: str):
    enabled = state == "on"
    db.set_auto_enabled(interaction.channel_id, enabled)
    icon = "✅" if enabled else "⏸️"
    label = "有効" if enabled else "無効"
    embed = discord.Embed(
        title=f"{icon} このチャンネルの自動計測を{label}にしました",
        description=(
            "毎時0分にこのチャンネルへ自動で速度を計測・投稿します。"
            if enabled else
            "このチャンネルへの自動計測を停止しました。他のチャンネルの設定は変わりません。"
        ),
        color=discord.Color.green() if enabled else discord.Color.greyple(),
    )
    await interaction.response.send_message(embed=embed)


@client.tree.command(name="stats", description="これまでの速度統計を表示します")
async def cmd_stats(interaction: discord.Interaction):
    row = db.get_stats_all()
    if not row or row[0] == 0:
        await interaction.response.send_message("まだ計測データがありません。")
        return

    count, avg_dl, max_dl, min_dl, avg_ul, max_ul, min_ul, avg_ping, max_ping, min_ping = row
    embed = discord.Embed(
        title="📊 速度統計（全期間）",
        color=discord.Color.blurple(),
    )
    embed.add_field(
        name="⬇️ ダウンロード (Mbps)",
        value=f"平均: **{avg_dl:.1f}**\n最大: {max_dl:.1f} / 最小: {min_dl:.1f}",
        inline=True,
    )
    embed.add_field(
        name="⬆️ アップロード (Mbps)",
        value=f"平均: **{avg_ul:.1f}**\n最大: {max_ul:.1f} / 最小: {min_ul:.1f}",
        inline=True,
    )
    embed.add_field(
        name="📡 レイテンシ (ms)",
        value=f"平均: **{avg_ping:.1f}**\n最大: {max_ping:.1f} / 最小: {min_ping:.1f}",
        inline=True,
    )
    embed.set_footer(text=f"総計測回数: {count}回")
    await interaction.response.send_message(embed=embed)


@client.tree.command(name="graph", description="速度グラフを表示します")
@app_commands.describe(period="daily=今日 / weekly=過去7日間")
@app_commands.choices(period=[
    app_commands.Choice(name="daily  — 今日の時間帯別グラフ", value="daily"),
    app_commands.Choice(name="weekly — 過去7日間の比較グラフ", value="weekly"),
])
async def cmd_graph(interaction: discord.Interaction, period: str):
    await interaction.response.defer()

    if period == "daily":
        data = db.get_daily_data()
        buf = await asyncio.get_event_loop().run_in_executor(None, graphs.create_daily_graph, data)
        title = "今日の速度グラフ"
    else:
        data = db.get_weekly_data()
        buf = await asyncio.get_event_loop().run_in_executor(None, graphs.create_weekly_graph, data)
        title = "週間速度グラフ"

    if buf is None:
        await interaction.followup.send("グラフを作成するデータがまだありません。")
        return

    file = discord.File(buf, filename="speedgraph.png")
    embed = discord.Embed(title=f"📈 {title}", color=discord.Color.blurple())
    embed.set_image(url="attachment://speedgraph.png")
    await interaction.followup.send(embed=embed, file=file)


# ── エントリーポイント ────────────────────────────────────────

def main():
    db.init_db()
    speedtest_runner.init_server()
    client.run(TOKEN)


if __name__ == "__main__":
    main()
