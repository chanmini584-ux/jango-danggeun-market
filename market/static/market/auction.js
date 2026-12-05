// 경매 남은 시간 표시. data-ends(ISO 시각)가 있는 모든 요소를 1초마다 갱신한다.
(function () {
  function format(ms) {
    var s = Math.floor(ms / 1000), d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600),
        m = Math.floor((s % 3600) / 60), sec = s % 60, p = function (n) { return String(n).padStart(2, '0'); };
    return d > 0 ? d + '일 ' + h + '시간' : p(h) + ':' + p(m) + ':' + p(sec);
  }
  function tick() {
    document.querySelectorAll('[data-ends]').forEach(function (el) {
      var left = new Date(el.dataset.ends).getTime() - Date.now();
      var prefix = el.classList.contains('auction-time') ? '남은 시간 ' : '';
      el.textContent = left <= 0 ? '마감 처리 중…' : prefix + format(left);
      el.classList.toggle('urgent', left > 0 && left < 3600000);
    });
  }
  tick();
  setInterval(tick, 1000);
})();
