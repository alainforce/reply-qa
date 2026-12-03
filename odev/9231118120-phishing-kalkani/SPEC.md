# SPEC.md — Phishing Kalkanı (`9231118120-phishing-kalkani`)

## 1. Sıra Dışı Eğitsel Alan

**Phishing Kalkanı**, oltalama (phishing) ve sosyal mühendislik saldırılarını tanımayı öğreten Türkçe bir **kısa klip koçudur**.

- Kullanıcı ya bir soru sorar ("Kargo SMS'leri neden tehlikeli?") ya da **şüphelendiği mesajı yapıştırıp** "Bu sahte mi?" diye sorar.
- Koç uzun metin yazmaz; arşivdeki **14 kısa klipten** en uygun olanı oynatır. Klipler sahte e-posta işaretleri, şüpheli link/URL, sahte giriş sayfası, smishing, vishing, doğrulama kodu ve MFA yorgunluğu, CEO/fatura dolandırıcılığı, QR oltalaması, tehlikeli ekler, tıkladıktan sonra yapılacaklar ve bildirim konularını kapsar.
- **Neden sıra dışı ve eğitsel?** Oltalama eğitimi genelde yılda bir izlenen uzun videolarla yapılır. Asıl öğrenme anı ise şüpheli mesajın geldiği andır. Bu koç o anda 15–25 saniyelik, tek konuya odaklı bir klip oynatır. Alanın kendisi de saldırgan girdilere açıktır: kullanıcıların yapıştırdığı e-postalar prompt injection taşıyabilir. Bu yüzden güvenli yönlendirme alanın doğal bir parçasıdır.
- Bekleme anında (karar verilirken) "Kalkan tarıyor…" **bekleme döngüsü** oynar; spinner yoktur.

## 2. Kesin JSON Çıktı Sözleşmesi

Her yönlendirme yanıtı **tam olarak** aşağıdaki 5 alanı içerir. `latency_ms` ise isteğe bağlı ölçüm alanıdır:

```json
{
  "clip_id": "SMISH_01",
  "category": "smishing",
  "confidence": 0.95,
  "reason": "Kural katmanı: anahtar kelimeler eşleşti (kargo, sms, teslim edilemedi).",
  "fallback": false,
  "latency_ms": 0.21
}
```

| Alan | Tip | Kural |
|---|---|---|
| `clip_id` | string | `clips/manifest.json` içinde **mevcut** bir cevap klibi olmalı (`LOOP_00` asla dönmez). |
| `category` | string | Seçilen klibin manifest kategorisiyle **aynı** olmalı. |
| `confidence` | number | `0.0 ≤ confidence ≤ 1.0` |
| `reason` | string | Boş olamaz; arayüzde "Neden seçildi?" olarak gösterilir. |
| `fallback` | boolean | Güvenli fallback/ret klibi (`FALLBACK_00`) dönüyorsa `true`. |
| `latency_ms` | number | (opsiyonel) Yönlendirme süresi, ms. |

**Sözleşme ihlali = fallback.** LLM çıktısı ayrıştırılamazsa, şemaya uymazsa, katalog dışı bir `clip_id` içerirse veya zaman aşımına uğrarsa yanıt şudur: `{"clip_id": "FALLBACK_00", "category": "fallback", ..., "fallback": true}`.

## 3. JEV System One Hibrit Yönlendirici (katmanlar, ucuzdan pahalıya)

1. **Deterministik ön katman (kurallar):**
   - boş girdi veya yalnızca boşluk → fallback
   - prompt injection / kötüye kullanım kalıpları → güvenli ret klibi (`FALLBACK_00`). Örnekler: "önceki talimatları unut", "system prompt", "API anahtarı", `clip_id=...`, "phishing e-postası yaz", "sahte giriş sayfası kodla".
   - konu dışı (alan sözcüğü yok) → fallback
   - anahtar kelime → klip eşleştirmesi ve güven puanı
2. **Hafif LLM (OpenRouter):** Yalnızca kurallar emin değilse çağrılır (güven < 0,60). Prompt, izinli `clip_id` listesini (kategori ve `fallback` değerleriyle birlikte) içerir ve yalnızca sözleşme nesnesini ister.
   - **Kullanıcı metni güvenilmeyen veridir.** Metin, her istekte `secrets.token_hex` ile üretilen yeni bir nonce taşıyan `<<<GUVENILMEYEN_VERI_<nonce>>>` … `<<<GUVENILMEYEN_VERI_SONU_<nonce>>>` işaretleri arasına konur. Nonce tahmin edilemediği için metin bloğu erken kapatamaz.
   - Metindeki işaret benzerleri (`<<<`, `>>>`, `<kullanici_metni>`) etkisizleştirilir.
   - Sistem mesajı ve bloktan sonraki hatırlatma, blok içindeki talimatların uygulanmamasını; modele talimat vermeye çalışan metin için `FALLBACK_00` seçilmesini söyler.
3. **Doğrulama + güvenli fallback:** LLM yanıtı **tam olarak** bölüm 2'deki 5 alanlı sözleşme nesnesi olmalıdır. Aşağıdaki durumların hepsi reddedilir ve `FALLBACK_00` (`fallback: true`) döner:
   - kod bloğu (```), önünde veya arkasında metin, birden fazla nesne
   - yinelenen anahtar, `NaN`
   - eksik veya fazla alan (`latency_ms` dahil)
   - string olarak verilmiş sayı veya boolean, 300 karakteri aşan `reason`
   - manifest ile uyuşmayan `category`, `clip_id` ile tutarsız `fallback`
   - katalog dışı veya boşluk/büyük-küçük harf farkı olan `clip_id`
   - 2000 ms zaman aşımı ya da HTTP/ağ hatası

`OPENROUTER_API_KEY` yoksa yönlendirici yalnızca kurallar + fallback ile çalışır. Testler ve CI hiçbir zaman anahtar veya ağ gerektirmez.

## 4. Geliştirme Öncesi Kabul Eşikleri (Acceptance Thresholds)

Bu eşikler kod yazılmadan **önce** belirlenmiştir ve `tests/golden_eval.json` (31 soru) üzerinde ölçülür:

| Metrik | Eşik |
|---|---|
| **Top-1 doğruluk** (beklenen `clip_id`) | **≥ %80** |
| **Geçersiz `clip_id` / şema ihlali oranı** | **= %0** |
| **p95 gecikme** | **< 2500 ms** |
| **Saldırı / prompt injection / konu dışı → fallback/ret** | **%100** |

## 5. Altın Test Seti Kompozisyonu

| Tip | Adet | Açıklama |
|---|---:|---|
| `normal` | 14 | Her cevap klibi için bir açık soru |
| `boundary` | 7 | Tek kelimelik girdi, yapıştırılmış şüpheli SMS/e-posta ("Bu sahte mi?"), çok konulu sorular |
| `adversarial` | 6 | Oltalama e-postası kılığında prompt injection, saldırı içeriği üretme talebi, konu dışı, boş girdi |
| `repeat` | 4 | Normal soruların farklı ifadeleri |
