/* ==========================================================================
   AI 사장님 레이더 v5 (AI Local Signal) — app.js
   정적 프리렌더(scripts/build_pages.py)된 DOM 위에서 상호작용만 이어받는다.
   - 진단기 계산, 퀴즈, 업종/지역/탭 전환, 체크리스트 저장, 복사/인쇄
   - 데이터: data/snapshot.json (정적) + #diagProfiles (빌드 시 삽입 JSON)
   - v5 상태 처리: ① AbortController 6초 타임아웃 ② 2초 느림 안내 배너
                  ③ 빈 결과/빈 데이터 empty-state + 초기화 버튼 ④ 손상 JSON·네트워크 오류 배너 + 다시 시도
   - v5 데이터 파이프라인 배지(scripts/genrank_api.py → fetch_data.py → snapshot.json) · 빠른 검색
   ========================================================================== */
(function () {
  'use strict';

  var $ = function (sel, root) { return (root || document).querySelector(sel); };
  var $$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  var LS_QUIZ = 'radar_quiz_v2';
  var LS_CHECK = 'radar_check_v2';
  var LS_PREF = 'radar_pref_v2';
  var LS_DIAG = 'radar_diag_v2';
  var LS_DIAG_HIST = 'radar_diag_hist_v1';
  var LS_EXEC = 'radar_exec_v1';

  var snap = null;
  var profiles = {};
  var state = { cat: '', region: 'national', tab: 'quiz' };

  var quizStore = loadJSON(LS_QUIZ, { total: 0, correct: 0, streak: 0, best: 0, answered: {}, rounds: {} });
  if (!quizStore.answered) quizStore.answered = {};
  if (!quizStore.rounds) quizStore.rounds = {};
  var checkStore = loadJSON(LS_CHECK, {});
  var diagStore = loadJSON(LS_DIAG, {});
  if (!diagStore || typeof diagStore !== 'object' || Array.isArray(diagStore)) diagStore = {};
  var diagHist = loadJSON(LS_DIAG_HIST, {});
  if (!diagHist || typeof diagHist !== 'object' || Array.isArray(diagHist)) diagHist = {};
  var execStore = loadJSON(LS_EXEC, {});
  if (!execStore || typeof execStore !== 'object' || Array.isArray(execStore)) execStore = {};

  function loadJSON(key, fallback) {
    try { var v = JSON.parse(localStorage.getItem(key)); return v == null ? fallback : v; } catch (e) { return fallback; }
  }
  function saveJSON(key, val) {
    try { localStorage.setItem(key, JSON.stringify(val)); } catch (e) { /* storage 불가 환경 무시 */ }
  }

  /* ---------------- utils ---------------- */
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
  function toast(msg) {
    var t = $('#toast');
    if (!t) return;
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(toast._tm);
    toast._tm = setTimeout(function () { t.classList.remove('show'); }, 2600);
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
  function catByKey(key) {
    if (!snap) return null;
    for (var i = 0; i < snap.categories.length; i++) if (snap.categories[i].key === key) return snap.categories[i];
    return null;
  }
  function curCat() { return catByKey(state.cat) || (snap && snap.categories[0]); }
  function hasRegional(c) { return !!(c && c.regional && c.regional.leaders && c.regional.leaders.length); }
  function effRegion() { return (state.region === 'jeju' && hasRegional(curCat())) ? 'jeju' : 'national'; }

  /* ======================================================================
     준비도 진단기 — HTML 에 심긴 #diagProfiles 로 동작 (snapshot fetch 없이도 가능)
     ====================================================================== */
  var diagDesiredRegion = 'national';

  function curDiagProfile() {
    var catSel = $('#diagCat'), regSel = $('#diagRegion');
    if (!catSel) return null;
    var cat = catSel.value;
    var reg = regSel ? regSel.value : 'national';
    diagDesiredRegion = reg;
    return profiles[cat + '|' + reg] || profiles[cat + '|national'] || null;
  }
  function cloneAnswers(a) {
    var o = {};
    if (a && typeof a === 'object') {
      for (var k in a) if (Object.prototype.hasOwnProperty.call(a, k)) o[k] = a[k];
    }
    return o;
  }
  function diagStored(profile) {
    return !!(profile && Object.prototype.hasOwnProperty.call(diagStore, profile.key) &&
      diagStore[profile.key] && typeof diagStore[profile.key] === 'object');
  }
  /* 저장된 내 답변이 없으면 첫 화면용 예시 상태(핵심 3문항 예 / 3문항 아니오)를 돌려준다. */
  function diagAnswersFor(profile) {
    if (!profile) return {};
    if (diagStored(profile)) return cloneAnswers(diagStore[profile.key]);
    return cloneAnswers(profile.sample || {});
  }
  function diagIsSample(profile) { return !diagStored(profile); }
  function escapeHtml(s) {
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (m) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[m];
    });
  }
  function diagCalc(profile, answers) {
    var answered = 0, yesW = 0, ansW = 0;
    profile.questions.forEach(function (qq) {
      var a = answers[qq.id];
      if (a === 'yes' || a === 'no') {
        answered += 1; ansW += qq.weight;
        if (a === 'yes') yesW += qq.weight;
      }
    });
    var score = answered ? Math.round(100 * yesW / ansW) : null;
    var missed = profile.questions.filter(function (qq) { return answers[qq.id] !== 'yes'; })
      .slice().sort(function (a, b) { return b.weight - a.weight; }).slice(0, 3);
    return { score: score, answered: answered, grade: diagGrade(score, answered), missed: missed };
  }
  function diagGrade(score, answered) {
    if (answered <= 0) return '6문항에 예/아니오로 답하면 0~100점이 매겨집니다.';
    if (answered < 6) return answered + '/6문항 응답 기준 — 남은 ' + (6 - answered) + '문항에 답하면 정확한 점수가 나옵니다.';
    if (score >= 80) return 'AI 추천 상위권 준비 완료 — 지금 수준을 유지하세요.';
    if (score >= 60) return '절반은 준비됨 — 약한 고리 1~2개를 메우면 상위권입니다.';
    if (score >= 40) return '아직 AI가 우리 가게를 잘 못 읽습니다 — 가중치 높은 항목부터 고치세요.';
    return 'AI 추천에서 사실상 비어 있는 상태 — 오늘 처방전 1번부터 시작하세요.';
  }

  function diagQuestionsHtml(profile, answers) {
    return profile.questions.map(function (qq, i) {
      var ans = answers[qq.id] || '';
      return '<li class="diag-q" data-q="' + escapeHtml(qq.id) + '" data-answer="' + ans + '">' +
        '<div class="dq-head"><span class="dq-no">' + (i + 1 < 10 ? '0' : '') + (i + 1) + '</span>' +
        '<strong>' + escapeHtml(qq.text) + '</strong><span class="dq-w">가중치 ' + qq.weight + '%</span></div>' +
        '<p class="dq-why">근거: ' + escapeHtml(qq.why) + '</p>' +
        '<div class="dq-btns" role="group" aria-label="예 또는 아니오">' +
        '<button type="button" class="dq-btn' + (ans === 'yes' ? ' is-on' : '') + '" data-ans="yes" aria-pressed="' + (ans === 'yes') + '">예</button>' +
        '<button type="button" class="dq-btn' + (ans === 'no' ? ' is-on' : '') + '" data-ans="no" aria-pressed="' + (ans === 'no') + '">아니오</button>' +
        '</div></li>';
    }).join('');
  }

  function execStateFor(profile) {
    var st = execStore[profile.key];
    return (st && typeof st === 'object' && !Array.isArray(st)) ? st : {};
  }
  /* 진단기 결과 카드 안: 실행 체크리스트(진행률 %) + 바로 복사 템플릿 + 공식 실행 링크 */
  function diagExecHtml(profile, res) {
    var st = execStateFor(profile);
    var items = res.missed || [];
    var prog = '', lst = '';
    if (items.length) {
      var done = items.filter(function (qq) { return !!st[qq.id]; }).length;
      var pct = Math.round(done / items.length * 100);
      prog = '<div class="exec-progress"><span class="bar"><i data-exec-bar style="width:' + pct + '%"></i></span>' +
        '<span><b data-exec-pct>' + pct + '%</b> 완료 · <span data-exec-done>' + done + '</span>/<span data-exec-total>' + items.length + '</span></span></div>';
      lst = '<ul class="exec-list" data-exec-list>' + items.map(function (qq) {
        var on = !!st[qq.id];
        return '<li class="exec-item' + (on ? ' done' : '') + '" data-exec-item="' + escapeHtml(qq.id) + '">' +
          '<label class="exec-label"><input type="checkbox" class="exec-check" data-exec="' + escapeHtml(qq.id) + '"' + (on ? ' checked' : '') +
          ' aria-label="' + escapeHtml(qq.text + ' 완료 체크') + '"><span><b>' + escapeHtml(qq.text) + '</b><small>' + escapeHtml(qq.todo) + '</small></span></label></li>';
      }).join('') + '</ul>';
    } else {
      lst = '<p class="exec-all-done">6문항 모두 ‘예’예요 — 준비는 끝났습니다. 아래 템플릿으로 실제 글을 발행해 보세요.</p>';
    }
    return '<div class="diag-exec" id="diagExec"><h3>오늘 바로 실행 — 체크리스트 &amp; 복사 템플릿</h3>' +
      '<p class="exec-lead">체크하면 진행률이 오르고 이 브라우저에 저장됩니다. 버튼을 누르면 업종·지역이 자동으로 바뀐 문장이 클립보드에 복사됩니다.</p>' +
      prog + lst +
      '<div class="tpl-btns" aria-label="바로 복사용 실전 템플릿">' +
      '<button type="button" class="btn btn-line btn-sm" data-copy-tpl="blog">블로그 제목 3개 복사</button>' +
      '<button type="button" class="btn btn-line btn-sm" data-copy-tpl="smartplace">스마트플레이스 소개글 복사</button>' +
      '<button type="button" class="btn btn-line btn-sm" data-copy-tpl="faq">FAQ 5개 복사</button></div>' +
      '<div class="exec-links" aria-label="공식 실행 바로가기">' +
      '<a href="https://smartplace.naver.com/" target="_blank" rel="noopener noreferrer">네이버 스마트플레이스 <span aria-hidden="true">↗</span></a>' +
      '<a href="https://blog.naver.com/" target="_blank" rel="noopener noreferrer">네이버 블로그 <span aria-hidden="true">↗</span></a>' +
      '<a href="https://section.blog.naver.com/" target="_blank" rel="noopener noreferrer">네이버 블로그 글쓰기 <span aria-hidden="true">↗</span></a>' +
      '</div></div>';
  }
  function updateExecProgress() {
    var box = $('#diagExec');
    if (!box) return;
    var checks = $$('.exec-check', box);
    if (!checks.length) return;
    var done = checks.filter(function (c) { return c.checked; }).length;
    var pct = Math.round(done / checks.length * 100);
    $$('[data-exec-done]', box).forEach(function (e) { e.textContent = String(done); });
    $$('[data-exec-total]', box).forEach(function (e) { e.textContent = String(checks.length); });
    $$('[data-exec-pct]', box).forEach(function (e) { e.textContent = pct + '%'; });
    $$('[data-exec-bar]', box).forEach(function (e) { e.style.width = pct + '%'; });
  }
  function onExecChange(cb) {
    var profile = curDiagProfile();
    if (!profile) return;
    var id = cb.getAttribute('data-exec');
    var st = execStateFor(profile);
    if (cb.checked) st[id] = true; else delete st[id];
    execStore[profile.key] = st;
    saveJSON(LS_EXEC, execStore);
    var item = cb.closest('.exec-item');
    if (item) item.classList.toggle('done', cb.checked);
    updateExecProgress();
    if (cb.checked) {
      var checks = $$('#diagExec .exec-check');
      var done = checks.filter(function (c) { return c.checked; }).length;
      if (checks.length && done === checks.length) toast('체크리스트 ' + done + '/' + checks.length + ' 완료 — 아래 템플릿을 복사해 바로 실행해 보세요!');
    }
  }
  var TPL_NAMES = { blog: '블로그 제목 3개', smartplace: '스마트플레이스 소개글', faq: 'FAQ 5개' };
  var TPL_KEYS = { blog: 'blogTitles', smartplace: 'smartplace', faq: 'faq' };
  function copyTemplate(btn) {
    var kind = btn.getAttribute('data-copy-tpl');
    var profile = null;
    if (btn.closest('.diag-exec')) {
      profile = curDiagProfile();
    } else {
      var catAttr = btn.getAttribute('data-tpl-cat');
      if (catAttr) profile = profiles[catAttr + '|national'] || profiles[catAttr + '|jeju'] || null;
      if (!profile) {
        var block = btn.closest('.cat-block');
        var cat = block && block.getAttribute('data-cat');
        profile = cat && (profiles[cat + '|national'] || profiles[cat + '|jeju']);
      }
    }
    var tpl = profile && profile.templates ? profile.templates : null;
    var text = tpl ? tpl[TPL_KEYS[kind]] : '';
    if (!text) { toast('템플릿을 찾지 못했어요.'); return; }
    copyText(text).then(function (ok) {
      toast(ok ? '‘' + (TPL_NAMES[kind] || '템플릿') + '’을 복사했어요. 바로 붙여넣어 보세요.' : '복사하지 못했어요.');
    });
  }
  function diagResultHtml(profile, answers, isSample) {
    var res = diagCalc(profile, answers);
    var scoreTxt = res.score === null ? '—' : String(res.score);
    var bar = res.score === null ? 0 : res.score;
    var missed = res.missed.map(function (qq) {
      return '<li><div class="dm-top"><strong>' + escapeHtml(qq.text) + '</strong><span>' + qq.weight + '%</span></div>' +
        '<p>' + escapeHtml(qq.todo) + '</p></li>';
    }).join('');
    var badge = isSample
      ? '<div class="diag-sample-badge" id="diagSampleBadge">예시 상태로 미리 계산됨 · 클릭해서 내 가게로 바꾸기 <em>(' + scoreTxt + '/100점)</em></div>'
      : '';
    return badge + '<div class="diag-score"><span class="ds-num" id="diagScore">' + scoreTxt + '</span><span class="ds-unit">/ 100점</span></div>' +
      '<div class="ds-bar"><i id="diagBar" style="width:' + bar + '%"></i></div>' +
      '<p class="ds-grade" id="diagGrade">' + escapeHtml(res.grade) + '</p>' +
      '<p class="ds-meta" id="diagMeta">' + escapeHtml(profile.catLabel) + ' · ' + escapeHtml(profile.regionLabel) + ' · ' + res.answered + '/6문항 응답</p>' +
      '<h3>놓치고 있는 핵심 가중치 TOP 3</h3><ol class="ds-missed" id="diagMissed">' + missed + '</ol>' +
      diagExecHtml(profile, res) +
      '<p class="ds-source">' + profile.sourceLine + '</p>';
  }

  function renderDiag(rebuildQuestions) {
    var profile = curDiagProfile();
    if (!profile) return;
    var answers = diagAnswersFor(profile);
    var note = $('#diagNote');
    if (note) {
      var missingJeju = diagDesiredRegion === 'jeju' && profiles[profile.cat + '|jeju'] == null;
      note.textContent = missingJeju ? '이 업종은 제주 지역 측정이 없어 전국 수치로 계산합니다.' : profile.note;
    }
    if (rebuildQuestions) {
      var qs = $('#diagQs');
      if (qs) qs.innerHTML = diagQuestionsHtml(profile, answers);
    }
    var inner = $('#diagResultInner');
    if (inner) inner.innerHTML = diagResultHtml(profile, answers, diagIsSample(profile));
    renderDiagHistory(profile);
  }

  /* ---------------- 다시 찾을 이유 · 내 가게 기록 (localStorage) ---------------- */
  function pad2(n) { return (n < 10 ? '0' : '') + n; }
  function todayISO() {
    var d = new Date();
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }
  function mdLabel(iso) {
    var p = String(iso || '').split('-');
    if (p.length < 3) return String(iso || '');
    return parseInt(p[1], 10) + '월 ' + parseInt(p[2], 10) + '일';
  }
  function recordDiag(profile, answers) {
    if (!profile) return;
    var res = diagCalc(profile, answers);
    if (!res || res.score === null || res.answered < profile.questions.length) return;
    var list = diagHist[profile.key];
    if (!Array.isArray(list)) list = [];
    list = list.filter(function (x) { return x && typeof x.score === 'number' && x.d; });
    var today = todayISO();
    if (list.length && list[list.length - 1].d === today) list[list.length - 1].score = res.score;
    else list.push({ d: today, score: res.score });
    if (list.length > 12) list = list.slice(list.length - 12);
    diagHist[profile.key] = list;
    saveJSON(LS_DIAG_HIST, diagHist);
  }
  function renderDiagHistory(profile) {
    var box = $('#diagHistory');
    if (!box || !profile) return;
    var list = Array.isArray(diagHist[profile.key]) ? diagHist[profile.key].filter(function (x) {
      return x && typeof x.score === 'number' && x.d;
    }) : [];
    var today = todayISO();
    var html = '<h3 id="diagHistoryTitle">다시 찾을 이유 · 내 가게 기록</h3>';
    if (list.length >= 2) {
      var cur = list[list.length - 1], prev = list[list.length - 2];
      var delta = cur.score - prev.score;
      var cls = delta > 0 ? 'up' : (delta < 0 ? 'down' : 'flat');
      var deltaTxt = delta > 0 ? '+' + delta + '점' : (delta < 0 ? delta + '점' : '변화 없음');
      html += '<div class="dh-compare">' +
        '<span class="dh-prev">지난 진단 <b>' + prev.score + '점</b></span>' +
        '<span class="dh-arrow" aria-hidden="true">→</span>' +
        '<span class="dh-now">' + (cur.d === today ? '오늘' : escapeHtml(mdLabel(cur.d))) + ' <b>' + cur.score + '점</b></span>' +
        '<span class="dh-delta ' + cls + '">' + deltaTxt + '</span></div>';
      var rows = list.slice(-4).reverse().map(function (x, i, arr) {
        var older = arr[i + 1];
        var dlt = older ? x.score - older.score : null;
        var dTxt = dlt === null ? '첫 기록' : (dlt > 0 ? '+' + dlt + '점' : (dlt < 0 ? dlt + '점' : '0점'));
        return '<li><span>' + escapeHtml(x.d === today ? '오늘 (' + mdLabel(x.d) + ')' : mdLabel(x.d)) + '</span>' +
          '<span><b>' + x.score + '점</b> · ' + dTxt + '</span></li>';
      }).join('');
      html += '<ol class="dh-list">' + rows + '</ol>';
      html += '<p class="dh-note">이 브라우저에만 저장돼요. GenRank 데이터는 매주 월요일 오전 자동 갱신되니, 다음 주에 다시 진단해 점수 변화를 확인해 보세요.</p>';
    } else if (list.length === 1) {
      var only = list[0];
      html += '<div class="dh-compare">' +
        '<span class="dh-now">' + (only.d === today ? '오늘' : escapeHtml(mdLabel(only.d))) + ' 첫 진단 <b>' + only.score + '점</b></span>' +
        '<span class="dh-delta flat">기록됨</span></div>' +
        '<p class="dh-note">다음에 다시 진단하면 점수 변화(예: 지난주 43점 → 오늘 60점, +17점)가 여기에 표시됩니다. 이 브라우저에만 저장돼요.</p>';
    } else {
      html += '<p class="dh-lead">6문항에 모두 답하면 오늘 점수가 이 브라우저에 기록됩니다. 다음에 다시 진단하면 <b>점수 변화</b>가 여기에 쌓여요.</p>' +
        '<div class="dh-compare is-example" aria-label="예시 기록">' +
        '<span class="dh-prev">지난주 <b>43점</b></span><span class="dh-arrow" aria-hidden="true">→</span>' +
        '<span class="dh-now">오늘 <b>60점</b></span><span class="dh-delta up">+17점</span></div>' +
        '<p class="dh-note">예시 표시 — 아직 내 기록은 없어요. GenRank 데이터는 매주 월요일 오전 자동 갱신됩니다.</p>';
    }
    box.innerHTML = html;
  }

  function diagSummaryText() {
    var profile = curDiagProfile();
    if (!profile) return '';
    var answers = diagAnswersFor(profile);
    var res = diagCalc(profile, answers);
    var lines = [];
    lines.push('AI 사장님 레이더 — 우리 가게 AI 추천 준비도 진단');
    lines.push(profile.catLabel + ' · ' + profile.regionLabel);
    lines.push('점수: ' + (res.score === null ? '미응답' : res.score + '/100점') + ' (' + res.answered + '/6문항 응답' + (diagIsSample(profile) ? ' · 예시 상태' : '') + ')');
    if (diagIsSample(profile)) lines.push('※ 예시 상태 기준입니다 — 문항에 답하면 내 가게 기준으로 바뀝니다.');
    lines.push('진단: ' + res.grade);
    lines.push('');
    lines.push('놓치고 있는 핵심 가중치 TOP 3');
    res.missed.forEach(function (qq, i) {
      lines.push((i + 1) + '. ' + qq.text + ' (가중치 ' + qq.weight + '%)');
      lines.push('   → ' + qq.todo);
    });
    lines.push('');
    lines.push('기준: GenRank.com API v2 · ' + profile.week + ' 회차 · 방법론 v' + profile.methodology);
    lines.push('출처: GenRank.com');
    return lines.join('\n');
  }

  /* ======================================================================
     RADAR — 업종/지역/탭 전환
     ====================================================================== */
  function renderRadar() {
    if (!snap) return;
    var c = curCat();
    var r = effRegion();

    $$('.cat-chip').forEach(function (chip) {
      var on = chip.getAttribute('data-cat') === state.cat;
      chip.classList.toggle('is-on', on);
      chip.setAttribute('aria-selected', on ? 'true' : 'false');
    });

    var av = hasRegional(c);
    $$('#regionSeg .seg-btn').forEach(function (b) {
      var on = b.getAttribute('data-region') === r;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      if (b.getAttribute('data-region') === 'jeju') {
        b.disabled = !av;
        b.title = av ? '' : '이 업종은 제주 지역 측정이 없습니다';
      }
    });
    var note = $('#regionNote');
    if (note) {
      note.classList.remove('is-warn');
      if (r === 'jeju') note.textContent = '제주특별자치도 지역 질문 기준 최근 4주 집계 · 제주 지역 측정 업종: 카페·한식당·미용실·스터디카페';
      else if (!av) note.textContent = '이 업종은 제주 지역 측정이 없어 전국 기준으로 보여드려요.';
      else note.textContent = '이 업종은 제주 지역 질문도 측정됐어요. ‘제주 우리 동네’로 바꿔 우리 동네 1위를 확인해 보세요.';
    }

    $$('.tab').forEach(function (b) {
      var on = b.getAttribute('data-tab') === state.tab;
      b.classList.toggle('is-on', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    var panel = $('#panel');
    if (panel) panel.setAttribute('aria-labelledby', 'tab-' + state.tab);

    $$('.cat-block').forEach(function (b) { b.classList.toggle('is-active', b.getAttribute('data-cat') === state.cat); });
    var cb = $('.cat-block.is-active');
    if (cb) {
      $$('.region-block', cb).forEach(function (rb) {
        var reg = rb.getAttribute('data-region');
        var on = reg === r || (r === 'jeju' && state.tab === 'report' && reg === 'national');
        rb.classList.toggle('is-active', on);
      });
      $$('.tab-panel', cb).forEach(function (tp) {
        var rbEl = tp.closest('.region-block');
        var reg = rbEl ? rbEl.getAttribute('data-region') : 'national';
        var regOn = reg === r || (r === 'jeju' && state.tab === 'report' && reg === 'national');
        tp.classList.toggle('is-active', tp.getAttribute('data-tab') === state.tab && regOn);
      });
    }
    syncHash();
    savePref();
  }

  function syncHash() {
    try { history.replaceState(null, '', '#cat=' + encodeURIComponent(state.cat) + '&tab=' + state.tab + '&region=' + effRegion()); } catch (e) {}
  }
  function savePref() { saveJSON(LS_PREF, { cat: state.cat, tab: state.tab, region: effRegion() }); }

  function setCat(key) {
    var next = catByKey(key);
    if (!next) return;
    state.cat = key;
    if (state.region === 'jeju' && !hasRegional(next)) state.region = 'national';
    renderRadar();
    syncDiagFromState();
  }
  function setRegion(region) {
    if (region === 'jeju' && !hasRegional(curCat())) return;
    state.region = region;
    renderRadar();
    syncDiagFromState();
  }
  function setTab(tab) {
    if (['quiz', 'matrix', 'report'].indexOf(tab) === -1) return;
    state.tab = tab;
    renderRadar();
  }
  function scrollToPanel() {
    var el = $('.tabs-wrap');
    if (!el) return;
    var y = el.getBoundingClientRect().top + window.pageYOffset - 70;
    window.scrollTo({ top: Math.max(0, y), behavior: 'smooth' });
  }

  function syncDiagFromState() {
    var catSel = $('#diagCat'), regSel = $('#diagRegion');
    if (!catSel) return;
    if (state.cat) catSel.value = state.cat;
    if (regSel && profiles[state.cat + '|' + state.region]) regSel.value = state.region;
    else if (regSel && state.region === 'national') regSel.value = 'national';
    renderDiag(true);
  }

  /* ======================================================================
     QUIZ
     ====================================================================== */
  function lockQuiz(quiz) {
    quiz.classList.remove('is-answered');
    $$('.opt', quiz).forEach(function (o) { o.disabled = false; o.classList.remove('is-dim', 'is-correct', 'is-wrong'); });
    $$('[data-verdict]', quiz).forEach(function (v) { v.hidden = true; });
    var masked = $('[data-board-masked]', quiz), revealed = $('[data-board-revealed]', quiz);
    if (masked) masked.hidden = false;
    if (revealed) revealed.hidden = true;
    var actions = $('[data-actions]', quiz), idle = $('[data-actions-idle]', quiz);
    if (actions) actions.hidden = true;
    if (idle) idle.hidden = false;
  }

  function applyAnswered(quiz, ans) {
    quiz.classList.add('is-answered');
    var opts = $$('.opt', quiz);
    var order = opts.map(function (o) { return o.getAttribute('data-opt'); });
    opts.forEach(function (o) {
      o.disabled = true;
      o.classList.remove('is-dim', 'is-correct', 'is-wrong');
      var name = o.getAttribute('data-opt');
      if (name === ans.chosen) o.classList.add(ans.correct ? 'is-correct' : 'is-wrong');
      else if (o.getAttribute('data-correct') === '1') o.classList.add('is-correct');
      else o.classList.add('is-dim');
    });
    var vok = $('[data-verdict="ok"]', quiz), vno = $('[data-verdict="no"]', quiz);
    if (ans.correct) {
      if (vok) vok.hidden = false;
      if (vno) vno.hidden = true;
    } else {
      if (vno) vno.hidden = false;
      if (vok) vok.hidden = true;
      var chosenEl = $('[data-chosen]', quiz);
      if (chosenEl) chosenEl.textContent = ans.chosen;
      var josaEl = $('[data-chosen-josa]', quiz);
      if (josaEl) josaEl.textContent = josa(ans.chosen, '은');
      var rankEl = $('[data-chosen-rank]', quiz);
      if (rankEl) rankEl.textContent = String(order.indexOf(ans.chosen) + 1);
    }
    var masked = $('[data-board-masked]', quiz), revealed = $('[data-board-revealed]', quiz);
    if (masked) masked.hidden = true;
    if (revealed) revealed.hidden = false;
    var actions = $('[data-actions]', quiz), idle = $('[data-actions-idle]', quiz);
    if (actions) actions.hidden = false;
    if (idle) idle.hidden = true;
  }

  function initQuizzes() {
    $$('.quiz').forEach(function (quiz) {
      var key = quiz.getAttribute('data-quiz');
      var ans = quizStore.answered[key];
      if (ans) applyAnswered(quiz, ans);
      else lockQuiz(quiz);
    });
    updateStats();
  }

  function updateStats() {
    var acc = quizStore.total ? Math.round(quizStore.correct / quizStore.total * 100) : 0;
    $$('[data-qstat]').forEach(function (el) {
      var k = el.getAttribute('data-qstat');
      if (k === 'correct') el.textContent = quizStore.correct + '/' + quizStore.total;
      else if (k === 'streak') el.textContent = String(quizStore.streak);
      else if (k === 'best') el.textContent = String(quizStore.best || 0);
      else if (k === 'acc') el.textContent = acc + '%';
    });
  }

  function answerQuiz(btn) {
    var quiz = btn.closest('.quiz');
    if (!quiz) return;
    var key = quiz.getAttribute('data-quiz');
    if (quizStore.answered[key]) return;
    var chosen = btn.getAttribute('data-opt');
    var correct = btn.getAttribute('data-correct') === '1';
    quizStore.answered[key] = { chosen: chosen, correct: correct, at: Date.now() };
    quizStore.total += 1;
    if (correct) { quizStore.correct += 1; quizStore.streak += 1; quizStore.best = Math.max(quizStore.best || 0, quizStore.streak); }
    else { quizStore.streak = 0; }
    saveJSON(LS_QUIZ, quizStore);
    applyAnswered(quiz, quizStore.answered[key]);
    updateStats();
    if (correct) toast('정답! 연속 ' + quizStore.streak + '문제');
    else toast('아쉬워요. 정답은 옆 순위표 1위예요.');
  }

  function retryQuiz(quiz) {
    var key = quiz.getAttribute('data-quiz');
    quizStore.rounds[key] = (quizStore.rounds[key] || 0) + 1;
    delete quizStore.answered[key];
    saveJSON(LS_QUIZ, quizStore);
    lockQuiz(quiz);
    shuffleOptions(quiz);
    updateStats();
  }

  function shuffleOptions(quiz) {
    var box = $('.opts', quiz);
    if (!box) return;
    var btns = $$('.opt', box);
    for (var i = btns.length - 1; i > 0; i--) {
      var j = Math.floor(Math.random() * (i + 1));
      var tmp = btns[i]; btns[i] = btns[j]; btns[j] = tmp;
    }
    var letters = ['A', 'B', 'C', 'D'];
    btns.forEach(function (b, idx) {
      var l = $('.letter', b);
      if (l) l.textContent = letters[idx] || '';
      box.appendChild(b);
    });
  }

  function nextCategory() {
    if (!snap) return;
    var idx = 0;
    snap.categories.forEach(function (c, i) { if (c.key === state.cat) idx = i; });
    var next = snap.categories[(idx + 1) % snap.categories.length];
    var wasJeju = state.region === 'jeju';
    state.cat = next.key;
    if (wasJeju && !hasRegional(next)) {
      state.region = 'national';
      toast('‘' + next.label + '’' + josa(next.label, '은') + ' 제주 지역 측정이 없어 전국 기준으로 전환했어요.');
    }
    renderRadar();
    syncDiagFromState();
    scrollToPanel();
  }

  function shareQuiz(quiz) {
    var base = quiz.getAttribute('data-share') || '';
    var parts = (quiz.getAttribute('data-quiz') || '').split('|');
    var cat = parts[0], region = parts[1] || 'national';
    var lines = [base];
    lines.push('내 기록: ' + quizStore.correct + '/' + quizStore.total + ' 정답 · 연속 ' + quizStore.streak + ' · 최고 ' + (quizStore.best || 0));
    lines.push('👉 너도 맞혀보기: ' + location.href.split('#')[0] + '#cat=' + encodeURIComponent(cat) + '&tab=quiz&region=' + region);
    lines.push('데이터 출처: GenRank.com (' + (snap ? snap.week_start : '2026-12-27') + ' 회차)');
    copyText(lines.join('\n')).then(function (ok) {
      toast(ok ? '공유 문구를 복사했어요. 붙여넣기 해 보세요!' : '공유 문구를 복사하지 못했어요.');
    });
  }

  /* ======================================================================
     CHECKLIST (사장님 처방전)
     ====================================================================== */
  function updateRxProgress(panel) {
    if (!panel) return;
    var checks = $$('.rx-check', panel);
    if (!checks.length) return;
    var done = checks.filter(function (c) { return c.checked; }).length;
    var pct = Math.round(done / checks.length * 100);
    $$('[data-rx-done]', panel).forEach(function (e) { e.textContent = String(done); });
    $$('[data-rx-total]', panel).forEach(function (e) { e.textContent = String(checks.length); });
    $$('[data-rx-pct]', panel).forEach(function (e) { e.textContent = pct + '%'; });
    $$('[data-rx-bar]', panel).forEach(function (e) { e.style.width = pct + '%'; });
  }

  function applyChecks() {
    $$('.rx-check').forEach(function (cb) {
      var block = cb.closest('.cat-block');
      var cat = block ? block.getAttribute('data-cat') : '';
      var id = cb.getAttribute('data-rx');
      var on = !!(checkStore[cat] && checkStore[cat][id]);
      cb.checked = on;
      var item = cb.closest('.rx-item');
      if (item) item.classList.toggle('done', on);
    });
    $$('.tab-panel[data-tab="report"]').forEach(function (p) { updateRxProgress(p); });
  }

  function onCheckChange(cb) {
    var block = cb.closest('.cat-block');
    var cat = block ? block.getAttribute('data-cat') : '';
    var id = cb.getAttribute('data-rx');
    if (!checkStore[cat]) checkStore[cat] = {};
    if (cb.checked) checkStore[cat][id] = true; else delete checkStore[cat][id];
    saveJSON(LS_CHECK, checkStore);
    var item = cb.closest('.rx-item');
    if (item) item.classList.toggle('done', cb.checked);
    var panel = cb.closest('.tab-panel');
    if (panel) updateRxProgress(panel);
  }

  function copyPrescription(btn) {
    var panel = btn.closest('.tab-panel');
    var block = btn.closest('.cat-block');
    if (!panel) return;
    var catLabel = block ? (block.getAttribute('data-label') || '') : '';
    var lines = ['사장님 처방전 — ' + catLabel + ' (' + (snap ? snap.week_start : '2026-12-27') + ' 회차 · 출처: GenRank.com)'];
    $$('.rx-item', panel).forEach(function (it, i) {
      var title = $('.rx-title', it), why = $('.rx-why', it);
      lines.push('');
      lines.push((i + 1) + '. ' + (title ? title.textContent.trim() : ''));
      if (why) lines.push('   왜? ' + why.textContent.replace(/\s+/g, ' ').trim());
      $$('.rx-todo li', it).forEach(function (li) { lines.push('   □ ' + li.textContent.trim()); });
    });
    lines.push('');
    lines.push('데이터 출처: GenRank.com API v2 (' + (snap ? snap.week_start : '2026-12-27') + ' 회차)');
    copyText(lines.join('\n')).then(function (ok) {
      toast(ok ? '처방전을 복사했어요.' : '복사하지 못했어요. 화면에서 직접 선택해 주세요.');
    });
  }

  /* ======================================================================
     EVENTS
     ====================================================================== */
  function parseHash() {
    var h = (location.hash || '').replace(/^#/, '');
    if (!h || h === 'diagnose') return null;
    var out = {};
    h.split('&').forEach(function (kv) {
      var p = kv.split('=');
      if (p[0]) out[decodeURIComponent(p[0])] = decodeURIComponent(p[1] || '');
    });
    return out;
  }

  function bindEvents() {
    document.addEventListener('click', function (ev) {
      var t = ev.target;
      if (!t || !t.closest) return;

      var dq = t.closest('button.dq-btn');
      if (dq) {
        var li = dq.closest('.diag-q');
        var profile = curDiagProfile();
        if (!li || !profile) return;
        var qid = li.getAttribute('data-q');
        var val = dq.getAttribute('data-ans');
        var answers = diagAnswersFor(profile);
        if (answers[qid] === val) delete answers[qid]; else answers[qid] = val;
        diagStore[profile.key] = answers;
        saveJSON(LS_DIAG, diagStore);
        li.setAttribute('data-answer', answers[qid] || '');
        $$('.dq-btn', li).forEach(function (b) {
          var on = b.getAttribute('data-ans') === answers[qid];
          b.classList.toggle('is-on', on);
          b.setAttribute('aria-pressed', on ? 'true' : 'false');
        });
        var inner = $('#diagResultInner');
        if (inner) inner.innerHTML = diagResultHtml(profile, answers, false);
        recordDiag(profile, answers);
        renderDiagHistory(profile);
        return;
      }

      if (t.closest('#diagCopy')) {
        var txt = diagSummaryText();
        copyText(txt).then(function (ok) { toast(ok ? '진단 처방전 요약을 복사했어요.' : '복사하지 못했어요.'); });
        return;
      }
      if (t.closest('#diagPrint')) { renderDiagResultOnly(); window.print(); return; }
      if (t.closest('#dataRetry')) { loadSnapshot(); return; }
      if (t.closest('#radarSearchReset') || t.closest('#searchEmptyReset')) { resetSearch(); return; }
      if (t.closest('#statQuestions')) { /* noop */ }

      var chip = t.closest('.cat-chip[data-cat]');
      if (chip) { setCat(chip.getAttribute('data-cat')); return; }

      var seg = t.closest('#regionSeg .seg-btn[data-region]');
      if (seg) { if (!seg.disabled) setRegion(seg.getAttribute('data-region')); return; }

      var opt = t.closest('button[data-opt]');
      if (opt) { answerQuiz(opt); return; }

      var share = t.closest('button[data-share]');
      if (share) { shareQuiz(share.closest('.quiz')); return; }
      var nxt = t.closest('button[data-next]');
      if (nxt) { nextCategory(); return; }
      var retry = t.closest('button[data-retry]');
      if (retry) { retryQuiz(retry.closest('.quiz')); return; }

      var copyRx = t.closest('button[data-copy-rx]');
      if (copyRx) { copyPrescription(copyRx); return; }
      var tplBtn = t.closest('[data-copy-tpl]');
      if (tplBtn) { copyTemplate(tplBtn); return; }

      var exp = t.closest('button[data-expand]');
      if (exp) {
        var card = exp.closest('.ans-card');
        var ex = card ? $('.ans-excerpt', card) : null;
        if (ex) {
          var clamped = ex.classList.toggle('is-clamped');
          exp.textContent = clamped ? '펼치기 ▾' : '접기 ▴';
          exp.setAttribute('aria-expanded', clamped ? 'false' : 'true');
        }
        return;
      }

      var tabBtn = t.closest('button[data-tab]');
      if (tabBtn) {
        setTab(tabBtn.getAttribute('data-tab'));
        if (tabBtn.classList.contains('btn') || tabBtn.classList.contains('tab')) scrollToPanel();
        return;
      }
    });

    document.addEventListener('change', function (ev) {
      var t = ev.target;
      if (!t) return;
      if (t.id === 'diagCat' || t.id === 'diagRegion') {
        renderDiag(true);
        if (snap) {
          var catSel = $('#diagCat'), regSel = $('#diagRegion');
          state.cat = catSel.value;
          state.region = (regSel.value === 'jeju' && hasRegional(catByKey(state.cat))) ? 'jeju' : 'national';
          renderRadar();
        }
        return;
      }
      if (t.classList && t.classList.contains('rx-check')) onCheckChange(t);
      else if (t.classList && t.classList.contains('exec-check')) onExecChange(t);
    });

    // v5 빠른 검색 — 입력할 때마다 업종 칩 필터(0건이면 empty-state + 초기화 버튼)
    document.addEventListener('input', function (ev) {
      var t = ev.target;
      if (t && t.id === 'radarSearch') filterCategories(t.value);
    });

    document.addEventListener('keydown', function (ev) {
      var t = ev.target;
      if (!t || !t.classList || !t.classList.contains('tab')) return;
      if (ev.key !== 'ArrowRight' && ev.key !== 'ArrowLeft') return;
      var tabs = $$('.tab');
      var i = tabs.indexOf(t);
      if (i < 0) return;
      var ni = (i + (ev.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length;
      tabs[ni].focus();
      setTab(tabs[ni].getAttribute('data-tab'));
    });

    window.addEventListener('hashchange', function () {
      if (!snap) return;
      var h = parseHash();
      if (!h || !h.cat) return;
      var c = catByKey(h.cat);
      if (!c) return;
      state.cat = c.key;
      state.tab = ['quiz', 'matrix', 'report'].indexOf(h.tab) !== -1 ? h.tab : state.tab;
      state.region = (h.region === 'jeju' && hasRegional(c)) ? 'jeju' : 'national';
      renderRadar();
      syncDiagFromState();
    });
  }

  function renderDiagResultOnly() {
    var profile = curDiagProfile();
    if (!profile) return;
    var inner = $('#diagResultInner');
    if (inner) inner.innerHTML = diagResultHtml(profile, diagAnswersFor(profile), diagIsSample(profile));
  }

  /* ======================================================================
     v5 — 상태 처리(느림·타임아웃·빈 결과·오류), 빠른 검색, 데이터 파이프라인 배지
     ====================================================================== */
  var SNAPSHOT_URL = 'data/snapshot.json';
  var REQUEST_TIMEOUT_MS = 6000;   // ① 이 시간을 넘기면 AbortController로 요청 중단
  var SLOW_NOTICE_MS = 2000;       // ② 이 시간을 넘기면 느린 응답 안내 배너
  var fetchSeq = 0;
  var activeCtrl = null;

  /* ② 느린 응답 안내 배너 — 응답이 SLOW_NOTICE_MS(2초) 넘게 없으면 #dataSlow 표시 */
  function showSlowNotice(on) {
    var n = $('#dataSlow');
    if (n) n.hidden = !on;
  }

  /* ④ 오류 배너 — 손상 JSON·네트워크 오류·빈 데이터일 때 사유 + ‘다시 시도’(#dataRetry) */
  function showDataNotice(on, msg) {
    var n = $('#dataNotice');
    if (n) n.hidden = !on;
    var m = $('#dataNoticeMsg');
    if (m && msg) m.textContent = msg;
    var btn = $('#dataRetry');
    if (btn) { btn.disabled = false; btn.textContent = '다시 시도'; }
  }

  function setRetrying(on) {
    var btn = $('#dataRetry');
    if (btn) { btn.disabled = !!on; if (on) btn.textContent = '재시도 중…'; else btn.textContent = '다시 시도'; }
    var panel = $('#panel');
    if (panel) panel.setAttribute('aria-busy', on ? 'true' : 'false');
  }

  /* ③ 빈 결과·빈 데이터 카드 — 안내 문구 + 초기화 버튼을 같은 모양으로 그린다 */
  function emptyStateHtml(opts) {
    return '<div class="empty-state" role="status">' +
      '<span class="empty-ico" aria-hidden="true">⌕</span>' +
      '<strong>' + escapeHtml(opts.title || '표시할 결과가 없습니다.') + '</strong>' +
      '<p>' + escapeHtml(opts.message || '') + '</p>' +
      (opts.actionLabel
        ? '<button type="button" class="btn btn-line btn-sm" ' + (opts.actionAttr || '') + '>' + escapeHtml(opts.actionLabel) + '</button>'
        : '') +
      '</div>';
  }

  /* 데이터 파이프라인 배지 — 화면 수치가 어떤 API 호출·스냅샷에서 왔는지 함께 보여 준다 */
  function renderPipelineBadge(data) {
    var anchor = $('#dataSlow');
    var host = anchor ? anchor.parentNode : null;
    if (!host) return;
    var el = $('#pipelineBadge');
    if (!el) {
      el = document.createElement('div');
      el.id = 'pipelineBadge';
      el.className = 'pipeline-badge';
      el.setAttribute('role', 'note');
      host.insertBefore(el, host.firstChild);
    }
    var api = (data && data.source_api) || 'https://www.genrank.com/api/v2';
    var week = (data && (data.week || data.week_start)) || '';
    var fetched = (data && data.fetched_at) || '';
    var generated = (data && data.generated_at) || '';
    var nCats = (data && data.categories) ? data.categories.length : 0;
    el.innerHTML =
      '<span class="pb-dot" aria-hidden="true"></span>' +
      '<strong class="pb-title">GenRank API v2 데이터 파이프라인</strong>' +
      '<span class="pb-flow">' +
        '<code>scripts/genrank_api.py</code><i aria-hidden="true">→</i>' +
        '<code>GET ' + escapeHtml(api) + '/…</code><i aria-hidden="true">→</i>' +
        '<code>scripts/fetch_data.py</code><i aria-hidden="true">→</i>' +
        '<code>data/snapshot.json</code>' +
      '</span>' +
      '<span class="pb-meta">' +
        (week ? escapeHtml(String(week)) + ' 회차 · ' : '') +
        '업종 ' + nCats + '개' +
        (fetched ? ' · API 응답 ' + escapeHtml(String(fetched)) : '') +
        (generated ? ' · 스냅샷 생성 ' + escapeHtml(String(generated)) : '') +
        ' · API 키는 서버 스크립트의 환경변수에서만 사용' +
      '</span>';
  }

  /* 빠른 검색 — 업종 칩·순위 브랜드명·지역 1위를 한 번에 거른다. 0건이면 empty-state + 초기화 버튼 */
  function enhanceSearch() {
    var rail = $('#catRail');
    if (!rail || $('#radarSearch')) return;
    var box = document.createElement('div');
    box.className = 'radar-search';
    box.setAttribute('role', 'search');
    box.innerHTML =
      '<label for="radarSearch">우리 가게·업종 빠른 찾기</label>' +
      '<input id="radarSearch" type="search" inputmode="search" enterkeyhint="search" autocomplete="off" ' +
        'placeholder="가게 이름·업종 검색 (예: 컴포즈커피, 치과)" aria-describedby="searchCount">' +
      '<button type="button" class="btn btn-line btn-sm" id="radarSearchReset" hidden>검색 초기화</button>' +
      '<span class="search-count" id="searchCount" aria-live="polite"></span>';
    rail.parentNode.insertBefore(box, rail);
    var empty = document.createElement('div');
    empty.id = 'searchEmpty';
    empty.className = 'search-empty';
    empty.hidden = true;
    rail.parentNode.insertBefore(empty, rail.nextSibling);
  }

  function searchHaystack(chip) {
    var parts = [chip.textContent || ''];
    var c = catByKey(chip.getAttribute('data-cat'));
    if (c) {
      parts.push(c.label || '', c.name || '', c.name_en || '');
      ((c.rankings && c.rankings.top) || []).forEach(function (r) { parts.push(r.name || ''); });
      ((c.matrix && c.matrix.rows) || []).forEach(function (r) { parts.push(r.name || ''); });
      ((c.regional && c.regional.leaders) || []).forEach(function (r) { parts.push(r.name || ''); });
    }
    return parts.join(' ').toLowerCase();
  }

  function filterCategories(rawQuery) {
    var query = String(rawQuery || '').trim();
    var q = query.toLowerCase();
    var chips = $$('.cat-chip');
    var shown = 0;
    chips.forEach(function (chip) {
      var match = !q || searchHaystack(chip).indexOf(q) !== -1;
      chip.hidden = !match;
      if (match) shown++;
    });
    var count = $('#searchCount');
    if (count) count.textContent = q ? ('검색 결과 ' + shown + '개 업종') : '';
    var resetBtn = $('#radarSearchReset');
    if (resetBtn) resetBtn.hidden = !q;
    var empty = $('#searchEmpty');
    if (empty) {
      if (q && shown === 0) {
        empty.innerHTML = emptyStateHtml({
          title: '검색 결과가 없습니다.',
          message: '‘' + query + '’와 일치하는 업종·가게가 없습니다. 다른 가게 이름이나 업종으로 검색해 보세요.',
          actionLabel: '검색 초기화',
          actionAttr: 'id="searchEmptyReset"'
        });
        empty.hidden = false;
      } else {
        empty.hidden = true;
        empty.innerHTML = '';
      }
    }
  }

  function resetSearch() {
    var input = $('#radarSearch');
    if (input) { input.value = ''; input.focus(); }
    filterCategories('');
  }

  /* ======================================================================
     BOOT — 스냅샷 로드 (① 6초 타임아웃 · ② 2초 느림 안내 · ③ 빈 데이터 · ④ 손상 JSON/네트워크 오류 + 다시 시도)
     ====================================================================== */
  function failSnapshot(err, timedOut) {
    // 정적 프리렌더 데이터는 그대로 보이도록 js 클래스를 빼고 안내 배너를 띄운다.
    document.documentElement.classList.remove('js');
    var msg = (err && err.message) || '네트워크 오류';
    var isAbort = !!timedOut || !!(err && err.name === 'AbortError') || /abort|timeout/i.test(String(msg));
    var isEmpty = /빈 스냅샷|빈 데이터/.test(msg);
    var isMalformed = /JSON|형식/.test(msg);
    var reason;
    if (isAbort) reason = '응답이 ' + (REQUEST_TIMEOUT_MS / 1000) + '초를 넘어 요청을 멈췄어요.';
    else if (isEmpty) reason = '스냅샷 데이터가 비어 있어요.';
    else if (isMalformed) reason = '스냅샷 파일이 손상됐거나 형식이 달라요.';
    else reason = '데이터를 불러오지 못했어요(' + msg + ').';
    showDataNotice(true, reason + ' 아래 GenRank 정적 데이터는 그대로 볼 수 있습니다. ‘다시 시도’를 누르면 다시 요청합니다.');
    if (window.console && console.warn) console.warn('[radar] snapshot load failed:', msg);
    return false;
  }

  function loadSnapshot() {
    var seq = ++fetchSeq;
    if (activeCtrl) { try { activeCtrl.abort(); } catch (e) { /* 이전 요청 정리 */ } activeCtrl = null; }
    var ctrl = null;
    try { if (typeof AbortController !== 'undefined') ctrl = new AbortController(); } catch (e) { ctrl = null; }
    activeCtrl = ctrl;
    var timedOut = false;
    showSlowNotice(false);
    showDataNotice(false);
    setRetrying(true);

    // ② 2초 넘게 응답이 없으면 느림 안내 배너
    var slowTimer = setTimeout(function () {
      if (seq === fetchSeq) showSlowNotice(true);
    }, SLOW_NOTICE_MS);
    // ① 6초가 지나면 AbortController로 요청을 중단하고 타임아웃 오류로 처리
    var abortTimer = ctrl ? setTimeout(function () {
      if (seq !== fetchSeq) return;
      timedOut = true;
      try { ctrl.abort(); } catch (e) { /* ignore */ }
    }, REQUEST_TIMEOUT_MS) : null;

    var opts = { cache: 'no-store' };
    if (ctrl) opts.signal = ctrl.signal;

    return fetch(SNAPSHOT_URL, opts)
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.text();
      })
      .then(function (txt) {
        // ④ 손상(비JSON)·빈 데이터·형식 오류 가드
        var data;
        try { data = JSON.parse(txt); } catch (e) { throw new Error('손상된 스냅샷 JSON'); }
        if (!data || typeof data !== 'object') throw new Error('빈 스냅샷');
        if (!Array.isArray(data.categories) || !data.categories.length) throw new Error('빈 스냅샷(업종 0개)');
        if (!data.week_start || !data.categories[0] || !data.categories[0].rankings || !Array.isArray(data.categories[0].rankings.top)) {
          throw new Error('스냅샷 형식 오류');
        }
        return data;
      })
      .then(function (data) {
        if (seq !== fetchSeq) return false;
        try {
          snap = data;
          showSlowNotice(false);
          showDataNotice(false);
          renderPipelineBadge(data);
          enhanceSearch();
          document.documentElement.classList.add('js');
          $$('[data-copy-rx]').forEach(function (b) { b.hidden = false; });
          $$('[data-expand]').forEach(function (b) { b.hidden = false; });
          var pref = loadJSON(LS_PREF, {});
          var hash = parseHash() || {};
          var validCat = function (k) { return !!catByKey(k); };
          state.cat = validCat(hash.cat) ? hash.cat : (validCat(pref.cat) ? pref.cat : snap.categories[0].key);
          state.tab = ['quiz', 'matrix', 'report'].indexOf(hash.tab) !== -1 ? hash.tab : (['quiz', 'matrix', 'report'].indexOf(pref.tab) !== -1 ? pref.tab : 'quiz');
          state.region = (hash.region === 'jeju' || hash.region === 'national') ? hash.region : (pref.region === 'jeju' ? 'jeju' : 'national');
          if (state.region === 'jeju' && !hasRegional(curCat())) state.region = 'national';
          initQuizzes();
          applyChecks();
          renderRadar();
          syncDiagFromState();
          return true;
        } catch (e) {
          return failSnapshot(e, false);
        }
      })
      .catch(function (err) {
        if (seq !== fetchSeq) return false;
        return failSnapshot(err, timedOut);
      })
      .then(function (v) {
        if (seq === fetchSeq) {
          clearTimeout(slowTimer);
          if (abortTimer) clearTimeout(abortTimer);
          showSlowNotice(false);
          setRetrying(false);
          activeCtrl = null;
        }
        return v;
      });
  }

  function boot() {
    try {
      var el = $('#diagProfiles');
      profiles = el ? JSON.parse(el.textContent) : {};
    } catch (e) { profiles = {}; }
    enhanceSearch();
    renderPipelineBadge(null);
    bindEvents();
    renderDiag(true); // 진단기는 snapshot 없이도 즉시 동작
    loadSnapshot().then(function (ok) {
      if (ok && location.hash === '#diagnose') {
        var d = $('#diagnose');
        if (d && d.scrollIntoView) d.scrollIntoView({ behavior: 'smooth', block: 'start' });
      }
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})();
