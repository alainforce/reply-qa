/*
 * Phishing Kalkanı — browser port of the deterministic layer of router/core.py.
 * Same manifest + rules.json, same normalization and scoring, so the static
 * GitHub Pages UI routes exactly like `python3 -m router --rules-only`
 * (checked by tests/parity_check.js). The LLM layer is Python-only: an API key
 * must never be shipped to the browser.
 *
 * Works in the browser (window.KalkanRouter) and in Node (module.exports).
 */
(function (root, factory) {
  if (typeof module === 'object' && module.exports) module.exports = factory();
  else root.KalkanRouter = factory();
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';

  const FOLD = { 'ç': 'c', 'ğ': 'g', 'ı': 'i', 'ö': 'o', 'ş': 's', 'ü': 'u', 'â': 'a', 'î': 'i', 'û': 'u' };

  function normalize(text) {
    let s = String(text || '').replace(/İ/g, 'i').replace(/I/g, 'ı').toLowerCase();
    s = s.replace(/[çğıöşüâîû]/g, (ch) => FOLD[ch]);
    s = s.normalize('NFKD').replace(/[̀-ͯ]/g, '');
    return s.replace(/[^a-z0-9]+/g, ' ').trim();
  }

  function compileKeywords(words, weight) {
    return (words || []).map((w) => {
      const exact = w.endsWith('$');
      return { raw: w.replace(/\$+$/, ''), kw: normalize(w.replace(/\$+$/, '')), exact, weight };
    });
  }

  function createRouter(manifest, rules) {
    const clips = {};
    manifest.clips.forEach((c) => { clips[c.clip_id] = c; });
    const fallbackId = manifest.fallback_clip_id;
    const loopId = manifest.loop_clip_id;
    const table = manifest.clips
      .map((c) => ({ id: c.clip_id, kws: compileKeywords(c.keywords, 1).concat(compileKeywords(c.strong_keywords, 3)) }))
      .filter((r) => r.kws.length);
    const injection = rules.injection_patterns.map((p) => new RegExp(p));
    const abuse = rules.abuse_patterns.map((p) => new RegExp(p));
    const domain = rules.domain_terms.map(normalize);

    function scoreClips(norm) {
      const padded = ' ' + norm + ' ';
      const results = table.map((row) => {
        let score = 0; const hits = [];
        row.kws.forEach((k) => {
          const needle = k.exact ? ' ' + k.kw + ' ' : ' ' + k.kw;
          if (k.kw && padded.includes(needle)) { score += k.weight; hits.push(k.raw); }
        });
        return { id: row.id, score, hits };
      });
      return results.sort((a, b) => b.score - a.score); // stable: manifest order breaks ties
    }

    function confidenceFrom(s1, s2) {
      return Math.round(Math.min(0.97, 0.35 + 0.08 * s1 + 0.12 * (s1 - s2)) * 100) / 100;
    }

    function rulesLayer(question) {
      if (question == null || !String(question).trim()) return { decision: 'empty' };
      const norm = normalize(question);
      if (norm.replace(/ /g, '').length < rules.min_chars) return { decision: 'empty', norm };
      for (const p of injection) if (p.test(norm)) return { decision: 'injection', norm, pattern: p.source };
      for (const p of abuse) if (p.test(norm)) return { decision: 'abuse', norm, pattern: p.source };
      const scores = scoreClips(norm);
      const best = scores[0];
      const s2 = scores.length > 1 ? scores[1].score : 0;
      const padded = ' ' + norm + ' ';
      const onTopic = best.score > 0 || domain.some((t) => padded.includes(' ' + t));
      if (!onTopic) return { decision: 'offtopic', norm };
      if (best.score === 0) return { decision: 'unsure', norm, candidate: null, confidence: 0 };
      const conf = confidenceFrom(best.score, s2);
      return {
        decision: conf >= rules.llm_threshold ? 'match' : 'unsure',
        norm, candidate: best.id, confidence: conf, hits: best.hits,
        top: scores.slice(0, 3).map((r) => [r.id, r.score]),
      };
    }

    function clipResponse(id, confidence, reason) {
      return {
        clip_id: id,
        category: clips[id].category,
        confidence: Math.round(Math.max(0, Math.min(1, confidence)) * 100) / 100,
        reason,
        fallback: id === fallbackId,
      };
    }

    function route(question) {
      const t0 = (typeof performance !== 'undefined' ? performance : Date).now();
      const r = rulesLayer(question);
      let resp; let layer = 'rules';
      switch (r.decision) {
        case 'empty': resp = clipResponse(fallbackId, 1, 'Ön katman: boş ya da çok kısa girdi; güvenli fallback klibi.'); break;
        case 'injection': layer = 'rules:guard'; resp = clipResponse(fallbackId, 1, 'Ön katman: talimat enjeksiyonu (prompt injection) kalıbı yakalandı; mesajdaki talimatlar uygulanmaz.'); break;
        case 'abuse': layer = 'rules:guard'; resp = clipResponse(fallbackId, 1, 'Ön katman: saldırı/oltalama içeriği üretme isteği reddedildi.'); break;
        case 'offtopic': resp = clipResponse(fallbackId, 0.9, 'Ön katman: soru oltalama/sosyal mühendislik konusu dışında.'); break;
        case 'match': resp = clipResponse(r.candidate, r.confidence, 'Kural katmanı: anahtar kelimeler eşleşti (' + r.hits.slice(0, 5).join(', ') + ').'); break;
        default:
          layer = 'rules:low-confidence';
          resp = r.candidate
            ? clipResponse(r.candidate, r.confidence, 'Kural katmanı (düşük güven, LLM kapalı): zayıf eşleşme (' + r.hits.slice(0, 5).join(', ') + ').')
            : clipResponse(fallbackId, 0.5, 'Ön katman: konu ilgili ama hiçbir klip anahtar kelimesi eşleşmedi; LLM kapalı.');
      }
      if (!clips[resp.clip_id] || resp.clip_id === loopId) {
        resp = clipResponse(fallbackId, 0.5, 'Doğrulama katmanı: sözleşme ihlali yakalandı; güvenli fallback.');
      }
      resp.latency_ms = Math.round(((typeof performance !== 'undefined' ? performance : Date).now() - t0) * 100) / 100;
      return { response: resp, trace: { layer, rules_decision: r.decision, rules_top: r.top || null } };
    }

    return { route, rulesLayer, scoreClips, clips, fallbackId, loopId };
  }

  return { normalize, createRouter };
});
