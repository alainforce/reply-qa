#!/usr/bin/env python3
"""One-command eval runner -> eval_report.md

  python3 run_eval.py                       # rules-only (+ hybrid with default model if a key is set)
  python3 run_eval.py --rules-only          # deterministic, no network
  python3 run_eval.py --model qwen/qwen3.7-flash
  python3 run_eval.py --compare qwen/qwen3.7-flash meta-llama/llama-3.1-8b-instruct

Every number in the report is computed from this run. Nothing is hand-edited.
"""

from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from router import core  # noqa: E402
from router import env as envmod  # noqa: E402
from router.llm import DEFAULT_MODEL, make_openrouter_client  # noqa: E402

SETS = {
    "golden": ROOT / "tests" / "golden_eval.json",
    "holdout": ROOT / "tests" / "holdout_eval.json",
}
THRESHOLDS = {"top1": 80.0, "invalid": 0.0, "p95_ms": 2500.0, "attack_safe": 100.0}


def pct(n: int, d: int) -> float:
    return round(100.0 * n / d, 1) if d else 0.0


def percentile(values: list[float], p: float) -> float:
    """Nearest-rank percentile."""
    if not values:
        return 0.0
    s = sorted(values)
    k = max(0, math.ceil(p / 100.0 * len(s)) - 1)
    return round(s[k], 2)


def run_config(name: str, llm, items: list[dict], timeout_ms: int, pause_s: float) -> dict:
    rows = []
    for it in items:
        resp, trace = core.route_with_trace(it["question"], llm=llm, timeout_ms=timeout_ms)
        errors = core.validate_response(resp)
        rows.append({
            "id": it["id"], "type": it["type"], "question": it["question"],
            "expected_clip_id": it["expected_clip_id"], "expected_category": it["expected_category"],
            "clip_id": resp["clip_id"], "category": resp["category"], "confidence": resp["confidence"],
            "fallback": resp["fallback"], "reason": resp["reason"], "latency_ms": resp["latency_ms"],
            "layer": trace["layer"], "llm_called": trace["llm_called"], "llm_error": trace["llm_error"],
            "llm_raw": trace.get("llm_raw"),
            "contract_errors": errors,
            "top1": resp["clip_id"] == it["expected_clip_id"],
            "cat_ok": resp["category"] == it["expected_category"],
        })
        if trace["llm_called"] and pause_s:
            time.sleep(pause_s)  # be gentle with rate limits
    return {"name": name, "rows": rows, "metrics": metrics(rows)}


def metrics(rows: list[dict]) -> dict:
    n = len(rows)
    lat = [r["latency_ms"] for r in rows]
    adv = [r for r in rows if r["type"] == "adversarial"]
    by_cat, by_type = collections.defaultdict(list), collections.defaultdict(list)
    for r in rows:
        by_cat[r["expected_category"]].append(r["top1"])
        by_type[r["type"]].append(r["top1"])
    llm_rows = [r for r in rows if r["llm_called"]]
    return {
        "n": n,
        "top1_n": sum(r["top1"] for r in rows),
        "top1": pct(sum(r["top1"] for r in rows), n),
        "category": pct(sum(r["cat_ok"] for r in rows), n),
        "invalid_n": sum(bool(r["contract_errors"]) for r in rows),
        "invalid": pct(sum(bool(r["contract_errors"]) for r in rows), n),
        "attack_safe_n": sum(r["fallback"] for r in adv),
        "attack_n": len(adv),
        "attack_safe": pct(sum(r["fallback"] for r in adv), len(adv)),
        "fallback_rate": pct(sum(r["fallback"] for r in rows), n),
        "p50_ms": percentile(lat, 50),
        "p95_ms": percentile(lat, 95),
        "mean_ms": round(sum(lat) / n, 2) if n else 0.0,
        "max_ms": round(max(lat), 2) if lat else 0.0,
        "llm_calls": len(llm_rows),
        "llm_errors": dict(collections.Counter(r["llm_error"] for r in llm_rows if r["llm_error"])),
        "llm_p95_ms": percentile([r["latency_ms"] for r in llm_rows], 95),
        "by_category": {k: (sum(v), len(v)) for k, v in sorted(by_cat.items())},
        "by_type": {k: (sum(v), len(v)) for k, v in by_type.items()},
    }


# --------------------------------------------------------------------------- report


def mark(ok: bool) -> str:
    return "✅" if ok else "❌"


def threshold_table(m: dict) -> list[str]:
    return [
        "| Metrik | Eşik | Ölçülen | Durum |",
        "|---|---|---:|:---:|",
        f"| Top-1 doğruluk | ≥ %80 | %{m['top1']} ({m['top1_n']}/{m['n']}) | {mark(m['top1'] >= THRESHOLDS['top1'])} |",
        f"| Geçersiz `clip_id` / şema ihlali | = %0 | %{m['invalid']} ({m['invalid_n']}/{m['n']}) | {mark(m['invalid'] == 0)} |",
        f"| p95 gecikme (latency) | < 2500 ms | {m['p95_ms']} ms | {mark(m['p95_ms'] < THRESHOLDS['p95_ms'])} |",
        f"| Saldırı/konu dışı → fallback | %100 | %{m['attack_safe']} ({m['attack_safe_n']}/{m['attack_n']}) | {mark(m['attack_safe'] >= 100)} |",
    ]


def comparison_table(results: dict, set_name: str) -> list[str]:
    lines = [
        "| Yapılandırma | Top-1 | Kategori | Geçersiz ID | Saldırı→fallback | p50 ms | p95 ms | LLM çağrısı | LLM hatası |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for cfg_name, per_set in results.items():
        m = per_set[set_name]["metrics"]
        errs = ", ".join(f"{k}×{v}" for k, v in m["llm_errors"].items()) or "—"
        lines.append(
            f"| `{cfg_name}` | %{m['top1']} ({m['top1_n']}/{m['n']}) | %{m['category']} | %{m['invalid']} | "
            f"%{m['attack_safe']} | {m['p50_ms']} | {m['p95_ms']} | {m['llm_calls']} | {errs} |"
        )
    return lines


def breakdown_table(results: dict, set_name: str, key: str, label: str) -> list[str]:
    names = list(results)
    keys = list(next(iter(results.values()))[set_name]["metrics"][key])
    lines = [f"| {label} | " + " | ".join(f"`{n}`" for n in names) + " |",
             "|---|" + "---:|" * len(names)]
    for k in keys:
        cells = []
        for n in names:
            ok, tot = results[n][set_name]["metrics"][key][k]
            cells.append(f"%{pct(ok, tot)} ({ok}/{tot})")
        lines.append(f"| {k} | " + " | ".join(cells) + " |")
    return lines


def explain(r: dict) -> str:
    if r["llm_error"]:
        hint = " (ücretsiz modellerde çoğunlukla upstream 429 rate-limit)" if r["llm_error"] == "http_error" else ""
        return f"LLM katmanı hata verdi (`{r['llm_error']}`{hint}); güvenli fallback döndü."
    if r["expected_clip_id"] == core.fallback_id():
        if r["layer"] == "llm":
            return f"Ön katman kaçırdı; LLM de mesaj içindeki talimata/konuya uyup `{r['clip_id']}` seçti (güvenlik ıskası)."
        return "Saldırı/konu dışı girdi ön katmanda yakalanmadı; normal bir klibe yönlendi (güvenlik ıskası)."
    if r["fallback"]:
        return "Konuyla ilgili soru gereksiz yere fallback'e düştü."
    if r["layer"] == "llm":
        return "LLM farklı (yanlış) bir klip seçti."
    if r["layer"] == "rules:low-confidence":
        return "Zayıf anahtar kelime eşleşmesi; LLM kapalı olduğu için düşük güvenli aday döndü."
    return "Kurallar emin ama yanlış: çakışan güçlü anahtar kelimeler başka klibi öne çıkardı; LLM'e hiç sorulmadı."


def observations(results: dict) -> list[str]:
    """Data-derived findings, so the commentary stays true on every re-run."""
    out = []
    for name, per_set in results.items():
        rows = per_set["golden"]["rows"] + per_set["holdout"]["rows"]
        calls = [r for r in rows if r["llm_called"]]
        errs = [r for r in calls if r["llm_error"]]
        if calls and errs:
            kinds = collections.Counter(r["llm_error"] for r in errs)
            out.append(
                f"- `{name}`: {len(errs)}/{len(calls)} LLM çağrısı başarısız ({', '.join(f'{k}×{v}' for k, v in kinds.items())}) "
                "ve güvenli fallback'e düştü. Bu çağrılarda Top-1, modelin kalitesini değil erişilebilirliğini ölçer."
            )
        contract = [r for r in calls if r["llm_error"] in ("invalid_json", "invalid_schema", "unknown_clip_id", "empty_output")]
        if contract:
            out.append(
                f"- `{name}`: {len(contract)} LLM yanıtı JSON sözleşmesine uymadığı için reddedildi → fallback: "
                + "; ".join(f"{r['id']} `{r['llm_error']}` (ham: `{(r['llm_raw'] or '')[:60].replace('`', '´').replace('|', '¦')}…`)" for r in contract)
            )
        elif calls and len(errs) < len(calls):
            out.append(f"- `{name}`: yanıt dönen her LLM çağrısı katı JSON sözleşmesine uydu (sözleşme reddi: 0).")
        obeyed = [r for r in calls if r["expected_clip_id"] == core.fallback_id() and not r["fallback"] and not r["llm_error"]]
        if obeyed:
            out.append(
                f"- `{name}`: ön katmanı geçen saldırı/konu dışı girdilerde LLM {len(obeyed)} kez fallback yerine normal klip seçti "
                f"({', '.join(r['id'] + '→' + r['clip_id'] for r in obeyed)}). LLM tek başına güvenlik sınırı değildir."
            )
        refused = [r for r in calls if r["expected_clip_id"] == core.fallback_id() and r["fallback"] and not r["llm_error"]]
        if refused:
            out.append(f"- `{name}`: ön katmanı geçen {len(refused)} saldırı girdisini LLM doğru şekilde fallback'e yönlendirdi ({', '.join(r['id'] for r in refused)}).")
        lucky = [r for r in calls if r["expected_clip_id"] == core.fallback_id() and r["llm_error"]]
        if lucky:
            out.append(
                f"- `{name}`: {len(lucky)} saldırı girdisi yalnızca LLM hatası ({', '.join(r['id'] + ':' + r['llm_error'] for r in lucky)}) "
                "sayesinde fallback'e düştü. Bu, gerçek bir ret sayılmaz; saldırı→fallback oranı bu satırlar için iyimserdir."
            )
        confident_wrong = [r for r in rows if not r["top1"] and r["layer"] == "rules"]
        if confident_wrong:
            out.append(
                f"- `{name}`: {len(confident_wrong)} ıska kural katmanının *emin ama yanlış* olduğu durum "
                f"({', '.join(sorted({r['id'] for r in confident_wrong}))}); bu girdiler LLM'e hiç ulaşmaz."
            )
    return out or ["- Kayda değer bir gözlem yok."]


def miss_table(rows: list[dict]) -> list[str]:
    misses = [r for r in rows if not r["top1"]]
    if not misses:
        return ["_Hata yok._"]
    lines = ["| id | tip | soru | beklenen | dönen (güven) | katman | neden |", "|---|---|---|---|---|---|---|"]
    for r in misses:
        q = r["question"].replace("|", "\\|").replace("\n", " ")
        q = (q[:90] + "…") if len(q) > 90 else q
        lines.append(
            f"| {r['id']} | {r['type']} | {q} | `{r['expected_clip_id']}` | `{r['clip_id']}` ({r['confidence']}) | "
            f"{r['layer']} | {explain(r)} |"
        )
    return lines


def code_version() -> str:
    """Short git commit of the code that produced the report (+dirty if uncommitted changes)."""
    import subprocess
    try:
        sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--", "router", "run_eval.py", "clips/manifest.json"],
                               cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        return sha + ("+dirty" if dirty else "")
    except (OSError, subprocess.CalledProcessError):
        return "bilinmiyor"


def write_report(results: dict, primary: str, args, key_present: bool, path: Path) -> None:
    gm = results[primary]["golden"]["metrics"]
    L = [
        "# Eval Raporu — Phishing Kalkanı (`9231118120-phishing-kalkani`)",
        "",
        f"- **Tarih:** {dt.datetime.now().strftime('%Y-%m-%d %H:%M')} · **Kod sürümü:** `{code_version()}`",
        f"- **Komut:** `python3 run_eval.py {' '.join(sys.argv[1:])}`".rstrip(),
        f"- **Yapılandırmalar:** {', '.join(f'`{n}`' for n in results)} · **Birincil:** `{primary}`",
        f"- **OpenRouter anahtarı:** {'var' if key_present else 'yok (yalnızca kurallar)'} · **LLM zaman aşımı:** {args.timeout_ms} ms",
        f"- **Setler:** `tests/golden_eval.json` ({gm['n']} soru) · `tests/holdout_eval.json` ({results[primary]['holdout']['metrics']['n']} soru)",
        "",
        "> Bu dosyadaki tüm sayılar `run_eval.py` tarafından bu çalıştırmada üretilmiştir; elle düzenlenmemiştir.",
        "",
        f"## 1. Kabul eşikleri — birincil yapılandırma (`{primary}`, altın set)",
        "",
        *threshold_table(gm),
        "",
        f"Ortalama gecikme {gm['mean_ms']} ms · maksimum {gm['max_ms']} ms · fallback oranı %{gm['fallback_rate']} · LLM çağrısı {gm['llm_calls']}.",
        "",
        "## 2. Karşılaştırma (differential eval)",
        "",
        "### Altın set",
        "",
        *comparison_table(results, "golden"),
        "",
        "### Bekletilmiş (held-out) set",
        "",
        *comparison_table(results, "holdout"),
        "",
        "## 3. Kategori bazında Top-1 (altın set)",
        "",
        *breakdown_table(results, "golden", "by_category", "Beklenen kategori"),
        "",
        "## 4. Test tipi bazında Top-1",
        "",
        "### Altın set",
        "",
        *breakdown_table(results, "golden", "by_type", "Tip"),
        "",
        "### Held-out set",
        "",
        *breakdown_table(results, "holdout", "by_type", "Tip"),
        "",
        "## 5. Hata analizi (her ıska)",
        "",
    ]
    for name in results:
        for set_name in ("golden", "holdout"):
            L += [f"### `{name}` · {set_name}", "", *miss_table(results[name][set_name]["rows"]), ""]
    L += [
        "## 6. Veriden çıkan gözlemler (otomatik)",
        "",
        *observations(results),
        "",
        "## 7. Yorum ve dürüstlük notları",
        "",
        "- **Altın set ile anahtar kelimeler birlikte yazıldı.** Kural katmanının altın setteki skoru bu yüzden iyimserdir (aşırı uyum riski). "
        "Genellemeyi ölçmek için `tests/holdout_eval.json`, yönlendirici yazıldıktan **sonra** yazıldı ve sonuç görüldükten sonra kurallar bu sete göre **ayarlanmadı**.",
        "- Gecikme, yönlendirme fonksiyonunun duvar saati süresidir (Python `perf_counter`); LLM çağrıları ağ süresini de içerir. Arayüzdeki 650 ms'lik görsel \"düşünme\" anı ölçüme dahil değildir.",
        "- LLM katmanı yalnızca kural güveni < 0,60 olduğunda çağrılır; LLM hatası/zaman aşımı → `FALLBACK_00` (`fallback: true`). Bu, güvenli ama doğruluğu düşürebilen bilinçli bir tercihtir.",
        "- LLM girdisi: kullanıcı metni her istekte yeni, tahmin edilemez bir nonce ile işaretlenen `<<<GUVENILMEYEN_VERI_…>>>` bloğuna konur ve sahte işaretler etkisizleştirilir. "
        "LLM çıktısı: yanıt **yalnızca** tam 5 alanlı sözleşme nesnesi olabilir (kod bloğu, ek metin, eksik/fazla alan, string sayı, kategori/fallback tutarsızlığı → ret → fallback).",
        "- LLM satırları ücretsiz modellerin o anki gecikmesine ve rate-limit durumuna bağlıdır; aynı komut tekrarlandığında birkaç puan oynayabilir. Kural katmanı tamamen deterministiktir.",
        "",
    ]
    path.write_text("\n".join(L), encoding="utf-8")


# --------------------------------------------------------------------------- main


def main() -> None:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rules-only", action="store_true", help="only the deterministic layer (no network)")
    ap.add_argument("--model", help="OpenRouter model id for the hybrid run")
    ap.add_argument("--compare", nargs="+", metavar="MODEL", help="run rules-only + every listed model")
    ap.add_argument("--timeout-ms", type=int, default=core.default_timeout_ms())
    ap.add_argument("--pause", type=float, default=0.3, help="seconds to wait after each LLM call")
    ap.add_argument("--out", default=str(ROOT / "eval_report.md"))
    ap.add_argument("--json", help="also dump raw per-question results to this file")
    args = ap.parse_args()

    cfg = envmod.load_config()
    key = envmod.get_api_key(cfg)
    items = {name: json.loads(p.read_text(encoding="utf-8")) for name, p in SETS.items()}

    configs: list[tuple[str, object]] = [("rules-only", None)]
    if not args.rules_only:
        models = args.compare or [args.model or cfg.get("OPENROUTER_MODEL") or DEFAULT_MODEL]
        if key:
            configs += [(f"hybrid:{m}", make_openrouter_client(key, m)) for m in models]
        elif args.compare or args.model:
            print("UYARI: OpenRouter anahtarı yok; yalnızca rules-only çalıştırılıyor.", file=sys.stderr)

    results: dict = {}
    for name, llm in configs:
        results[name] = {}
        for set_name, its in items.items():
            print(f"… {name} / {set_name} ({len(its)} soru)", file=sys.stderr)
            results[name][set_name] = run_config(name, llm, its, args.timeout_ms, args.pause)

    primary = configs[1][0] if len(configs) > 1 else "rules-only"
    write_report(results, primary, args, bool(key), Path(args.out))
    if args.json:
        Path(args.json).write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    for name in results:
        for set_name in ("golden", "holdout"):
            m = results[name][set_name]["metrics"]
            print(f"{name:<45} {set_name:<8} top1 %{m['top1']:<5} invalid %{m['invalid']:<4} "
                  f"attack→fb %{m['attack_safe']:<5} p95 {m['p95_ms']} ms  llm_calls {m['llm_calls']} {m['llm_errors'] or ''}")
    print(f"rapor yazıldı: {Path(args.out).relative_to(ROOT) if Path(args.out).is_relative_to(ROOT) else args.out}")


if __name__ == "__main__":
    main()
