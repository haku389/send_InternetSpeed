// ── SpeedBot Cloudflare Worker ──────────────────────────────────
// 役割:
//   GET  /test?t=TOKEN  → 速度計測ページを返す
//   GET  /ping          → レイテンシ計測用エンドポイント
//   POST /result        → 計測結果を受け取りDiscordに投稿する

const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
};

// ── トークン検証 ─────────────────────────────────────────────────
async function verifyToken(tokenStr, secret) {
  const parts = tokenStr.split(".");
  if (parts.length !== 2) return null;
  const [payloadB64, sigHex] = parts;

  const key = await crypto.subtle.importKey(
    "raw", new TextEncoder().encode(secret),
    { name: "HMAC", hash: "SHA-256" }, false, ["verify"]
  );
  const sigBytes = new Uint8Array(sigHex.match(/../g).map(h => parseInt(h, 16)));
  const valid = await crypto.subtle.verify(
    "HMAC", key, sigBytes, new TextEncoder().encode(payloadB64)
  );
  if (!valid) return null;

  const payload = JSON.parse(atob(payloadB64));
  if (Math.floor(Date.now() / 1000) > payload.exp) return null;
  return payload;
}

function speedColor(mbps) {
  if (mbps >= 100) return 0x4caf50;
  if (mbps >= 30)  return 0x2196f3;
  if (mbps >= 10)  return 0xff9800;
  return 0xf44336;
}

// ── 速度計測HTML ─────────────────────────────────────────────────
const HTML = `<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Speed Test</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: #1e1e2e;
    color: #cdd6f4;
    font-family: 'Segoe UI', sans-serif;
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 100vh;
  }
  .card {
    background: #2a2a3e;
    border-radius: 16px;
    padding: 40px;
    width: 380px;
    text-align: center;
    box-shadow: 0 8px 32px rgba(0,0,0,0.4);
  }
  h1 { font-size: 1.4rem; margin-bottom: 28px; color: #89b4fa; }
  .metric {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 14px 0;
    border-bottom: 1px solid #444466;
    font-size: 1.05rem;
  }
  .metric:last-of-type { border-bottom: none; }
  .value { font-weight: bold; color: #cba6f7; font-size: 1.1rem; }
  .status {
    margin-top: 24px;
    padding: 12px 16px;
    background: #313244;
    border-radius: 8px;
    font-size: 0.9rem;
    color: #a6adc8;
    min-height: 44px;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
  }
  .done  { color: #a6e3a1; }
  .error { color: #f38ba8; }
  .spinner {
    flex-shrink: 0;
    width: 16px; height: 16px;
    border: 2px solid #444466;
    border-top-color: #89b4fa;
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin { to { transform: rotate(360deg); } }
</style>
</head>
<body>
<div class="card">
  <h1>🌐 Speed Test</h1>
  <div class="metric"><span>⬇️ ダウンロード</span><span class="value" id="dl">--</span></div>
  <div class="metric"><span>⬆️ アップロード</span><span class="value" id="ul">--</span></div>
  <div class="metric"><span>📡 レイテンシ</span><span class="value" id="ping">--</span></div>
  <div class="status" id="status"><div class="spinner"></div><span>計測準備中...</span></div>
</div>
<script>
const token = new URLSearchParams(location.search).get('t');
const workerOrigin = location.origin;

function setStatus(msg, cls) {
  const el = document.getElementById('status');
  el.className = 'status ' + (cls || '');
  el.innerHTML = cls ? msg : '<div class="spinner"></div><span>' + msg + '</span>';
}

async function measurePing() {
  const times = [];
  for (let i = 0; i < 5; i++) {
    const s = performance.now();
    await fetch(workerOrigin + '/ping?r=' + Math.random(), { cache: 'no-store' });
    times.push(performance.now() - s);
  }
  return Math.round(Math.min(...times));
}

async function measureDownload() {
  const BYTES = 25_000_000;
  const s = performance.now();
  const r = await fetch(
    'https://speed.cloudflare.com/__down?bytes=' + BYTES + '&r=' + Math.random(),
    { cache: 'no-store' }
  );
  await r.arrayBuffer();
  const secs = (performance.now() - s) / 1000;
  return (BYTES * 8 / secs / 1_000_000).toFixed(2);
}

async function measureUpload() {
  const BYTES = 10_000_000;
  const data = new Uint8Array(BYTES);
  const s = performance.now();
  await fetch('https://speed.cloudflare.com/__up?r=' + Math.random(), {
    method: 'POST', body: data, cache: 'no-store'
  });
  const secs = (performance.now() - s) / 1000;
  return (BYTES * 8 / secs / 1_000_000).toFixed(2);
}

async function run() {
  if (!token) { setStatus('❌ 無効なURLです。Discordで /speedtest を実行してください。', 'error'); return; }
  try {
    setStatus('レイテンシを計測中...');
    const ping = await measurePing();
    document.getElementById('ping').textContent = ping + ' ms';

    setStatus('ダウンロードを計測中...');
    const dl = await measureDownload();
    document.getElementById('dl').textContent = dl + ' Mbps';

    setStatus('アップロードを計測中...');
    const ul = await measureUpload();
    document.getElementById('ul').textContent = ul + ' Mbps';

    setStatus('Discordに送信中...');
    const res = await fetch(workerOrigin + '/result', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token, download: dl, upload: ul, ping })
    });
    if (!res.ok) throw new Error(await res.text());
    setStatus('✅ Discordに投稿しました！このタブは閉じて構いません。', 'done');
  } catch(e) {
    setStatus('❌ ' + e.message, 'error');
  }
}
run();
</script>
</body>
</html>`;

// ── メインハンドラ ───────────────────────────────────────────────
export default {
  async fetch(request, env) {
    const url = new URL(request.url);

    if (request.method === "OPTIONS") {
      return new Response(null, { headers: CORS });
    }

    // レイテンシ計測用エンドポイント
    if (url.pathname === "/ping") {
      return new Response("pong", { headers: CORS });
    }

    // 速度計測ページ
    if (request.method === "GET" && url.pathname === "/test") {
      return new Response(HTML, {
        headers: { "Content-Type": "text/html; charset=utf-8" },
      });
    }

    // 計測結果の受け取り → Discordに投稿
    if (request.method === "POST" && url.pathname === "/result") {
      let body;
      try { body = await request.json(); }
      catch { return new Response("Invalid JSON", { status: 400, headers: CORS }); }

      const payload = await verifyToken(body.token, env.SECRET_KEY);
      if (!payload) {
        return new Response("Invalid or expired token", { status: 401, headers: CORS });
      }

      const dl = parseFloat(body.download);
      const icon = dl >= 100 ? "🚀" : dl >= 30 ? "✅" : "⚠️";

      await fetch(`https://discord.com/api/v10/channels/${payload.channel_id}/messages`, {
        method: "POST",
        headers: {
          Authorization: `Bot ${env.DISCORD_TOKEN}`,
          "Content-Type": "application/json",
        },
        body: JSON.stringify({
          embeds: [{
            title: `${icon} ネットワーク速度レポート`,
            description: `<@${payload.user_id}> の回線速度`,
            color: speedColor(dl),
            fields: [
              { name: "⬇️ ダウンロード", value: `**${body.download} Mbps**`, inline: true },
              { name: "⬆️ アップロード", value: `**${body.upload} Mbps**`,  inline: true },
              { name: "📡 レイテンシ",   value: `**${body.ping} ms**`,      inline: true },
            ],
            footer: { text: "手動計測" },
            timestamp: new Date().toISOString(),
          }],
        }),
      });

      return new Response("OK", { headers: CORS });
    }

    return new Response("Not found", { status: 404 });
  },
};
