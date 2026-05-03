import io
from datetime import datetime

import matplotlib
matplotlib.use("agg")  # GUIなしのバックエンド（スレッド安全）
import matplotlib.pyplot as plt
import matplotlib.ticker as ticker
import matplotlib.patches as mpatches
import numpy as np

# macOS内蔵ヒラギノフォントで日本語を表示
matplotlib.rcParams["font.family"] = ["Hiragino Sans", "AppleGothic", "sans-serif"]

_DARK = {
    "figure.facecolor": "#1e1e2e",
    "axes.facecolor":   "#2a2a3e",
    "axes.edgecolor":   "#444466",
    "axes.labelcolor":  "#ccccee",
    "xtick.color":      "#aaaacc",
    "ytick.color":      "#aaaacc",
    "text.color":       "#ccccee",
    "grid.color":       "#333355",
    "legend.facecolor": "#2a2a3e",
    "legend.edgecolor": "#444466",
}

ALL_HOURS = list(range(24))
ALL_LABELS = [f"{h}:00" for h in ALL_HOURS]


def _apply_style():
    plt.rcParams.update(_DARK)


def _save_buf(fig) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=110, bbox_inches="tight")
    buf.seek(0)
    plt.close(fig)
    return buf


def _speed_color(mbps: float) -> str:
    if mbps >= 100:
        return "#81c784"   # 緑
    if mbps >= 30:
        return "#4fc3f7"   # 青
    if mbps >= 10:
        return "#ffb74d"   # オレンジ
    return "#ef9a9a"       # 赤


def create_daily_graph(data: list) -> io.BytesIO | None:
    """data: [(hour, avg_dl, avg_ul, avg_ping), ...]"""
    if not data:
        return None

    _apply_style()

    # 全24時間分の配列を用意し、データのある時間だけ値を入れる
    dl_arr  = [None] * 24
    ul_arr  = [None] * 24
    png_arr = [None] * 24
    for hour, dl, ul, ping in data:
        dl_arr[hour]  = dl
        ul_arr[hour]  = ul
        png_arr[hour] = ping

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(13, 8), gridspec_kw={"hspace": 0.45})
    fig.suptitle(
        f"今日の速度レポート  {datetime.now().strftime('%Y/%m/%d')}",
        fontsize=14, fontweight="bold", y=0.98,
    )

    ax1.plot(ALL_HOURS, dl_arr,  "o-", color="#4fc3f7", linewidth=2, markersize=5, label="ダウンロード")
    ax1.plot(ALL_HOURS, ul_arr,  "o-", color="#81c784", linewidth=2, markersize=5, label="アップロード")
    ax1.set_title("ダウンロード / アップロード速度")
    ax1.set_ylabel("速度 (Mbps)")
    ax1.set_xlabel("時刻")
    ax1.set_xticks(ALL_HOURS)
    ax1.set_xticklabels(ALL_LABELS, rotation=45, fontsize=7)
    ax1.set_xlim(-0.5, 23.5)
    ax1.legend()
    ax1.grid(True, alpha=0.4)
    ax1.yaxis.set_minor_locator(ticker.AutoMinorLocator())

    ax2.plot(ALL_HOURS, png_arr, "o-", color="#ef9a9a", linewidth=2, markersize=5, label="レイテンシ")
    ax2.set_title("レイテンシ")
    ax2.set_ylabel("レイテンシ (ms)")
    ax2.set_xlabel("時刻")
    ax2.set_xticks(ALL_HOURS)
    ax2.set_xticklabels(ALL_LABELS, rotation=45, fontsize=7)
    ax2.set_xlim(-0.5, 23.5)
    ax2.legend()
    ax2.grid(True, alpha=0.4)

    return _save_buf(fig)


def create_weekly_graph(data: list) -> io.BytesIO | None:
    """
    data: [(hour, avg_dl, avg_ul, avg_ping, sample_count), ...]
    過去7日間を時間帯ごとに集計し「どの時間が速いか」を表示する。
    """
    if not data:
        return None

    _apply_style()

    # 全24時間分の配列を用意
    dl_arr    = np.full(24, np.nan)
    ul_arr    = np.full(24, np.nan)
    ping_arr  = np.full(24, np.nan)
    count_arr = np.zeros(24, dtype=int)

    for hour, dl, ul, ping, count in data:
        dl_arr[hour]    = dl
        ul_arr[hour]    = ul
        ping_arr[hour]  = ping
        count_arr[hour] = count

    # 棒グラフの色をダウンロード速度で決定
    bar_colors = [_speed_color(v) if not np.isnan(v) else "#444466" for v in dl_arr]

    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(14, 10), gridspec_kw={"hspace": 0.55})
    fig.suptitle(
        f"週間速度レポート（過去7日間）  〜{datetime.now().strftime('%Y/%m/%d')}",
        fontsize=14, fontweight="bold", y=0.98,
    )

    # ── 上段：ダウンロード棒グラフ ──────────────────────────
    bars = ax1.bar(ALL_HOURS, np.where(np.isnan(dl_arr), 0, dl_arr),
                   color=bar_colors, edgecolor="#333355", linewidth=0.5, zorder=3)

    # 計測回数をバーの上に表示（データのある時間のみ）
    for h, bar, count in zip(ALL_HOURS, bars, count_arr):
        if count > 0:
            ax1.text(bar.get_x() + bar.get_width() / 2,
                     bar.get_height() + 0.5,
                     f"{count}回", ha="center", va="bottom", fontsize=6, color="#aaaacc")

    # 凡例パッチ
    legend_patches = [
        mpatches.Patch(color="#81c784", label="100Mbps以上"),
        mpatches.Patch(color="#4fc3f7", label="30〜99Mbps"),
        mpatches.Patch(color="#ffb74d", label="10〜29Mbps"),
        mpatches.Patch(color="#ef9a9a", label="10Mbps未満"),
    ]
    ax1.legend(handles=legend_patches, loc="upper left", fontsize=8, ncol=2)
    ax1.set_title("時間帯別 平均ダウンロード速度")
    ax1.set_ylabel("平均速度 (Mbps)")
    ax1.set_xlabel("時刻")
    ax1.set_xticks(ALL_HOURS)
    ax1.set_xticklabels(ALL_LABELS, rotation=45, fontsize=7)
    ax1.set_xlim(-0.5, 23.5)
    ax1.grid(True, alpha=0.3, axis="y", zorder=0)

    # ── 下段：アップロード + レイテンシ折れ線 ───────────────
    ax2_r = ax2.twinx()

    ax2.plot(ALL_HOURS, np.where(np.isnan(ul_arr), None, ul_arr),
             "o-", color="#81c784", linewidth=2, markersize=5, label="アップロード (Mbps)")
    ax2_r.plot(ALL_HOURS, np.where(np.isnan(ping_arr), None, ping_arr),
               "s--", color="#ef9a9a", linewidth=1.5, markersize=4, label="レイテンシ (ms)")

    ax2.set_title("時間帯別 平均アップロード速度 / レイテンシ")
    ax2.set_ylabel("アップロード速度 (Mbps)", color="#81c784")
    ax2_r.set_ylabel("レイテンシ (ms)",        color="#ef9a9a")
    ax2.set_xlabel("時刻")
    ax2.set_xticks(ALL_HOURS)
    ax2.set_xticklabels(ALL_LABELS, rotation=45, fontsize=7)
    ax2.set_xlim(-0.5, 23.5)
    ax2.grid(True, alpha=0.3, zorder=0)

    # 凡例をまとめる
    lines1, labels1 = ax2.get_legend_handles_labels()
    lines2, labels2 = ax2_r.get_legend_handles_labels()
    ax2.legend(lines1 + lines2, labels1 + labels2, loc="upper left", fontsize=8)

    return _save_buf(fig)
