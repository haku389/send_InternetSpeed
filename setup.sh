#!/bin/bash
set -e

# ── カラー出力 ──────────────────────────────────────────────
RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
info()  { echo -e "${GREEN}[INFO]${NC} $1"; }
warn()  { echo -e "${YELLOW}[WARN]${NC} $1"; }
error() { echo -e "${RED}[ERROR]${NC} $1"; exit 1; }

BOT_DIR="$(cd "$(dirname "$0")" && pwd)"
PLIST_NAME="com.speedbot"
PLIST_DEST="$HOME/Library/LaunchAgents/$PLIST_NAME.plist"

info "SpeedBot セットアップを開始します"
echo "  場所: $BOT_DIR"
echo ""

# ── Python確認 ──────────────────────────────────────────────
PYTHON=$(command -v python3 || true)
if [ -z "$PYTHON" ]; then
    error "python3 が見つかりません。https://www.python.org からインストールしてください。"
fi
info "Python: $($PYTHON --version)"

# ── 仮想環境 ────────────────────────────────────────────────
VENV_DIR="$BOT_DIR/.venv"
if [ ! -d "$VENV_DIR" ]; then
    info "仮想環境を作成しています..."
    $PYTHON -m venv "$VENV_DIR"
fi

VENV_PYTHON="$VENV_DIR/bin/python"
info "依存ライブラリをインストールしています..."
"$VENV_PYTHON" -m pip install --quiet --upgrade pip
"$VENV_PYTHON" -m pip install --quiet -r "$BOT_DIR/requirements.txt"
info "インストール完了"

# ── .env ────────────────────────────────────────────────────
if [ ! -f "$BOT_DIR/.env" ]; then
    cp "$BOT_DIR/.env.example" "$BOT_DIR/.env"
    warn ".env ファイルを作成しました。DISCORD_TOKEN と DISCORD_CHANNEL_ID を設定してください。"
    warn "  ファイル: $BOT_DIR/.env"
    echo ""
fi

# ── launchd plist 生成 ──────────────────────────────────────
info "launchd 設定ファイルを生成しています..."

mkdir -p "$HOME/Library/LaunchAgents"

sed \
    -e "s|PYTHON_PATH_PLACEHOLDER|$VENV_PYTHON|g" \
    -e "s|BOT_PATH_PLACEHOLDER|$BOT_DIR/bot.py|g" \
    -e "s|BOT_DIR_PLACEHOLDER|$BOT_DIR|g" \
    "$BOT_DIR/com.speedbot.plist" > "$PLIST_DEST"

info "plist を配置しました: $PLIST_DEST"

# 既存のサービスをアンロード（エラーは無視）
launchctl unload "$PLIST_DEST" 2>/dev/null || true

# ── .env が設定済みか確認 ───────────────────────────────────
if grep -q "your_discord_bot_token_here" "$BOT_DIR/.env" 2>/dev/null; then
    echo ""
    warn "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    warn "  .env ファイルの設定がまだ完了していません。"
    warn "  以下を設定してから再度このスクリプトを実行してください:"
    warn "    1. $BOT_DIR/.env を開く"
    warn "    2. DISCORD_TOKEN を設定"
    warn "    3. DISCORD_CHANNEL_ID を設定"
    warn "  完了後: bash $BOT_DIR/setup.sh"
    warn "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
    exit 0
fi

# ── launchd に登録・起動 ────────────────────────────────────
launchctl load "$PLIST_DEST"
info "SpeedBot を起動しました（ログイン時に自動起動されます）"
echo ""
echo "  ログ確認:  tail -f $BOT_DIR/speedbot.log"
echo "  停止:      launchctl unload $PLIST_DEST"
echo "  再起動:    launchctl unload $PLIST_DEST && launchctl load $PLIST_DEST"
echo ""
info "セットアップ完了！"
