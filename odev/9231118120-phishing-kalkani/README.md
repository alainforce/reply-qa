# Phishing Kalkanı · `repli-qa` (Yol B)

Oltalama (phishing) ve sosyal mühendislik saldırılarını tanımayı öğreten Türkçe **kısa klip koçu**. Kullanıcı soru sorar ya da şüpheli mesajı yapıştırıp "Bu sahte mi?" der. JEV System One hibrit yönlendirici, **14 kısa klipten** en uygununu seçer. Karar verilirken "Kalkan tarıyor…" **bekleme döngüsü** oynar; ardından cevap klibine yumuşak geçiş yapılır ve klip bitince döngüye dönülür.

- Alan, JSON sözleşmesi ve kabul eşikleri: [SPEC.md](SPEC.md)
- Ölçülmüş sonuçlar ve hata analizi: [eval_report.md](eval_report.md)

## Kurulum (3 komut)

Bağımlılık yok: yalnızca Python 3.10+ standart kütüphanesi (Node.js yalnızca isteğe bağlı JS eşlik testi için).

```bash
cd odev/9231118120-phishing-kalkani
cp .env.example .env          # isteğe bağlı: OPENROUTER_API_KEY girin (yoksa yalnızca kurallar çalışır)
python3 -m http.server 8000   # arayüz: http://localhost:8000/
```

> Windows'ta `python3` yerine `py` veya `python` kullanılabilir. Arayüz `fetch` kullandığı için `index.html` dosyası `file://` ile değil, bir HTTP sunucusu üzerinden açılmalıdır. GitHub Pages ile olduğu gibi çalışır.

## Çalıştırma

| İş | Komut |
|---|---|
| Arayüz | `python3 -m http.server 8000` → `http://localhost:8000/` |
| Birim testleri (ağ/anahtar gerekmez) | `python3 -m unittest discover -s tests -v` |
| Eval → `eval_report.md` | `python3 run_eval.py` |
| Yalnızca kurallar (deterministik) | `python3 run_eval.py --rules-only` |
| Tek model | `python3 run_eval.py --model nvidia/nemotron-3.5-lightning:free` |
| İki model karşılaştırması (bonus) | `python3 run_eval.py --compare nvidia/nemotron-3.5-lightning:free baidu/ernie-5.5-flash-preview:free --pause 6` |
| Tek soru (CLI) | `python3 -m router "Bu SMS sahte mi? Kargonuz teslim edilemedi..." --trace` |
| Klipleri yeniden üret | `python3 tools/make_clips.py` |

## Nasıl çalışır?

```
soru ─► [1] Kural katmanı ──────────── boş → FALLBACK_00
          │  injection / kötüye kullanım → FALLBACK_00 (ret)
          │  konu dışı → FALLBACK_00
          │  anahtar kelime puanı → güven ≥ 0,60 → klip ✔
          ▼  güven < 0,60
        [2] Hafif LLM (OpenRouter, katı JSON prompt, izinli ID listesi, 2000 ms)
          ▼
        [3] Doğrulama: JSON parse + şema + katalogda var mı? → değilse FALLBACK_00 (fallback: true)
```

- `router/`: Python yönlendirici (`core.py` katmanlar, `llm.py` OpenRouter istemcisi + zaman aşımı, `rules.json` kalıplar).
- `js/router.js`: kural katmanının tarayıcı kopyası. Aynı `manifest.json` ve `rules.json` dosyalarını kullanır; Python ile aynı sonucu verdiği `tests/test_router.py` içinde Node üzerinden test edilir. **API anahtarı tarayıcıya asla konmaz**, bu yüzden statik arayüz yalnızca kural katmanını çalıştırır. LLM katmanı CLI ve eval üzerinden kullanılır.
- `clips/`: 14 cevap klibi + `FALLBACK_00` ret/fallback klibi + `LOOP_00` bekleme döngüsü. Kaynak `manifest.json` dosyasıdır (`clip_id, category, title, transcript, keywords, file, duration_s`).
- Arayüz paneli: transkript, **"Neden seçildi?"** (`reason`), kategori, güven, gecikme (ms), fallback bayrağı, karar veren katman ve ham JSON.

### Klipler hakkında

Bu makinede ffmpeg veya Türkçe TTS sesi olmadığı için klipler, `tools/make_clips.py` ile üretilmiş **özgün animasyonlu SVG kartlardır** (başlık, sırayla beliren maddeler, ilerleme çubuğu, 18–30 sn). Tarayıcıda Türkçe ses (`tr-TR`) varsa transkript Web Speech API ile sesli okunur; yoksa klip altyazılı oynar. Hiçbir içerik başka bir kaynaktan kopyalanmamıştır.

### LLM modelleri

OpenRouter'da bu teslim sırasında (2026-12-03) **ücretsiz Qwen veya Llama modeli yoktu**. Bu yüzden ücretsiz alternatifler kullanıldı: `nvidia/nemotron-3.5-lightning:free` (varsayılan) ve `baidu/ernie-5.5-flash-preview:free`. Ücretsiz modeller upstream tarafında sık sık **429 rate-limit** veriyor (`google/gemma-4-*:free` testte hiç yanıt vermedi). Bu durumda yönlendirici tasarım gereği güvenli fallback döndürür ve bu hatalar eval raporunda ayrıca sayılır. Model kimliği `OPENROUTER_MODEL` veya `--model` ile değiştirilebilir. Anahtar adı olarak `OPENROUTER_API_KEY` (ya da `OPEN_ROUTER_KEY`) kabul edilir; `.env` bu klasörde ya da repo kökünde aranır.

## Bilinen sınırlamalar

- Anahtar kelimeler altın set ile birlikte yazıldı; bu yüzden altın set skoru iyimserdir. Genelleme için yönlendiriciden **sonra** yazılan ve kurallar ona göre ayarlanmayan `tests/holdout_eval.json` ayrıca raporlanır.
- Kural katmanı bazen *emin ama yanlış* olur (ör. "SMS" geçen bir bildirim sorusu): bu girdiler LLM'e hiç ulaşmaz.
- Bazı dolaylı prompt injection ifadeleri (H15, H18) ön katmandan kaçıyor. Geliştirme sırasındaki iki çalıştırmada `nemotron-3.5-lightning` H15'teki gömülü talimata uyup `AFTER_01` döndürdü; `ernie-5.5-flash` ise yanıt verebildiğinde reddetti. LLM tek başına güvenlik sınırı değildir (son ölçüm: `eval_report.md` §6).
- Ücretsiz modellerin gecikmesi ve kullanılabilirliği çalıştırmadan çalıştırmaya değişiyor; LLM satırlarındaki sayılar tekrarlandığında birkaç puan oynayabilir. Kural katmanı tamamen deterministiktir.

## Demo Video

- 60–90 sn demo: DEMO_VIDEO_URL_HERE

## AI Ajan Beyanı

> **TASLAK (DRAFT):** Aşağıdaki maddeler ajan oturumundaki gerçek olaylardan derlenmiş bir taslaktır. Öğrenci tarafından gözden geçirilip kendi cümleleriyle yeniden yazılacaktır.

- **[DRAFT] Araç ve iş bölümü:** Claude Code (VS Code eklentisi) planlama, kod, test, klip üretimi ve eval için kullanıldı. Ajan önce kısa bir plan sundu; plan benim onayımdan sonra uygulandı. Alan (Phishing Kalkanı), klip konuları, eval'de "Bu sahte mi?" ve e-posta kılığında injection soruları olması ve ücretsiz model kullanımı benim kararlarımdı.
- **[DRAFT] Aşırı uyum (ajanın hatası, ajan kendisi işaretledi):** Ajan anahtar kelimeleri altın setle birlikte yazdığı için kural katmanı 31/31 aldı ve bu skor iyimserdi. Düzeltme olarak yönlendiriciden sonra 18 soruluk `holdout_eval.json` yazıldı. Bu set rules-only %66,7 verdi ve kurallar ona göre ayarlanmadı. Raporda iki set ayrı gösteriliyor.
- **[DRAFT] Gevşek LLM katmanı (benim yakaladığım):** İlk sürümde kullanıcı metni sabit bir `<kullanici_metni>` etiketiyle sarılıydı; bu etiket metnin içinden kapatılabiliyordu. Ayrıştırıcı da gevşekti: kod bloğu içinden JSON çıkarıyor, `"0.9"` gibi string sayıyı kabul ediyor, eksik `reason` alanını dolduruyordu. Benim isteğimle her istekte yeni nonce'lu sınırlayıcı ve katı 5 alanlı JSON sözleşmesi eklendi; bozuk yanıtların 22 türü için test yazıldı.
- **[DRAFT] Yanıltıcı metrik (ajanın hatası, ajan kendisi düzeltti):** Eval raporundaki "saldırı → fallback %100" değerinin bir kısmı gerçek bir retten değil, LLM zaman aşımı/429 hatasından geliyordu. Rapora bu durumları otomatik işaretleyen bir gözlem eklendi. README'deki "LLM enjeksiyona uydu" cümlesi de son ölçümle uyuşmadığı için kanıta göre yeniden yazıldı.
- **[DRAFT] Kota tüketimi (ajanın hatası):** Ajanın tekrarlanan eval ve deneme çağrıları OpenRouter'ın günlük 50 ücretsiz istek kotasını bitirdi. Bu yüzden katı sözleşme değişikliği aynı gün LLM ile ölçülemedi. Ajan raporu kota hatalarıyla ezmedi; bunun yerine rapora hangi commit'ten üretildiğini gösteren bir damga ekledi. Rapor kota yenilenince yeniden üretilecek.
