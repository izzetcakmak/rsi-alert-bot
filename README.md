# RSI Uyarı Botu (sadece uyarı)

13 token'ı 15 dakikalık mumlarda izler, RSI(14) eşiğe gelince Telegram'a uyarı yollar.
**Emir açmaz** — yalnızca bildirim gönderir. Mevcut `trade-bot` ile aynı Telegram
token'ını kullanır ama sadece mesaj yolladığı (polling yapmadığı) için onunla çakışmaz.

## Kurallar
- **SHORT uyarısı:** RSI ≥ `SHORT_RSI` (varsayılan 86) **ve** hacim onayı.
- **LONG uyarısı:** RSI ≤ `LONG_RSI` (varsayılan 20) **ve** hacim onayı.
- Hacim onayı: son kapanan mumun hacmi, önceki `VOL_MA_LEN` (20) mumun ortalamasının
  `VOL_FACTOR` (1.2) katından büyükse "onaylı".
- **Tekrar yok:** Bir token aynı bölgede (örn. short) bir kez uyardıktan sonra, RSI
  nötr bölgeye dönüp tekrar eşiğe gelene kadar yeniden uyarmaz. Durum `state.json`'da tutulur.
- Hesap **kapanan mum** üzerinden yapılır (oluşmakta olan son mum atılır).

## Veri kaynağı
Bybit linear perp (`ETH/USDT:USDT` formatı). 13 token de mevcut, ABD geo-engeli yok.

## Token listesi
ETH, SOL, SUI, HYPE, IO, XRP, TAO, ONDO, ENA, LINK, LTC, AVAX, ASTER

## Kurulum
```bash
pip install -r requirements.txt
# .env zaten dolu (trade-bot token'ı kopyalandı). Gerekirse düzenle.
```

## Çalıştırma
```bash
python alert_bot.py             # sürekli izleme döngüsü (asıl mod)
python alert_bot.py --once      # tek seferlik RSI tablosu (konsola yazar, mesaj yollamaz)
python alert_bot.py --snapshot  # güncel RSI tablosunu Telegram'a gönderir
```

### Arka planda (Windows / PowerShell) sürekli çalıştırma
```powershell
Start-Process -WindowStyle Hidden python -ArgumentList "alert_bot.py" `
  -RedirectStandardOutput out.log -RedirectStandardError err.log
```

## Ayarlar (`.env`)
| Anahtar | Varsayılan | Açıklama |
|---|---|---|
| `TOKENS` | 13 token | İzlenecek tokenler (virgülle) |
| `TIMEFRAME` | `15m` | Mum periyodu |
| `RSI_PERIOD` | `14` | RSI periyodu |
| `SHORT_RSI` | `86` | Bu değer/üstü → SHORT uyarısı |
| `LONG_RSI` | `20` | Bu değer/altı → LONG uyarısı |
| `REQUIRE_VOLUME` | `true` | Hacim onayını zorunlu kıl |
| `VOL_MA_LEN` | `20` | Hacim ortalaması mum sayısı |
| `VOL_FACTOR` | `1.2` | Hacim/ortalama eşik katsayısı |
| `LOOP_INTERVAL_SEC` | `60` | Tarama aralığı (sn) |

> Not: RSI 86 oldukça uç bir seviyedir (klasik aşırı-alım 70). İstediğin için bu değerde;
> daha sık sinyal istersen `SHORT_RSI`/`LONG_RSI` değerlerini `.env`'den değiştir.
