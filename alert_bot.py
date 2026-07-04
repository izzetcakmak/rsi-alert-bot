"""
RSI uyari botu - SADECE UYARI (emir acmaz).

15 dakikalik mumlarda RSI(14) izler:
  - RSI >= SHORT_RSI (varsayilan 86) ve hacim onayli  -> "SHORT ac" uyarisi
  - RSI <= LONG_RSI  (varsayilan 20) ve hacim onayli  -> "LONG ac"  uyarisi

Veri kaynagi: Bybit linear perp (geo-engel yok, 13 token de mevcut).
Telegram'a SADECE mesaj gonderir (polling yok) -> ayni token'i kullanan
trade-bot ile CAKISMAZ.

Calistirma:
  python alert_bot.py             # surekli izleme dongusu
  python alert_bot.py --once      # tek seferlik RSI tablosu (konsola, mesaj yok)
  python alert_bot.py --snapshot  # guncel RSI tablosunu Telegram'a gonder
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import ccxt
import pandas as pd
from dotenv import load_dotenv

from indicators import ema, rsi

# Konsola emoji yazarken Windows cp1252 patlamasin diye:
try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass

load_dotenv()

# ---------------- ayarlar ----------------
TOKENS = [t.strip().upper() for t in os.getenv(
    "TOKENS",
    "ETH,SOL,SUI,HYPE,IO,XRP,TAO,ONDO,ENA,LINK,LTC,AVAX,ASTER",
).split(",") if t.strip()]

TIMEFRAME = os.getenv("TIMEFRAME", "15m").strip()
RSI_PERIOD = int(os.getenv("RSI_PERIOD", "14"))
SHORT_RSI = float(os.getenv("SHORT_RSI", "86"))
LONG_RSI = float(os.getenv("LONG_RSI", "20"))

REQUIRE_VOLUME = os.getenv("REQUIRE_VOLUME", "true").strip().lower() in (
    "1", "true", "yes", "evet", "on")
VOL_MA_LEN = int(os.getenv("VOL_MA_LEN", "20"))
VOL_FACTOR = float(os.getenv("VOL_FACTOR", "1.2"))

# "live"  = olusmakta olan mumu da hesaba kat -> RSI anlik guncellenir (repaint riski)
# "closed"= sadece kapanan mum -> 15dk'da bir guncellenir, repaint yok
CANDLE_MODE = os.getenv("CANDLE_MODE", "live").strip().lower()

LOOP_INTERVAL_SEC = int(os.getenv("LOOP_INTERVAL_SEC", "20"))

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()

STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")

# ccxt sembol formati (Bybit linear): "ETH/USDT:USDT"
SYMBOLS = [f"{t}/USDT:USDT" for t in TOKENS]


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def log(msg: str) -> None:
    print(f"{datetime.now(timezone.utc).strftime('%H:%M:%S')} {msg}", flush=True)


def fmt_price(p: float) -> str:
    if p >= 100:
        return f"{p:,.2f}"
    if p >= 1:
        return f"{p:.4f}"
    return f"{p:.6f}"


# ---------------- Telegram (sadece gonderme) ----------------
def tg_send(text: str) -> None:
    if not TELEGRAM_TOKEN or not TELEGRAM_CHAT_ID:
        log("UYARI: TELEGRAM_TOKEN/CHAT_ID bos, mesaj gonderilemedi.")
        return
    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    data = urllib.parse.urlencode({
        "chat_id": TELEGRAM_CHAT_ID,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=15) as r:
            r.read()
    except Exception as e:
        log(f"Telegram gonderme hatasi: {e}")


# ---------------- durum (debounce) ----------------
def load_state() -> dict:
    try:
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(state: dict) -> None:
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f)
    except Exception as e:
        log(f"state kaydedilemedi: {e}")


# ---------------- borsa ----------------
def make_exchange() -> ccxt.Exchange:
    ex = ccxt.bybit({"options": {"defaultType": "linear"}, "timeout": 20000,
                     "enableRateLimit": True})
    ex.load_markets()
    return ex


def evaluate(ex: ccxt.Exchange, symbol: str) -> dict:
    """Bir sembolu degerlendir; metrikleri ve sinyali dondur."""
    raw = ex.fetch_ohlcv(symbol, timeframe=TIMEFRAME, limit=200)
    df = pd.DataFrame(raw, columns=["ts", "open", "high", "low", "close", "volume"])
    if len(df) < max(RSI_PERIOD + 3, VOL_MA_LEN + 3):
        raise ValueError("yetersiz mum")

    closed_only = df.iloc[:-1].reset_index(drop=True)   # tam kapanmis mumlar

    if CANDLE_MODE == "closed":
        # Sadece kapanan mumlar: RSI 15dk'da bir guncellenir, repaint yok.
        data = closed_only
        last = data.iloc[-1]
        vol_now = float(last["volume"])                 # tam mum hacmi
        base = closed_only["volume"].iloc[-1 - VOL_MA_LEN:-1].mean()
    else:
        # Canli: olusmakta olan mumu da kat -> RSI anlik. Hacmi gecen sureye
        # gore tam-mum hacmine olcekle (yoksa mum basinda hep dusuk gorunur).
        data = df.reset_index(drop=True)
        last = data.iloc[-1]                            # olusan mum
        period_ms = float(df["ts"].iloc[-1] - df["ts"].iloc[-2]) or 1.0
        elapsed = float(ex.milliseconds() - df["ts"].iloc[-1])
        frac = min(max(elapsed / period_ms, 0.05), 1.0)
        vol_now = float(last["volume"]) / frac          # tahmini tam-mum hacmi
        base = closed_only["volume"].iloc[-VOL_MA_LEN:].mean()

    r = rsi(data["close"], RSI_PERIOD)
    rsi_now = float(r.iloc[-1])

    price = float(last["close"])
    candle_chg = (float(last["close"]) / float(last["open"]) - 1) * 100

    vol_ratio = (vol_now / base) if base and base > 0 else 0.0
    vol_ok = vol_ratio >= VOL_FACTOR

    # kisa vade trend yonu (EMA9 vs EMA21)
    e9 = float(ema(data["close"], 9).iloc[-1])
    e21 = float(ema(data["close"], 21).iloc[-1])
    trend = "yukari" if e9 > e21 else "asagi"

    # 24s degisim (96 x 15dk = 24s)
    chg24 = None
    if len(data) >= 97:
        c0 = float(data["close"].iloc[-1 - 96])
        if c0 > 0:
            chg24 = (price / c0 - 1) * 100

    # ham sinyal (hacim filtresi henuz uygulanmadi)
    raw_signal = None
    if rsi_now >= SHORT_RSI:
        raw_signal = "short"
    elif rsi_now <= LONG_RSI:
        raw_signal = "long"

    return {
        "symbol": symbol,
        "rsi": rsi_now,
        "price": price,
        "candle_chg": candle_chg,
        "chg24": chg24,
        "vol_ratio": vol_ratio,
        "vol_ok": vol_ok,
        "trend": trend,
        "raw_signal": raw_signal,
        "candle_ts": int(last["ts"]),
    }


def signal_message(m: dict) -> str:
    head = "🔴 SHORT sinyali" if m["raw_signal"] == "short" else "🟢 LONG sinyali"
    esik = f"≥{SHORT_RSI:g}" if m["raw_signal"] == "short" else f"≤{LONG_RSI:g}"
    token = m["symbol"].split("/")[0]
    vol_txt = (f"ort. x{m['vol_ratio']:.2f} (onaylı ✅)" if m["vol_ok"]
               else f"ort. x{m['vol_ratio']:.2f} (zayıf)")
    chg24 = f"{m['chg24']:+.2f}%" if m["chg24"] is not None else "-"
    return (
        f"{head} — {token}/USDT\n"
        f"RSI({RSI_PERIOD}) {TIMEFRAME}: {m['rsi']:.1f} ({esik})\n"
        f"Fiyat: {fmt_price(m['price'])}\n"
        f"Hacim: {vol_txt}\n"
        f"Mum: {m['candle_chg']:+.2f}%  |  24s: {chg24}\n"
        f"Kısa trend (EMA9/21): {m['trend']}\n"
        f"{now_utc()}\n"
        f"(Bilgi amaclidir, yatirim tavsiyesi degildir.)"
    )


# ---------------- ana dongu ----------------
def check_all(ex: ccxt.Exchange, state: dict) -> None:
    for symbol in SYMBOLS:
        try:
            m = evaluate(ex, symbol)
        except Exception as e:
            log(f"{symbol}: veri hatasi: {e}")
            continue

        st = state.get(symbol, {"zone": None})
        zone = st.get("zone")
        sig = m["raw_signal"]

        if sig is None:
            # notr bolge -> yeniden kur (bir sonraki giriste tekrar uyarsin)
            if zone is not None:
                state[symbol] = {"zone": None, "ts": m["candle_ts"]}
                save_state(state)
            log(f"{symbol:>16}  RSI {m['rsi']:5.1f}  notr")
            continue

        # sinyal var; ayni bolgede daha once uyardiysak tekrar etme (spam yok)
        if zone == sig:
            log(f"{symbol:>16}  RSI {m['rsi']:5.1f}  {sig} (tekrar, atlandi)")
            continue

        # hacim onayi (REQUIRE_VOLUME ise zorunlu)
        if REQUIRE_VOLUME and not m["vol_ok"]:
            log(f"{symbol:>16}  RSI {m['rsi']:5.1f}  {sig} ama hacim zayif "
                f"(x{m['vol_ratio']:.2f}<{VOL_FACTOR}), beklemede")
            continue

        # UYAR
        tg_send(signal_message(m))
        state[symbol] = {"zone": sig, "ts": m["candle_ts"]}
        save_state(state)
        log(f"{symbol:>16}  RSI {m['rsi']:5.1f}  >>> {sig.upper()} UYARISI GONDERILDI")


def snapshot_text(ex: ccxt.Exchange) -> str:
    lines = ["📊 RSI durum (15m, kapanan mum)"]
    rows = []
    for symbol in SYMBOLS:
        try:
            m = evaluate(ex, symbol)
            rows.append((symbol.split("/")[0], m["rsi"], m["vol_ratio"]))
        except Exception as e:
            rows.append((symbol.split("/")[0], None, None))
            log(f"{symbol}: {e}")
    rows.sort(key=lambda x: (x[1] is None, -(x[1] or 0)))
    for tok, rv, vr in rows:
        if rv is None:
            lines.append(f"{tok:<6} -")
        else:
            mark = " 🔴" if rv >= SHORT_RSI else (" 🟢" if rv <= LONG_RSI else "")
            lines.append(f"{tok:<6} RSI {rv:5.1f}  hacim x{vr:.2f}{mark}")
    lines.append(f"\nEsikler: SHORT≥{SHORT_RSI:g}  LONG≤{LONG_RSI:g}  ({now_utc()})")
    return "\n".join(lines)


def main() -> None:
    arg = sys.argv[1] if len(sys.argv) > 1 else ""

    if arg in ("--once", "--snapshot"):
        ex = make_exchange()
        if arg == "--once":
            print(snapshot_text(ex))
        else:
            tg_send(snapshot_text(ex))
            log("Snapshot Telegram'a gonderildi.")
        return

    # Dongu modu: boot'ta ag gec gelebilir -> baglanti kurulana kadar dene.
    ex = None
    attempt = 0
    while ex is None:
        attempt += 1
        try:
            ex = make_exchange()
        except Exception as e:
            log(f"borsa baglantisi yok ({attempt}. deneme): {e}")
            time.sleep(min(10 * attempt, 60))

    state = load_state()
    mode_txt = "canli/anlik mum" if CANDLE_MODE != "closed" else "kapanan mum"
    log(f"RSI uyari botu basladi. {len(SYMBOLS)} token, {TIMEFRAME}, mod={CANDLE_MODE}, "
        f"tarama={LOOP_INTERVAL_SEC}s, SHORT>={SHORT_RSI:g} / LONG<={LONG_RSI:g}, "
        f"hacim onayi={'acik' if REQUIRE_VOLUME else 'kapali'}")
    tg_send(
        f"✅ RSI uyari botu aktif.\n"
        f"{len(SYMBOLS)} token izleniyor ({TIMEFRAME}, {mode_txt}, {LOOP_INTERVAL_SEC}s tarama).\n"
        f"SHORT ≥ {SHORT_RSI:g} RSI, LONG ≤ {LONG_RSI:g} RSI"
        f"{' + hacim onayi' if REQUIRE_VOLUME else ''}.\n"
        f"{now_utc()}"
    )

    while True:
        try:
            check_all(ex, state)
        except Exception as e:
            log(f"dongu hatasi: {e}")
        time.sleep(LOOP_INTERVAL_SEC)


if __name__ == "__main__":
    main()
