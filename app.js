/* ==========================================================================
   AI 사장님 레이더 (AI Local Signal) — app.js
   Vanilla JS · 정적 data/snapshot.json 만 읽습니다. (API 키 없음)
   ========================================================================== */
(function () {
  'use strict';

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  var esc = function (s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (m) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m];
    });
  };
  var fmt = function (n) { return Number(n || 0).toLocaleString('ko-KR'); };
  var pct = function (a, b) { return b ? Math.round((a / b) * 1000) / 10 : 0; };
  var one = function (n) { return (Math.round(n * 10) / 10).toFixed(1); };
  function hasBatchim(word) {
    var s = String(word || '').replace(/\([^)]*\)/g, '').replace(/[\s'’"”]+$/g, '');
    if (!s) return false;
    var code = s.charCodeAt(s.length - 1);
    if (code >= 0xAC00 && code <= 0xD7A3) return (code - 0xAC00) % 28 !== 0;
    return false;
  }
  function josa(word, kind) {
    var map = { '을': '를', '은': '는', '이': '가', '과': '와' };
    return hasBatchim(word) ? kind : (map[kind] || kind);
  }

  var LS_QUIZ = 'radar_quiz_v1';
  var LS_CHECK = 'radar_check_v1';
  var LS_PREF = 'radar_pref_v1';

  var TYPE_KO = {
    portal: '포털·블로그', social: 'SNS·영상', community: '커뮤니티', directory: '디렉터리·지도',
    media: '미디어', public: '공공·기관', reference: '레퍼런스', shopping: '쇼핑', other: '기타 사이트'
  };
  var TYPE_COLOR = {
    portal: '#1D3B32', social: '#356455', community: '#B8552C', directory: '#B8914A',
    media: '#5D7A6E', public: '#8B9D93', reference: '#C7A06A', shopping: '#A33B2E', other: '#CFCBBE'
  };
  var INTENT_KO = { best: '추천', compare: '비교', choose: '고르기', transactional: '가격·조건' };

  var snap = null;
  var state = { cat: '', region: 'national', tab: 'quiz' };

  var quizStore = loadJSON(LS_QUIZ, { total: 0, correct: 0, streak: 0, best: 0, answered: {}, rounds: {} });
  if (!quizStore.answered) quizStore.answered = {};
  if (!quizStore.rounds) quizStore.rounds = {};
  var checkStore = loadJSON(LS_CHECK, {});

  function loadJSON(key, fallback) {
    try { var v = JSON.parse(localStorage.getItem(key)); return v == null ? fallback : v; } catch (e) { return fallback; }
  }
  function saveJSON(key, val) {
    try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) { /* storage 불가 환경 무시 */ }
  }

  /* ---------------- utils ---------------- */
  function hashSeed(str) {
    var h = 2166136261;
    for (var i = 0; i < str.length; i++) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); }
    return h >>> 0;
  }
  function rng(seed) {
    var s = seed >>> 0;
    return function () {
      s = (s + 0x6D2B79F5) >>> 0;
      var t = s;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function shuffle(arr, seed) {
    var a = arr.slice(), r = rng(seed);
    for (var i = a.length - 1; i > 0; i--) {
      var j = Math.floor(r() * (i + 1));
      var tmp = a[i]; a[i] = a[j]; a[j] = tmp;
    }
    return a;
  }
  function weekday(iso) {
    var d = new Date(iso + 'T00:00:00+09:00');
    if (isNaN(d.getTime())) return '';
    return ['일', '월', '화', '수', '목', '금', '토'][d.getDay()];
  }
  function weekLabel(iso) { return iso ? iso + ' (' + weekday(iso) + ')' : '—'; }

  function toast(msg) {
    var t = $('#toast');
    if (!t) return;
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toast._tm);
    toast._tm = setTimeout(function () { t.classList.remove('show'); }, 2400);
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).then(function () { return true; }).catch(function () { return fallbackCopy(text); });
    }
    return Promise.resolve(fallbackCopy(text));
  }
  function fallbackCopy(text) {
    try {
      var ta = document.createElement('textarea');
      ta.value = text; ta.setAttribute('readonly', '');
      ta.style.position = 'fixed'; ta.style.top = '-1000px'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.select();
      var ok = document.execCommand('copy');
      document.body.removeChild(ta);
      return ok;
    } catch (e) { return false; }
  }

  /* ---------------- data accessors ---------------- */
  function cat() {
    for (var i = 0; i < snap.categories.length; i++) if (snap.categories[i].key === state.cat) return snap.categories[i];
    return snap.categories[0];
  }
  function hasRegional(c) { return !!(c && c.regional && c.regional.leaders && c.regional.leaders.length); }
  function effRegion() { return (state.region === 'jeju' && hasRegional(cat())) ? 'jeju' : 'national'; }
  function quizKey() { return state.cat + '|' + effRegion(); }

  /* ---------------- meta ---------------- */
  function applyMeta() {
    var totalQ = (snap.run && snap.run.questions_completed) || 0;
    $('#topWeek').textContent = weekLabel(snap.week_start);
    $('#headNote').textContent = '수집 ' + String(snap.generated_at || '').slice(0, 10);
    $('#statQuestions').textContent = fmt(totalQ);
    $('#statBrands').textContent = fmt(snap.index.categories_total);
    $('#statRegions').textContent = fmt(snap.index.regions_with_data);
    $('#statWeek').textContent = weekLabel(snap.week_start);
    $('#statMeth').textContent = 'v' + (snap.methodology_version || '—');
    $('#statCollected').textContent = String(snap.generated_at || '').slice(0, 10);
    $('#sourceWeek').textContent = snap.week_start;
    $('#footWeek').textContent = weekLabel(snap.week_start);
    $('#footCollected').textContent = String(snap.generated_at || '').slice(0, 10);
  }

  /* ---------------- selectors ---------------- */
  function renderCatRail() {
    var html = snap.categories.map(function (c) {
      var on = c.key === state.cat;
      var leader = (c.rankings.top[0] || {}).name || '—';
      return '<button type="button" class="cat-chip' + (on ? ' is-on' : '') + '" role="tab" aria-selected="' + on + '" data-cat="' + esc(c.key) + '">' +
        '<span class="cat-emoji" aria-hidden="true">' + esc(c.emoji) + '</span>' +
        '<span class="cat-text"><strong>' + esc(c.label) + '</strong><small>1위 ' + esc(leader) + '</small></span>' +
        '</button>';
    }).join('');
    var rail = $('#catRail');
    rail.innerHTML = html;
    var onEl = $('.cat-chip.is-on', rail);
    if (onEl && onEl.scrollIntoView && window.innerWidth < 720) {
      // 선택된 칩이 보이도록 가로 스크롤만 맞춘다
      try { rail.scrollLeft = Math.max(0, onEl.offsetLeft - 16); } catch (e) {}
    }
  }

  function renderRegionSeg() {
    var c = cat();
    var av = hasRegional(c);
    var r = effRegion();
    var seg = $('#regionSeg');
    seg.innerHTML =
      '<button type="button" class="seg-btn' + (r === 'national' ? ' is-on' : '') + '" data-region="national" aria-pressed="' + (r === 'national') + '">전국 기준 <small>전체 AI 답변</small></button>' +
      '<button type="button" class="seg-btn' + (r === 'jeju' ? ' is-on' : '') + '" data-region="jeju" aria-pressed="' + (r === 'jeju') + '"' + (av ? '' : ' disabled title="이 업종은 제주 지역 측정이 없습니다"') + '>제주 우리 동네 <small>제주특별자치도</small></button>';
    var note = $('#regionNote');
    note.classList.remove('is-warn');
    if (r === 'jeju') {
      note.textContent = '제주특별자치도 지역 질문 기준 최근 4주 집계 · 제주 지역 측정 업종: 카페·한식당·미용실·스터디카페';
    } else if (!av) {
      note.textContent = '이 업종은 제주 지역 측정이 없어 전국 기준으로 보여드려요.';
    } else {
      note.textContent = '이 업종은 제주 지역 질문도 측정됐어요. ‘제주 우리 동네’로 바꿔 우리 동네 1위를 확인해 보세요.';
    }
  }

  function renderTabs() {
    $$('.tab').forEach(function (b) {
      var on = b.getAttribute('data-tab') === state.tab;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    var panel = $('#panel');
    if (panel) panel.setAttribute('aria-labelledby', 'tab-' + state.tab);
  }

  function syncHash() {
    try {
      history.replaceState(null, '', '#cat=' + encodeURIComponent(state.cat) + '&tab=' + state.tab + '&region=' + effRegion());
    } catch (e) {}
  }

  function savePref() { saveJSON(LS_PREF, { cat: state.cat, tab: state.tab, region: effRegion() }); }

  /* ---------------- render orchestration ---------------- */
  function renderAll() {
    renderCatRail();
    renderRegionSeg();
    renderTabs();
    renderPanel();
    syncHash();
  }

  function renderPanel() {
    var panel = $('#panel');
    var c = cat();
    var html = '';
    if (state.tab === 'matrix') html = matrixHTML(c);
    else if (state.tab === 'report') html = reportHTML(c);
    else html = quizHTML(c);
    panel.innerHTML = html;
  }

  function scrollToPanel() {
    var el = $('.tabs-wrap');
    if (!el) return;
    var y = el.getBoundingClientRect().top + window.pageYOffset - 70;
    window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
  }

  /* ======================================================================
     TAB 1 — QUIZ
     ====================================================================== */
  function quizData(c, region) {
    if (region === 'jeju' && hasRegional(c)) {
      var L = c.regional.leaders;
      var opts = L.slice(0, 4);
      return {
        scope: 'jeju',
        question: '「' + c.regional.text + '」에서 AI 6곳이 가장 많이 꼽은 가게는?',
        shortQ: c.regional.text,
        correct: opts[0].name,
        options: opts.map(function (x) { return x.name; }),
        leaders: L.slice(0, 5)
      };
    }
    var T = c.rankings.top;
    var top4 = T.slice(0, 4);
    return {
      scope: 'national',
      question: '「' + c.name + '」에서 AI 6곳이 가장 많이 꼽은 1위는?',
      shortQ: c.name,
      correct: top4[0].name,
      options: top4.map(function (x) { return x.name; }),
      top: T.slice(0, 5)
    };
  }

  function deltaChip(d, prev, hideFlat) {
    if (prev == null) return '<span class="chip-delta new">NEW</span>';
    if (d > 0) return '<span class="chip-delta up">▲' + d + '</span>';
    if (d < 0) return '<span class="chip-delta down">▼' + (-d) + '</span>';
    if (hideFlat) return '';
    return '<span class="chip-delta flat">–</span>';
  }

  function quizHTML(c) {
    var region = effRegion();
    var qd = quizData(c, region);
    var key = quizKey();
    var ans = quizStore.answered[key];
    var round = quizStore.rounds[key] || 0;
    var seed = hashSeed(key + '|' + snap.week_start + '|' + round);
    var order = (ans && ans.order) ? ans.order : shuffle(qd.options, seed);
    var letters = ['A', 'B', 'C', 'D'];

    var scopeLabel = region === 'jeju' ? '제주 우리 동네' : '전국 기준';
    var meta = '<div class="p-meta">' +
      '<span class="pill ink">' + esc(c.emoji + ' ' + c.label) + '</span>' +
      '<span class="pill ' + (region === 'jeju' ? 'clay' : 'forest') + '">' + scopeLabel + '</span>' +
      '<span class="pill">' + esc(snap.week_start) + ' 회차</span>' +
      '<span class="pill">도전 ' + Object.keys(quizStore.answered).length + '문제</span>' +
      '</div>';

    var head = meta +
      '<h2 class="quiz-q" id="quizQuestion">' + esc(qd.question) + '</h2>' +
      '<p class="quiz-hint">AI 6곳 = ChatGPT · Claude · Gemini · 구글 AI 개요 · 네이버 AI 브리핑 · 네이버 AI 탭. ' +
      (region === 'jeju' ? '제주 지역 질문의 최근 4주 응답을 합산했어요.' : '이번 주 한국어 인덱스 순위 1~4위가 보기로 나옵니다.') + '</p>';

    var opts = '<div class="opts" role="group" aria-labelledby="quizQuestion">' + order.map(function (name, i) {
      var cls = 'opt';
      var disabled = !!ans;
      if (ans) {
        if (name === qd.correct) cls += ' is-correct';
        else if (name === ans.chosen) cls += ' is-wrong';
        else cls += ' is-dim';
      }
      return '<button type="button" class="' + cls + '" data-opt="' + esc(name) + '"' + (disabled ? ' disabled' : '') + '>' +
        '<span class="letter" aria-hidden="true">' + letters[i] + '</span><span>' + esc(name) + '</span></button>';
    }).join('') + '</div>';

    var verdict = '';
    if (ans) {
      var chosenRank = order.indexOf(ans.chosen) + 1;
      if (ans.correct) {
        var extra = '';
        if (region === 'jeju') {
          var l1 = qd.leaders[0];
          extra = '<b>' + l1.trials + '회</b> 측정 중 <b>' + l1.mentions + '회</b> 언급(언급률 ' + l1.rate + '%) · 평균 ' + (l1.avg_rank != null ? l1.avg_rank + '위' : '—') + '.';
        } else {
          var t1 = qd.top[0], t2 = qd.top[1];
          extra = 'GenRank 점수 <b>' + one(t1.score) + '점</b>으로 1위' + (t2 ? ' · 2위 ' + esc(t2.name) + josa(t2.name, '과') + ' <b>' + one(t1.score - t2.score) + '점</b> 차.' : '.');
        }
        verdict = '<div class="verdict ok" role="status"><span class="verdict-icon" aria-hidden="true">✓</span><div><strong>정답! AI 6곳이 가장 많이 꼽은 1위는 ‘' + esc(qd.correct) + '’</strong><p>' + extra + '</p></div></div>';
      } else {
        verdict = '<div class="verdict no" role="status"><span class="verdict-icon" aria-hidden="true">✕</span><div><strong>아쉬워요 — 1위는 ‘' + esc(qd.correct) + '’</strong><p>고른 ‘' + esc(ans.chosen) + '’' + josa(ans.chosen, '은') + ' 보기 ' + chosenRank + '번째였어요. 오른쪽 순위표에서 1위와의 차이를 확인해 보세요.</p></div></div>';
      }
    }

    var acc = quizStore.total ? Math.round(quizStore.correct / quizStore.total * 100) : 0;
    var stats = '<div class="quiz-stats" aria-label="내 퀴즈 기록">' +
      '<span class="qstat"><b>' + quizStore.correct + '/' + quizStore.total + '</b> 정답</span>' +
      '<span class="qstat"><b>' + quizStore.streak + '</b> 연속 정답</span>' +
      '<span class="qstat"><b>' + quizStore.best + '</b> 최고 연속</span>' +
      '<span class="qstat"><b>' + acc + '%</b> 정답률</span>' +
      '</div>';

    var actions = '';
    if (ans) {
      actions = '<div class="actions">' +
        '<button type="button" class="btn btn-ink btn-sm" data-share>공유 문구 복사</button>' +
        '<button type="button" class="btn btn-primary btn-sm" data-next>다음 업종 도전 →</button>' +
        '<button type="button" class="btn btn-line btn-sm" data-tab="matrix">온도차 매트릭스 보기</button>' +
        '<button type="button" class="btn btn-line btn-sm" data-retry>다시 풀기</button>' +
        '</div>';
    } else {
      actions = '<div class="actions"><button type="button" class="btn btn-line btn-sm" data-tab="matrix">건너뛰고 온도차 매트릭스 보기</button></div>';
    }

    var left = '<div class="quiz-main">' + head + opts + verdict + stats + actions + '</div>';

    var right;
    if (!ans) {
      right = '<aside class="board" aria-label="정답 공개 전 순위표">' +
        '<div class="board-head"><span class="board-title">이번 주 TOP 5</span><span class="board-sub">' + (region === 'jeju' ? '제주 지역 집계' : '전국 순위') + '</span></div>' +
        '<div class="board-row"><span class="b-rank">?</span><div class="b-main"><span class="b-name" style="filter:blur(5px);opacity:.45">●●●●●●</span></div><span class="b-val">···</span><div class="b-bar"><i style="width:92%"></i></div></div>' +
        '<div class="board-row"><span class="b-rank">?</span><div class="b-main"><span class="b-name" style="filter:blur(5px);opacity:.45">●●●●●●</span></div><span class="b-val">···</span><div class="b-bar"><i style="width:78%"></i></div></div>' +
        '<div class="board-row"><span class="b-rank">?</span><div class="b-main"><span class="b-name" style="filter:blur(5px);opacity:.45">●●●●●●</span></div><span class="b-val">···</span><div class="b-bar"><i style="width:64%"></i></div></div>' +
        '<div class="board-row"><span class="b-rank">?</span><div class="b-main"><span class="b-name" style="filter:blur(5px);opacity:.45">●●●●●●</span></div><span class="b-val">···</span><div class="b-bar"><i style="width:55%"></i></div></div>' +
        '<div class="board-row"><span class="b-rank">?</span><div class="b-main"><span class="b-name" style="filter:blur(5px);opacity:.45">●●●●●●</span></div><span class="b-val">···</span><div class="b-bar"><i style="width:41%"></i></div></div>' +
        '<p class="footnote">정답을 고르면 이번 주 TOP 5와 지난주 대비 순위 변동(전국)이 열립니다.</p>' +
        '</aside>';
    } else if (region === 'jeju') {
      var L = qd.leaders;
      var maxM = Math.max.apply(null, L.map(function (x) { return x.mentions; }));
      right = '<aside class="board" aria-label="제주 지역 TOP 5">' +
        '<div class="board-head"><span class="board-title">제주 지역 TOP 5</span><span class="board-sub">' + esc(c.regional.text) + '</span></div>' +
        L.map(function (l, i) {
          return '<div class="board-row' + (i === 0 ? ' top' : '') + '"><span class="b-rank">' + (i + 1) + '</span>' +
            '<div class="b-main"><span class="b-name">' + esc(l.name) + '</span></div>' +
            '<span class="b-val">' + l.mentions + '/' + l.trials + '회 · ' + l.rate + '%</span>' +
            '<div class="b-bar"><i style="width:' + (maxM ? Math.max(6, Math.round(l.mentions / maxM * 100)) : 0) + '%"></i></div></div>';
        }).join('') +
        '<p class="footnote">GenRank 지역 질문 <code>' + esc(c.regional.slug) + '</code>의 최근 4주 셀(모델 6곳 × 4주)을 합산한 자체 집계입니다. 평균 순위는 언급된 답변 기준.</p>' +
        '</aside>';
    } else {
      var top = qd.top;
      var maxS = top[0].score || 1;
      right = '<aside class="board" aria-label="전국 TOP 5">' +
        '<div class="board-head"><span class="board-title">이번 주 TOP 5</span><span class="board-sub">' + esc(c.rankings.week_start) + ' 회차 · 전체 ' + fmt(c.rankings.total) + '개</span></div>' +
        top.map(function (t, i) {
          return '<div class="board-row' + (i === 0 ? ' top' : '') + '"><span class="b-rank">' + t.rank + '</span>' +
            '<div class="b-main"><span class="b-name">' + esc(t.name) + '</span>' + deltaChip(t.delta, t.previous_rank) + '</div>' +
            '<span class="b-val">' + one(t.score) + '점</span>' +
            '<div class="b-bar"><i style="width:' + Math.max(6, Math.round(t.score / maxS * 100)) + '%"></i></div></div>';
        }).join('') +
        '<p class="footnote">GenRank 점수는 AI 6곳의 언급을 가중 합산한 값입니다. ▲▼는 직전 회차(' + esc(c.rankings.previous_week) + ') 대비 순위 변동.</p>' +
        '</aside>';
    }

    var foot = '<p class="footnote">수치 출처: <b>GenRank.com</b> (API v2 · ' + esc(snap.week_start) + ' 회차 · 방법론 v' + esc(snap.methodology_version) + ')' + (region === 'jeju' ? ' · 제주 지역은 지역 질문 셀을 자체 합산' : '') + '.</p>';

    return '<div class="quiz-layout">' + left + right + '</div>' + foot;
  }

  function answerQuiz(name) {
    var c = cat();
    var qd = quizData(c, effRegion());
    var key = quizKey();
    if (quizStore.answered[key]) return;
    if (qd.options.indexOf(name) === -1) return;
    var round = quizStore.rounds[key] || 0;
    var seed = hashSeed(key + '|' + snap.week_start + '|' + round);
    var order = shuffle(qd.options, seed);
    var ok = name === qd.correct;
    quizStore.answered[key] = { chosen: name, correct: ok, order: order, at: Date.now() };
    quizStore.total += 1;
    if (ok) { quizStore.correct += 1; quizStore.streak += 1; quizStore.best = Math.max(quizStore.best || 0, quizStore.streak); }
    else { quizStore.streak = 0; }
    saveJSON(LS_QUIZ, quizStore);
    renderPanel();
    if (ok) toast('정답! 연속 ' + quizStore.streak + '문제 🔥');
    else toast('아쉬워요. 정답은 ‘' + qd.correct + '’');
  }

  function retryQuiz() {
    var key = quizKey();
    quizStore.rounds[key] = (quizStore.rounds[key] || 0) + 1;
    delete quizStore.answered[key];
    saveJSON(LS_QUIZ, quizStore);
    renderPanel();
  }

  function shareQuiz() {
    var c = cat();
    var region = effRegion();
    var qd = quizData(c, region);
    var ans = quizStore.answered[quizKey()];
    var lines = [];
    lines.push('🎯 AI 사장님 레이더 — ' + c.label + (region === 'jeju' ? ' (제주)' : ''));
    lines.push('Q. ' + (region === 'jeju' ? qd.question : qd.shortQ + '에서 AI 6곳이 가장 많이 꼽은 1위는?'));
    if (ans) lines.push((ans.correct ? '정답 ✅ ' : '아쉽게 땡 ❌ 정답은 ') + '“' + qd.correct + '”');
    lines.push('내 기록: ' + quizStore.correct + '/' + quizStore.total + ' 정답 · 연속 ' + quizStore.streak + ' · 최고 ' + quizStore.best);
    if (region === 'national' && hasRegional(c)) lines.push('제주 우리 동네 1위: ' + c.regional.leaders[0].name);
    if (region === 'jeju') lines.push('전국 1위: ' + c.rankings.top[0].name);
    lines.push('👉 너도 맞혀보기: ' + location.href.split('#')[0] + '#cat=' + c.key + '&tab=quiz&region=' + region);
    lines.push('데이터 출처: GenRank.com (' + snap.week_start + ' 회차)');
    copyText(lines.join('\n')).then(function (ok) {
      toast(ok ? '공유 문구를 복사했어요. 붙여넣기 해 보세요!' : '공유 문구를 복사하지 못했어요.');
    });
  }

  function nextCategory() {
    var idx = 0;
    snap.categories.forEach(function (c, i) { if (c.key === state.cat) idx = i; });
    var next = snap.categories[(idx + 1) % snap.categories.length];
    state.cat = next.key;
    if (state.region === 'jeju' && !hasRegional(next)) {
      state.region = 'national';
      toast('‘' + next.label + '’' + josa(next.label, '은') + ' 제주 지역 측정이 없어 전국 기준으로 전환했어요.');
    }
    savePref();
    renderAll();
    scrollToPanel();
  }

  /* ======================================================================
     TAB 2 — MATRIX
     ====================================================================== */
  function heatStyle(p, max) {
    if (!p) return '';
    var ratio = max ? Math.pow(p / max, 0.82) : 0;
    var alpha = (0.08 + 0.85 * ratio).toFixed(2);
    var color = ratio > 0.56 ? '#F6F5F1' : '#111214';
    return 'background:rgba(29,59,50,' + alpha + ');color:' + color + ';';
  }

  function matrixModel(c) {
    var region = effRegion();
    if (region === 'jeju') {
      var reg = c.regional;
      var surfaces = c.matrix.surfaces.map(function (s) { return { model_id: s.model_id, alias: s.alias, weight: s.weight }; });
      var rows = reg.leaders.map(function (l, i) {
        var cells = surfaces.map(function (s) {
          var idx = -1;
          reg.models.forEach(function (m, j) { if (m.model_id === s.model_id) idx = j; });
          var mentions = idx >= 0 ? (l.by_model[idx] || 0) : 0;
          var trials = idx >= 0 ? (l.by_model_trials[idx] || 0) : 0;
          return { alias: s.alias, mentions: mentions, trials: trials, pct: pct(mentions, trials) };
        });
        return { rank: i + 1, name: l.name, cells: cells, mentions: l.mentions, trials: l.trials, rate: l.rate, avg_rank: l.avg_rank };
      });
      return { region: 'jeju', surfaces: surfaces, rows: rows };
    }
    var m = c.matrix;
    var surfaces2 = m.surfaces.map(function (s) { return { model_id: s.model_id, alias: s.alias, weight: s.weight }; });
    var rows2 = m.rows.map(function (r) {
      return {
        rank: r.rank, name: r.name,
        cells: r.cells.map(function (x) { return { alias: x.alias, mentions: x.mentions, trials: x.trials, pct: x.pct }; }),
        mentions: r.total_mentions, trials: r.total_trials
      };
    });
    return { region: 'national', surfaces: surfaces2, rows: rows2, window: m.window };
  }

  function surfaceLeaders(c, mm) {
    // 각 AI(표면)가 가장 많이 언급한 가게
    if (mm.region === 'jeju') {
      return mm.surfaces.map(function (s) {
        var pm = (c.regional.per_model || []).filter(function (p) { return p.model_id === s.model_id; })[0];
        var top = pm && pm.leaders && pm.leaders.length ? pm.leaders[0] : null;
        var trials = 0;
        if (top && mm.rows.length) {
          var idx = 0; c.regional.models.forEach(function (m, j) { if (m.model_id === s.model_id) idx = j; });
          trials = (c.regional.leaders[0].by_model_trials || [])[idx] || 0;
        }
        return { model_id: s.model_id, alias: s.alias, weight: s.weight, name: top ? top.name : '—', mentions: top ? top.mentions : 0, trials: trials, pct: top ? pct(top.mentions, trials) : 0 };
      });
    }
    return mm.surfaces.map(function (s, si) {
      var best = null;
      mm.rows.forEach(function (r) {
        var cell = r.cells[si];
        if (!best || cell.mentions > best.mentions) best = { name: r.name, mentions: cell.mentions, trials: cell.trials, pct: cell.pct };
      });
      return { model_id: s.model_id, alias: s.alias, weight: s.weight, name: best ? best.name : '—', mentions: best ? best.mentions : 0, trials: best ? best.trials : 0, pct: best ? best.pct : 0 };
    });
  }

  function matrixHTML(c) {
    var mm = matrixModel(c);
    var region = mm.region;
    var maxPct = 0;
    mm.rows.forEach(function (r) { r.cells.forEach(function (x) { if ((x.pct || 0) > maxPct) maxPct = x.pct; }); });

    var sl = surfaceLeaders(c, mm);
    var names = sl.map(function (x) { return x.name; });
    var counts = {};
    names.forEach(function (n) { counts[n] = (counts[n] || 0) + 1; });
    var rankedNames = Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a]; });
    var topName = rankedNames[0];
    var insight = '';
    if (rankedNames.length === 1) {
      var firstRow = mm.rows[0];
      var valid = mm.rows[0] ? mm.rows[0].cells.filter(function (x) { return x.pct != null; }) : [];
      var hi = valid.slice().sort(function (a, b) { return b.pct - a.pct; })[0];
      var lo = valid.slice().sort(function (a, b) { return a.pct - b.pct; })[0];
      insight = 'AI 6곳 모두 <b>' + esc(topName) + '</b>' + josa(topName, '를') + ' 가장 많이 꼽았습니다. 다만 언급률은 <b>' + esc(hi.alias) + ' ' + hi.pct + '%</b> vs <b>' + esc(lo.alias) + ' ' + lo.pct + '%</b>로 갈립니다.';
    } else {
      var others = sl.filter(function (x) { return x.name !== topName && x.name !== '—'; });
      var otherTxt = others.map(function (x) {
        return '<b>' + esc(x.alias) + '</b>' + josa(x.alias, '은') + ' ‘' + esc(x.name) + '’';
      }).join(', ');
      var lastOther = others.length ? others[others.length - 1] : null;
      insight = 'AI 6곳 중 <b>' + counts[topName] + '곳</b>은 <b>' + esc(topName) + '</b>' + josa(topName, '을') + ' 1순위로 꼽았지만, ' + otherTxt + (lastOther ? josa(lastOther.name, '을') : '') + ' 먼저 말했습니다. 같은 손님도 어느 AI에게 묻느냐에 따라 다른 가게를 추천받습니다.';
    }

    var scopePill = region === 'jeju' ? '<span class="pill clay">제주 우리 동네</span>' : '<span class="pill forest">전국 기준</span>';
    var titleTxt = region === 'jeju' ? '제주에서 AI 6곳은 누굴 먼저 말할까' : '같은 업종, AI 6곳이 각각 누굴 먼저 말할까';
    var descTxt = region === 'jeju'
      ? '제주 지역 질문 <b>「' + esc(c.regional.text) + '」</b>의 최근 4주 응답에서, 각 AI가 그 가게를 언급한 비율입니다. 칸 숫자 = 언급률, 작은 숫자 = 해당 AI의 언급 횟수/측정 횟수.'
      : '최근 4주(' + esc(mm.window.from_week) + ' ~ ' + esc(mm.window.to_week) + ') 동안 각 AI가 이 업종 질문에 답한 횟수 중, 그 가게를 실제로 언급한 비율입니다. 칸 숫자 = 언급률, 작은 숫자 = 언급/측정 횟수.';

    var head = '<div class="p-meta">' + '<span class="pill ink">' + esc(c.emoji + ' ' + c.label) + '</span>' + scopePill +
      '<span class="pill">' + esc(snap.week_start) + ' 회차</span>' +
      '<span class="pill">' + (region === 'jeju' ? '4주 · 6개 AI' : '4주 창 · 측정 ' + Math.max.apply(null, mm.rows.map(function (r) { return r.cells[0] ? r.cells[0].trials : 0; })) + '회') + '</span></div>' +
      '<h2 class="p-title">' + titleTxt + '</h2>' +
      '<p class="p-desc">' + descTxt + '</p>' +
      '<div class="insight">' + insight + '</div>';

    var tableHead = '<thead><tr><th class="rowh" scope="col">' + (region === 'jeju' ? '제주 추천 순위' : '브랜드 · 순위') + '</th>' +
      mm.surfaces.map(function (s) {
        return '<th scope="col">' + esc(s.alias) + '<small>가중치 ' + s.weight + '%</small></th>';
      }).join('') + '</tr></thead>';

    var tableBody = '<tbody>' + mm.rows.map(function (r, ri) {
      var rankHtml = region === 'jeju' ? (ri + 1) : r.rank;
      var extra = '';
      if (region !== 'jeju') {
        var src = c.rankings.top.filter(function (t) { return t.rank === r.rank; })[0];
        if (src) extra = deltaChip(src.delta, src.previous_rank, true);
      }
      return '<tr><th class="rowh" scope="row"><div class="rh"><span class="rh-rank">' + rankHtml + '</span><div class="rh-body"><span class="rh-name">' + esc(r.name) + '</span>' + extra + '</div></div></th>' +
        r.cells.map(function (x) {
          var p = x.pct == null ? 0 : x.pct;
          var style = p > 0 ? heatStyle(p, maxPct) : '';
          return '<td class="cell' + (p > 0 ? '' : ' is-zero') + '"' + (style ? ' style="' + style + '"' : '') + ' title="' + esc(x.alias + ': ' + x.trials + '회 중 ' + x.mentions + '회 언급') + '">' +
            '<b>' + (p > 0 ? (Math.round(p) + '%') : '0%') + '</b><small>' + x.mentions + '/' + x.trials + '</small></td>';
        }).join('') + '</tr>';
    }).join('') + '</tbody>';

    var table = '<div class="matrix-wrap" tabindex="0" role="region" aria-label="AI 6곳 언급률 매트릭스 (좌우로 스크롤)"><table class="matrix">' + tableHead + tableBody + '</table></div>' +
      '<div class="legend"><span>언급률 낮음</span><span class="legend-bar" aria-hidden="true"></span><span>높음 · 이 표 최대 ' + Math.round(maxPct) + '%</span><span class="scroll-hint">← 좌우로 밀어 AI 6곳 보기 →</span><span>· ' + (region === 'jeju' ? '모델별 4주 언급 횟수 기준' : '4주 누적 측정 기준') + ' · 출처: GenRank.com</span></div>';

    // AI별 1위 카드
    var maxP = Math.max.apply(null, sl.map(function (x) { return x.pct || 0; })) || 1;
    var strip = '<div class="sub-rule"><h3 class="h3">AI 6곳이 각각 가장 많이 꼽은 가게</h3><small>' + (region === 'jeju' ? '제주 지역 질문' : '전국') + ' · 최근 4주 · 가중치 순</small></div>' +
      '<div class="ai-top-strip">' + sl.map(function (x) {
        return '<div class="ai-card"><div class="ai-name">' + esc(x.alias) + '<span>가중치 ' + x.weight + '%</span></div>' +
          '<strong>' + esc(x.name) + '</strong>' +
          '<small>' + x.trials + '회 중 ' + x.mentions + '회 언급 · ' + x.pct + '%</small>' +
          '<div class="ai-weight"><i style="width:' + Math.round((x.pct || 0) / maxP * 100) + '%"></i></div></div>';
      }).join('') + '</div>';

    // 온도차 카드
    var gaps = '';
    if (mm.rows[0]) {
      var cells = mm.rows[0].cells.filter(function (x) { return x.pct != null; });
      if (cells.length) {
        var hi2 = cells.slice().sort(function (a, b) { return b.pct - a.pct; })[0];
        var lo2 = cells.slice().sort(function (a, b) { return a.pct - b.pct; })[0];
        var ratio = lo2.pct > 0 ? (hi2.pct / lo2.pct) : null;
        gaps += '<div class="gap-card"><small>가장 큰 온도차</small><strong>' + esc(mm.rows[0].name) + '</strong><p>' +
          esc(hi2.alias) + ' ' + hi2.pct + '% vs ' + esc(lo2.alias) + ' ' + lo2.pct + '%' + (ratio ? ' — 약 ' + one(ratio) + '배 차이' : ' — 한쪽은 거의 언급하지 않음') + '.</p></div>';
      }
    }
    if (region !== 'jeju') {
      var movers = c.rankings.top.filter(function (t) { return t.delta && t.delta > 0; }).sort(function (a, b) { return b.delta - a.delta; });
      if (movers.length) {
        var mv = movers[0];
        gaps += '<div class="gap-card"><small>이번 주 최고 상승</small><strong>' + esc(mv.name) + ' ▲' + mv.delta + '</strong><p>' + mv.previous_rank + '위 → ' + mv.rank + '위 (' + esc(c.rankings.week_start) + ' 회차). AI 답변 변화가 순위에 바로 반영됩니다.</p></div>';
      } else {
        gaps += '<div class="gap-card"><small>이번 주 순위 변동</small><strong>TOP 10 변동 없음</strong><p>' + esc(c.rankings.week_start) + ' 회차는 상위 10개 브랜드 순위가 직전 주와 같았습니다.</p></div>';
      }
      var news = c.rankings.top.filter(function (t) { return t.previous_rank == null; });
      if (news.length) {
        gaps += '<div class="gap-card"><small>새로 진입</small><strong>' + esc(news[0].name) + '</strong><p>이번 회차에 TOP 10에 새로 이름을 올렸습니다(' + news[0].rank + '위, ' + one(news[0].score) + '점).</p></div>';
      }
    }
    var gapHtml = gaps ? '<div class="gap-grid">' + gaps + '</div>' : '';

    var foot = '<p class="footnote">출처: <b>GenRank.com</b> — ' + (region === 'jeju'
      ? '지역 질문 결과(셀 집계) · 언급률 = 4주 언급 횟수 ÷ 측정 횟수. 전국 순위·인용 통계는 전국 인덱스 기준입니다.'
      : '카테고리 매트릭스 API(언급 수/측정 수, 최근 4주) · 가중치는 GenRank 가중치(%)를 그대로 표기.') + '</p>';

    return head + table + strip + gapHtml + foot;
  }

  /* ======================================================================
     TAB 3 — REPORT
     ====================================================================== */
  function prescription(c) {
    var items = [];
    var doms = c.citations.domains || [];
    var d = function (name) { return doms.filter(function (x) { return x.domain === name; })[0]; };
    var types = c.citations.types || [];
    var t = function (k) { return (types.filter(function (x) { return x.type === k; })[0] || {}).responses || 0; };
    var portalType = t('portal'), otherType = t('other'), directoryType = t('directory'), socialType = t('social');
    var region = effRegion();

    // 1. 포털·블로그
    var blog = d('blog.naver.com');
    items.push({
      id: 'portal',
      title: '네이버 블로그·포털에 ‘우리 가게 소개 글’을 꾸준히 남겨라',
      why: (blog
        ? '이번 주 이 업종 답변에서 <b>blog.naver.com</b>이 ' + blog.responses + '개 답변에 인용돼 최상위 출처였어요.'
        : 'AI는 포털·블로그 글을 자주 근거로 삼습니다.') +
        (portalType ? ' 포털·블로그 유형 전체로는 ' + portalType + '개 답변에 인용됐습니다.' : ''),
      todo: [
        '‘지역명 + 업종 + 상황’ 키워드로 우리 가게 소개 글을 월 2회 이상 작성',
        '첫 문단에 상호·주소·대표 메뉴·가격을 글자로 또렷하게 적기 (사진만 넣지 않기)',
        '영업시간·주차·예약 방법을 표로 정리해 올리기'
      ]
    });

    // 2. 공식 홈페이지
    var topNames = doms.slice(0, 3).map(function (x) { return x.domain; }).join(', ');
    items.push({
      id: 'official',
      title: '공식 홈페이지에 ‘AI가 읽을 수 있는 사실 정보’를 한 장으로 정리해라',
      why: (otherType ? '유형별로는 ‘기타 사이트’가 ' + otherType + '개 답변에 인용돼 가장 많았고, 여기에 브랜드 공식 홈페이지·업종 정보 사이트가 포함됩니다. ' : '') +
        (topNames ? '인용 상위 도메인은 ' + topNames + ' 등이에요.' : ''),
      todo: [
        '메뉴·가격표·영업시간·주차·위치를 이미지 대신 텍스트(표)로 명시',
        '자주 묻는 질문(FAQ) 5개를 Q&A 문장으로 작성',
        '상호·업종·지역명을 페이지 제목과 소개 첫 줄에 넣기'
      ]
    });

    // 3. 목록·디렉터리
    var listNames = doms.slice(1, 4).map(function (x) { return x.domain; }).join(', ');
    items.push({
      id: 'list',
      title: 'AI가 인용하는 ‘목록·지도·리뷰’에 우리 가게를 올려라',
      why: (directoryType ? '디렉터리·지도 유형 출처가 ' + directoryType + '개 답변에 인용됐고, SNS·영상 유형은 ' + socialType + '개 답변이었습니다. ' : '') +
        (listNames ? listNames + ' 같은 페이지도 근거로 쓰였어요.' : ''),
      todo: [
        '네이버 플레이스·지도 정보(카테고리·영업시간·사진·예약)를 최신 상태로 정비',
        '지역 ‘베스트 리스트’ 기사·커뮤니티 추천 글에 자연스럽게 등장할 소재 만들기',
        '인스타그램·유튜브·지역 커뮤니티에 상호와 동네 이름을 함께 노출'
      ]
    });

    // 4. 동네
    if (hasRegional(c)) {
      var r = c.regional, l1 = r.leaders[0];
      items.push({
        id: 'local',
        title: '제주 지역 질문을 겨냥해 동네 이름을 콘텐츠에 심어라',
        why: '제주 지역 질문 <b>「' + esc(r.text) + '」</b>에서 AI는 최근 4주 동안 ' + r.total_entities + '곳을 언급했지만, 1위 ‘' + esc(l1.name) + '’의 언급률도 <b>' + l1.rate + '%</b>였어요. 과반이 비어 있다는 뜻이라 기회가 큽니다.',
        todo: [
          '글 제목과 첫 줄에 ‘제주’ 또는 가까운 동네 이름을 반드시 넣기',
          '‘제주 ' + c.label + ' 추천’ 같은 지역 질문에 답하는 소개 페이지 만들기',
          '지역 축제·계절 상품과 우리 가게를 묶은 글 쓰기'
        ]
      });
    } else {
      items.push({
        id: 'local',
        title: '동네 이름을 붙인 질문을 겨냥해 지역 페이지를 만들어라',
        why: 'AI는 질문에 지역명이 없으면 “어느 지역에서 찾으세요?”라고 되묻거나 전국 브랜드만 나열하곤 합니다. (이 업종은 제주 지역 측정 데이터가 없어요.)',
        todo: [
          '상호·주소와 함께 ‘동네 이름 + 업종’ 키워드 페이지 만들기',
          '지역 질문에 답하는 짧은 FAQ 글 올리기'
        ]
      });
    }

    // 5. 지역 되묻기
    var askModels = c.feature ? c.feature.answers.filter(function (a) { return a.asks_region; }) : [];
    if (askModels.length) {
      items.push({
        id: 'region-word',
        title: 'AI가 “어느 지역?”이라고 되물을 때 답할 근거를 미리 깔아라',
        why: '실제 질문 <b>「' + esc(c.feature.text) + '」</b>에 <b>' + askModels.map(function (a) { return esc(a.alias); }).join(', ') + '</b>가 “어느 지역에서 찾으세요?”라고 되물었습니다. 지역명이 없으면 AI는 추천을 미룹니다.',
        todo: [
          '모든 소개 글·프로필 첫 줄에 ‘제주 ○○동’처럼 지역명 명시',
          '홈페이지 제목·소개 문구에 지역명과 상호를 함께 쓰기',
          '리뷰 답글에도 지역명·상호를 자연스럽게 반복'
        ]
      });
    }

    // 6. 질문 문장
    var qs = c.questions.list || [];
    var otherQ = qs.filter(function (q) { return q.slug !== c.questions.feature_slug && (q.intent === 'transactional' || q.intent === 'compare' || q.intent === 'choose'); })[0] ||
      qs.filter(function (q) { return q.slug !== c.questions.feature_slug; })[0];
    if (otherQ) {
      items.push({
        id: 'question',
        title: '‘' + otherQ.text + '’ — 손님이 AI에 묻는 문장을 그대로 페이지 제목으로 써라',
        why: 'AI에게 실제로 던지는 질문이 이 업종에서 ‘' + esc(c.name) + '’ 카테고리에만 ' + c.category_questions + '개 측정됐어요. 질문과 같은 문장을 제목·소제목으로 쓰면 인용될 확률이 높아집니다.',
        todo: [
          '‘' + otherQ.text + '’ 문장을 소제목으로 한 답변 글·FAQ 작성',
          '가격·주차·예약·대기시간을 숫자로 명확히 적기'
        ]
      });
    }

    return items.slice(0, 6);
  }

  function reportHTML(c) {
    var region = effRegion();
    var cit = c.citations;
    var answers = cit.answers || [];
    var doms = cit.domains || [];
    var types = cit.types || [];

    var sumAnswers = 0, sumCited = 0;
    answers.forEach(function (a) { sumAnswers += a.answers || 0; sumCited += a.cited_answers || 0; });
    var citeRate = pct(sumCited, sumAnswers);
    var maxResp = doms.length ? Math.max.apply(null, doms.map(function (d) { return d.responses || 0; })) : 1;

    var head = '<div class="p-meta">' +
      '<span class="pill ink">' + esc(c.emoji + ' ' + c.label) + '</span>' +
      '<span class="pill forest">인용 출처 · 전국 기준</span>' +
      '<span class="pill">' + esc(cit.week_start || snap.week_start) + ' 회차</span>' +
      '<span class="pill">' + esc(snap.methodology_version ? '방법론 v' + snap.methodology_version : '') + '</span></div>' +
      '<h2 class="p-title">AI는 어떤 출처를 보고 우리 가게를 추천할까</h2>' +
      '<p class="p-desc">GenRank가 이 업종 질문의 AI 답변에서 실제로 인용된 출처를 모았습니다. <b>손님이 묻기 전에 AI가 읽을 글</b>을 어디에 둬야 하는지, 그리고 오늘 바로 할 일을 처방전으로 정리했습니다.</p>';

    // 출처 도메인
    var domHtml = doms.map(function (d, i) {
      var w = Math.max(4, Math.round((d.responses || 0) / (maxResp || 1) * 100));
      var urls = (d.urls || []).filter(function (u) { return u.url && /^https?:\/\//.test(u.url); }).map(function (u) {
        var label = (u.title && u.title.trim()) ? u.title : u.url;
        if (label.length > 64) label = label.slice(0, 62) + '…';
        return '<a href="' + esc(u.url) + '" target="_blank" rel="noopener noreferrer">' + esc(label) + ' <span aria-hidden="true">↗</span></a>';
      }).join('');
      return '<div class="dom-row">' +
        '<div class="dom-head"><span class="dom-rank">' + (i + 1 < 10 ? '0' : '') + (i + 1) + '</span>' +
        '<strong class="dom-name">' + esc(d.domain) + '</strong>' +
        '<span class="type-chip">' + esc(TYPE_KO[d.type] || d.type || '기타') + '</span>' +
        '<span class="dom-count">' + d.responses + '개 답변 · ' + d.models + '/6 AI</span></div>' +
        '<div class="dom-bar"><i style="width:' + w + '%"></i></div>' +
        (urls ? '<div class="dom-urls">' + urls + '</div>' : '') +
        '</div>';
    }).join('');

    // 유형
    var typeTotal = types.reduce(function (s, x) { return s + (x.responses || 0); }, 0) || 1;
    var typeBar = types.map(function (x) {
      return '<i style="width:' + Math.max(2, (x.responses / typeTotal * 100)) + '%;background:' + (TYPE_COLOR[x.type] || '#CFCBBE') + '" title="' + esc((TYPE_KO[x.type] || x.type) + ' ' + x.responses) + '"></i>';
    }).join('');
    var typeLegend = types.map(function (x) {
      return '<li><span class="dot" style="background:' + (TYPE_COLOR[x.type] || '#CFCBBE') + '"></span>' + esc(TYPE_KO[x.type] || x.type) + ' <b>' + x.responses + '개 답변</b> <small>' + Math.round(x.responses / typeTotal * 100) + '%</small></li>';
    }).join('');

    var answerRows = answers.map(function (a) {
      var p = pct(a.cited_answers, a.answers);
      return '<div class="cite-row"><div class="cite-top"><span class="cite-alias">' + esc(a.alias) + '</span><span class="cite-pct">' + a.cited_answers + '/' + a.answers + ' 답변 · ' + p + '%</span></div><div class="cite-bar"><i style="width:' + p + '%"></i></div></div>';
    }).join('');

    var side = '<div class="side-box"><h3>이 업종 AI 답변의 출처 인용률</h3>' +
      '<div class="rate-big"><strong>' + citeRate + '%</strong><span>' + sumCited + '/' + sumAnswers + ' 답변</span></div>' +
      '<p>AI 답변 ' + sumAnswers + '개 중 ' + sumCited + '개가 출처를 달았습니다. 출처가 없는 답변은 ' + (sumAnswers - sumCited) + '개.</p>' +
      '<div class="cite-list">' + answerRows + '</div></div>' +
      '<div class="side-box"><h3>출처 유형별 비중</h3>' +
      '<div class="type-bar" aria-hidden="true">' + typeBar + '</div>' +
      '<ul class="type-legend">' + typeLegend + '</ul>' +
      '<p style="margin-top:10px;font-size:11.5px;color:var(--muted)">‘기타 사이트’에는 브랜드 공식 홈페이지와 업종 정보 사이트가 주로 잡힙니다.</p></div>';

    var citeBlock = '<div class="sub-rule"><h3 class="h3">AI가 실제로 인용한 출처 TOP ' + doms.length + '</h3><small>' + esc(cit.week_start || snap.week_start) + ' 회차 · 전국 기준 · 도메인별 답변 수</small></div>' +
      '<div class="r-top"><div class="dom-list">' + (domHtml || '<p class="footnote">이번 주 인용 데이터가 없습니다.</p>') + '</div>' + side + '</div>';

    // 처방전
    var rx = prescription(c);
    var checks = checkStore[c.key] || {};
    var doneCount = rx.filter(function (it) { return !!checks[it.id]; }).length;
    var donePct = Math.round(doneCount / rx.length * 100);
    var rxList = rx.map(function (it, i) {
      var done = !!checks[it.id];
      return '<div class="rx-item' + (done ? ' done' : '') + '">' +
        '<button type="button" class="rx-check" role="checkbox" aria-checked="' + done + '" aria-label="' + esc(it.title + ' 완료 체크') + '" data-rx="' + esc(it.id) + '">✓</button>' +
        '<div class="rx-body"><p class="rx-title">' + (i + 1) + '. ' + esc(it.title) + '</p>' +
        '<p class="rx-why">' + it.why + '</p>' +
        '<ul class="rx-todo">' + it.todo.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul></div></div>';
    }).join('');
    var rxBlock = '<div class="sub-rule"><div class="rx-head" style="width:100%"><h3 class="h3">사장님 처방전 — 이번 주 데이터로 뽑은 ' + rx.length + '가지</h3>' +
      '<div class="rx-progress"><span class="bar"><i style="width:' + donePct + '%"></i></span><span><b>' + doneCount + '/' + rx.length + '</b> 완료</span><button type="button" class="btn btn-line btn-sm" data-copy-rx>처방전 복사</button></div></div></div>' +
      '<div class="rx-list">' + rxList + '</div>';

    // 실제 AI 답변
    var feat = c.feature;
    var ansBlock = '';
    if (feat) {
      ansBlock = '<div class="sub-rule"><h3 class="h3">AI 6곳은 실제로 이렇게 답했습니다</h3><small>GenRank 질문 결과 · ' + esc(feat.week_start || snap.week_start) + ' 회차 · ' + esc(feat.slug) + '</small></div>' +
        '<div class="ans-q"><span class="q-label">실제 질문</span><strong>「' + esc(feat.text) + '」</strong></div>' +
        '<div class="ans-grid">' + feat.answers.map(function (a) {
          var long = (a.excerpt || '').length > 170;
          var ents = (a.entities || []);
          var entTags = ents.slice(0, 4).map(function (n) { return '<span class="tag">' + esc(n) + '</span>'; }).join('') + (ents.length > 4 ? '<span class="tag more">+' + (ents.length - 4) + '</span>' : '');
          var domTags = (a.domains || []).map(function (dm) { return '<span class="tag domain">' + esc(dm) + '</span>'; }).join('');
          return '<article class="ans-card"><div class="ans-head"><span class="ans-alias">' + esc(a.alias) + '</span><span class="ans-model">' + esc(a.name || '') + '</span>' +
            (a.asks_region ? '<span class="badge-ask">지역을 되묻는 답변</span>' : '') + '</div>' +
            '<p class="ans-excerpt' + (long ? ' is-clamped' : '') + '">' + esc(a.excerpt) + '</p>' +
            (long ? '<button type="button" class="ans-more" data-expand>펼치기 ▾</button>' : '') +
            (ents.length ? '<div class="ans-tags"><span class="tag-label">꼽은 곳</span>' + entTags + '</div>' : (a.asks_region ? '<div class="ans-tags"><span class="tag-label">꼽은 곳</span><span class="tag more">지역을 되묻느라 특정 가게를 꼽지 않음</span></div>' : '')) +
            (domTags ? '<div class="ans-tags"><span class="tag-label">인용</span>' + domTags + '</div>' : '') +
            '</article>';
        }).join('') + '</div>' +
        '<p class="footnote">답변 원문은 GenRank <code>/questions/{slug}/results</code> 응답을 780자 이내로 요약한 것입니다. ‘지역을 되묻는 답변’은 지역명 없이 질문하면 AI가 “어느 지역에서 찾으세요?”라고 답한 경우예요.</p>';
    }

    // 제주 지역 답변
    var regBlock = '';
    if (hasRegional(c) && c.regional.answers && c.regional.answers.length) {
      regBlock = '<div class="reg-block"><div class="reg-head"><h4>우리 동네(제주) 질문엔 AI가 이렇게 답했습니다</h4><small>「' + esc(c.regional.text) + '」 · 지역 응답 6개 · ' + esc(c.regional.week_start || snap.week_start) + '</small></div>' +
        '<div class="ans-grid reg">' + c.regional.answers.map(function (a) {
          return '<article class="ans-card"><div class="ans-head"><span class="ans-alias">' + esc(a.alias) + '</span></div><p class="ans-excerpt">' + esc(a.excerpt) + '</p></article>';
        }).join('') + '</div>' +
        '<p class="footnote">제주 지역 질문은 GenRank 지역 인덱스의 셀(모델별 4주 언급)을 집계했습니다. 제주에서 가장 많이 언급된 가게는 <b>' + esc(c.regional.leaders[0].name) + '</b> (' + c.regional.leaders[0].mentions + '/' + c.regional.leaders[0].trials + '회 · ' + c.regional.leaders[0].rate + '%) — 온도차 매트릭스에서 자세히 비교하세요.</p></div>';
    }

    var foot = '<p class="footnote">출처: <b>GenRank.com</b> (API v2 · ' + esc(snap.week_start) + ' 회차 · 방법론 v' + esc(snap.methodology_version) + ') · 인용 출처 통계는 전국 인덱스 기준이며 지역별 인용은 API에서 제공하지 않습니다.</p>';

    return head + citeBlock + rxBlock + ansBlock + regBlock + foot;
  }

  function toggleCheck(id) {
    var c = cat();
    if (!checkStore[c.key]) checkStore[c.key] = {};
    if (checkStore[c.key][id]) delete checkStore[c.key][id];
    else checkStore[c.key][id] = true;
    saveJSON(LS_CHECK, checkStore);
    renderPanel();
  }

  function copyPrescription() {
    var c = cat();
    var rx = prescription(c);
    var lines = ['📋 사장님 처방전 — ' + c.label + ' (' + snap.week_start + ' 회차 · 출처: GenRank.com)'];
    rx.forEach(function (it, i) {
      lines.push('');
      lines.push((i + 1) + '. ' + it.title);
      lines.push('   왜? ' + it.why.replace(/<[^>]+>/g, ''));
      it.todo.forEach(function (t) { lines.push('   □ ' + t); });
    });
    lines.push('');
    lines.push('데이터 출처: GenRank.com API v2 (' + snap.week_start + ' 회차)');
    copyText(lines.join('\n')).then(function (ok) {
      toast(ok ? '처방전 ' + rx.length + '가지를 복사했어요.' : '복사하지 못했어요. 화면에서 직접 선택해 주세요.');
    });
  }

  /* ---------------- events ---------------- */
  function selectCategory(key) {
    if (key === state.cat) return;
    var next = snap.categories.filter(function (c) { return c.key === key; })[0];
    if (!next) return;
    state.cat = key;
    if (state.region === 'jeju' && !hasRegional(next)) {
      state.region = 'national';
      toast('‘' + next.label + '’' + josa(next.label, '은') + ' 제주 지역 측정이 없어 전국 기준으로 전환했어요.');
    }
    savePref();
    renderAll();
  }

  function selectRegion(region) {
    if (region === 'jeju' && !hasRegional(cat())) return;
    state.region = region;
    savePref();
    renderAll();
  }

  function selectTab(tab) {
    if (['quiz', 'matrix', 'report'].indexOf(tab) === -1) return;
    state.tab = tab;
    savePref();
    renderTabs();
    renderPanel();
    syncHash();
  }

  function bindEvents() {
    document.addEventListener('click', function (ev) {
      var el = ev.target.closest ? ev.target.closest('[data-cat],[data-region],[data-tab],[data-jump],[data-opt],[data-share],[data-next],[data-retry],[data-rx],[data-copy-rx],[data-expand]') : null;
      if (!el) return;

      if (el.hasAttribute('data-cat')) { selectCategory(el.getAttribute('data-cat')); return; }
      if (el.hasAttribute('data-region')) { selectRegion(el.getAttribute('data-region')); return; }
      if (el.hasAttribute('data-tab')) { selectTab(el.getAttribute('data-tab')); if (el.classList.contains('btn')) scrollToPanel(); return; }
      if (el.hasAttribute('data-jump')) {
        selectTab(el.getAttribute('data-jump'));
        var p = $('#panel'); if (p && p.scrollIntoView) p.scrollIntoView({ behavior: 'smooth', block: 'start' });
        return;
      }
      if (el.hasAttribute('data-opt')) { answerQuiz(el.getAttribute('data-opt')); return; }
      if (el.hasAttribute('data-share')) { shareQuiz(); return; }
      if (el.hasAttribute('data-next')) { nextCategory(); return; }
      if (el.hasAttribute('data-retry')) { retryQuiz(); return; }
      if (el.hasAttribute('data-rx')) { toggleCheck(el.getAttribute('data-rx')); return; }
      if (el.hasAttribute('data-copy-rx')) { copyPrescription(); return; }
      if (el.hasAttribute('data-expand')) {
        var card = el.closest('.ans-card');
        var ex = card ? $('.ans-excerpt', card) : null;
        if (ex) {
          var clamped = ex.classList.toggle('is-clamped');
          el.textContent = clamped ? '펼치기 ▾' : '접기 ▴';
        }
        return;
      }
    });

    // 키보드 좌우 이동 (탭)
    document.addEventListener('keydown', function (ev) {
      var t = ev.target;
      if (!t || !t.classList || !t.classList.contains('tab')) return;
      if (ev.key !== 'ArrowRight' && ev.key !== 'ArrowLeft') return;
      var tabs = $$('.tab');
      var i = tabs.indexOf(t);
      var ni = (i + (ev.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
      tabs[ni].focus();
      selectTab(tabs[ni].getAttribute('data-tab'));
    });

    window.addEventListener('hashchange', function () {
      var h = parseHash();
      if (!h || !h.cat || !snap) return;
      state.cat = h.cat; state.tab = h.tab || state.tab; state.region = h.region || 'national';
      if (state.region === 'jeju' && !hasRegional(cat())) state.region = 'national';
      renderAll();
    });
  }

  function parseHash() {
    var h = (location.hash || '').replace(/^#/, '');
    if (!h) return null;
    var out = {};
    h.split('&').forEach(function (kv) {
      var p = kv.split('=');
      if (p[0]) out[decodeURIComponent(p[0])] = decodeURIComponent(p[1] || '');
    });
    return out;
  }

  function renderFatal(err) {
    var panel = $('#panel');
    if (panel) {
      panel.innerHTML = '<div class="loading"><strong>스냅샷 데이터를 불러오지 못했어요.</strong><br>로컬 HTTP 서버로 열었는지 확인해 주세요. <code>python3 -m http.server 8000</code><br><small>' + esc(err && err.message ? err.message : String(err)) + '</small></div>';
    }
  }

  /* ---------------- boot ---------------- */
  function boot() {
    fetch('data/snapshot.json', { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (data) {
        snap = data;
        applyMeta();
        var pref = loadJSON(LS_PREF, {});
        var hash = parseHash() || {};
        var validCat = function (k) { return snap.categories.some(function (c) { return c.key === k; }); };
        state.cat = validCat(hash.cat) ? hash.cat : (validCat(pref.cat) ? pref.cat : snap.categories[0].key);
        state.tab = ['quiz', 'matrix', 'report'].indexOf(hash.tab) !== -1 ? hash.tab : (['quiz', 'matrix', 'report'].indexOf(pref.tab) !== -1 ? pref.tab : 'quiz');
        state.region = (hash.region === 'jeju' || hash.region === 'national') ? hash.region : (pref.region === 'jeju' ? 'jeju' : 'national');
        if (state.region === 'jeju' && !hasRegional(cat())) state.region = 'national';
        bindEvents();
        renderAll();
      })
      .catch(renderFatal);
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
