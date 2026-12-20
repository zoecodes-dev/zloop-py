/* 덱 동작 원본 — 이 파일이 원본, 산출물에 스크립트를 직접 적지 않음.
   DOC-JS:deck 자리표 자리에 build_doc.py 가 끼워 넣는다.

   하는 일 세 가지.
     1. 스케일   1280×720 판을 뷰포트에 맞춰 통째로 축소한다(--k). 인쇄 때는 원본 크기.
     2. 넘김     스크롤 스냅 + 키보드. 슬라이드 번호를 채운다.
     3. 채움률   본문이 넘치거나 빠듯하면 표시한다. 자동으로 줄여주지는 않는다 —
                 글을 줄이라는 신호다. */
(function () {
  var deck = document.querySelector('.deck');
  if (!deck) return;
  var frames = [].slice.call(deck.querySelectorAll('.frame'));
  var slides = frames.map(function (f) { return f.querySelector('.slide'); });

  /* ── 1. 스케일 ───────────────────────────────────────────── */
  function scale() {
    var k = Math.min(window.innerWidth / 1280, window.innerHeight / 720);
    deck.style.setProperty('--k', k);
  }

  /* ── 3. 채움률 ───────────────────────────────────────────── */
  /* 자식들의 아래끝이 본문 상자를 넘는지 측정. 화면 좌표라 스케일이 걸려 있지만
     비율로만 쓰므로 상관없음. */
  function fit() {
    slides.forEach(function (s) {
      if (!s) return;
      var body = s.querySelector('.s-body');
      s.removeAttribute('data-fit');
      if (!body) return;
      s.removeAttribute('data-fill');
      var box = body.getBoundingClientRect();
      if (box.height <= 0) return;

      /* .fill 은 남은 높이를 다 쓰라고 준 칸. 꽉 찬 게 정상이므로 "빠듯"에서 뺌. */
      var stretched = false;
      [].forEach.call(body.children, function (c) {
        if (c.classList.contains('fill')) stretched = true;
      });

      /* 넘침은 두 가지.
         (가) 안 자르는 칸이 아래로 밀고 나감 → 자리(rect)가 본문 상자 밖으로 나간다.
         (나) 자르는 칸(.panel 등) 안에서 잘림 → 자리는 멀쩡하고 속만 넘친다.
         둘 다 봐야 한다. 안 자르는 칸의 scrollHeight 는 글자 높이 반올림으로
         몇 px 씩 커지므로 (나) 판정에 쓰지 않는다. */
      var bottom = 0, clipped = false;
      [].forEach.call(body.querySelectorAll('*'), function (el) {
        if (el.closest('.notes')) return;
        var b = el.getBoundingClientRect();
        if (b.height > 0) bottom = Math.max(bottom, b.bottom - box.top);
        if (el.clientHeight > 0
            && getComputedStyle(el).overflowY !== 'visible'
            && el.scrollHeight > el.clientHeight + 1) clipped = true;
      });

      var r = bottom / box.height;
      s.setAttribute('data-fill', Math.round(r * 100));   /* 확인용 — 화면에 안 보임 */
      if (clipped || r > 1.005) s.setAttribute('data-fit', 'over');
      else if (!stretched && r > 0.94) s.setAttribute('data-fit', 'tight');
    });
  }

  /* ── 2. 번호 · 넘김 ──────────────────────────────────────── */
  var total = frames.length;
  frames.forEach(function (f, i) {
    var n = f.querySelector('.s-num');
    if (n && !n.textContent.trim()) n.textContent = (i + 1) + ' / ' + total;
  });

  var at = 0;
  function go(i) {
    at = Math.max(0, Math.min(total - 1, i));
    frames[at].scrollIntoView({ behavior: 'smooth', block: 'start' });
    paint();
  }
  function paint() {
    var n = document.querySelector('.deck-hud .num');
    if (n) n.textContent = (at + 1) + ' / ' + total;
  }

  if ('IntersectionObserver' in window) {
    var io = new IntersectionObserver(function (es) {
      es.forEach(function (e) {
        if (e.isIntersecting) { at = frames.indexOf(e.target); paint(); }
      });
    }, { threshold: 0.55 });
    frames.forEach(function (f) { io.observe(f); });
  }

  var NEXT = ['ArrowRight', 'ArrowDown', 'PageDown', ' ', 'Enter'];
  var PREV = ['ArrowLeft', 'ArrowUp', 'PageUp', 'Backspace'];
  document.addEventListener('keydown', function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (NEXT.indexOf(e.key) >= 0) { e.preventDefault(); go(at + 1); }
    else if (PREV.indexOf(e.key) >= 0) { e.preventDefault(); go(at - 1); }
    else if (e.key === 'Home') { e.preventDefault(); go(0); }
    else if (e.key === 'End') { e.preventDefault(); go(total - 1); }
    else if (e.key === 'n' || e.key === 'ㅜ') { deck.classList.toggle('show-notes'); fit(); }
    else if (e.key === 'f' || e.key === 'ㄹ') {
      if (document.fullscreenElement) document.exitFullscreen();
      else document.documentElement.requestFullscreen();
    }
  });

  /* 주소 뒤에 ?notes 를 붙이면 발표자 노트를 켠 채로 열림 */
  if (/[?&]notes\b/.test(location.search)) deck.classList.add('show-notes');

  var hud = document.querySelector('.deck-hud');
  if (hud) {
    var p = hud.querySelector('[data-go="prev"]');
    var x = hud.querySelector('[data-go="next"]');
    if (p) p.addEventListener('click', function () { go(at - 1); });
    if (x) x.addEventListener('click', function () { go(at + 1); });
  }

  /* ── 실행 ────────────────────────────────────────────────── */
  function all() { scale(); fit(); }
  window.addEventListener('resize', all);
  window.addEventListener('load', all);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(all);
  all();
  paint();
})();
