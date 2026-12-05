// 경매 상세: 웹소켓으로 현재가를 실시간 반영하고, 입찰을 fetch로 보낸다.
(function () {
  var box = document.getElementById('auction');
  if (!box) return;
  var me = Number(box.dataset.me) || null, unit = Number(box.dataset.unit);
  var $ = function (id) { return document.getElementById(id); };
  var won = function (n) { return Number(n).toLocaleString('ko-KR') + '원'; };
  var form = $('bid-form'), amount = $('bid-amount'), msg = $('bid-msg'), topNote = $('top-note');
  var wasTop = !!(topNote && !topNote.hidden);
  var reloading = false;

  function reloadOnce() { if (!reloading) { reloading = true; setTimeout(function () { location.reload(); }, 1200); } }

  function say(text, ok) {
    if (!msg) return;
    msg.textContent = text;
    msg.className = 'bid-msg ' + (ok ? 'ok' : 'bad');
  }

  function render(state) {
    $('current-price').textContent = won(state.current_price);
    $('bid-count').textContent = state.bid_count;
    $('price-label').textContent = state.bid_count ? '현재 최고가' : '시작가';
    if ($('min-bid')) $('min-bid').textContent = state.min_next_bid.toLocaleString('ko-KR');
    var countdown = $('countdown');
    if (countdown && state.ends_at) countdown.dataset.ends = state.ends_at;   // 마감 연장 반영
    var list = $('bid-list');
    list.innerHTML = '';
    if (!state.bids.length) {
      var empty = document.createElement('li'); empty.className = 'empty-bid';
      empty.textContent = '아직 입찰이 없어요. 첫 입찰자가 되어보세요.'; list.appendChild(empty);
    }
    state.bids.forEach(function (b) {
      var li = document.createElement('li'), who = document.createElement('span'), t = document.createElement('small'), a = document.createElement('strong');
      who.textContent = (b.bidder_id === me ? '나' : b.name) + ' '; t.textContent = b.time; who.appendChild(t);
      a.textContent = won(b.amount); li.append(who, a); list.appendChild(li);
    });
    var isTop = me !== null && state.top_bidder_id === me;
    if (topNote) topNote.hidden = !isTop;
    if ($('bid-submit')) $('bid-submit').disabled = isTop;   // 내가 최고가면 다시 입찰할 수 없다
    if (wasTop && !isTop) say('다른 이웃이 더 높은 금액으로 입찰했어요.', false);
    wasTop = isTop;
    if (amount) {
      amount.min = state.min_next_bid;
      if (Number(amount.value) < state.min_next_bid) amount.value = state.min_next_bid;
    }
    if (state.settled) reloadOnce();
  }

  // ---- 실시간 연결 (끊기면 다시 연결) ----
  var live = $('live-state');
  function connect() {
    var socket = new WebSocket((location.protocol === 'https:' ? 'wss' : 'ws') + '://' + location.host + '/ws/auction/' + box.dataset.product + '/');
    socket.onopen = function () { if (live) live.textContent = '· 실시간 연결됨'; };
    socket.onmessage = function (e) { render(JSON.parse(e.data)); };
    socket.onclose = function () { if (live) live.textContent = '· 연결이 끊겨 다시 연결하는 중'; if (!reloading) setTimeout(connect, 2000); };
  }
  connect();

  // 보조 확인: 웹소켓은 같은 서버 프로세스의 입찰만 즉시 받는다.
  // 다른 프로세스(예: 시연용 simulate_bids)나 끊긴 연결도 4초 안에 따라잡는다.
  setInterval(function () {
    if (reloading) return;
    fetch(box.dataset.stateUrl, { headers: { 'Accept': 'application/json' } })
      .then(function (r) { return r.json(); }).then(render).catch(function () {});
  }, 4000);

  // 마감 시각이 지나면 서버가 낙찰을 처리하도록 새로고침한다.
  setInterval(function () {
    var c = $('countdown');
    if (c && c.dataset.ends && new Date(c.dataset.ends).getTime() <= Date.now()) reloadOnce();
  }, 1000);

  if (!form) return;
  form.querySelectorAll('[data-add]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      amount.value = (Number(amount.value) || Number(amount.min)) + unit * Number(btn.dataset.add);
    });
  });
  form.addEventListener('submit', function (e) {
    e.preventDefault();
    var button = $('bid-submit'); button.disabled = true;
    fetch(form.action, {
      method: 'POST',
      headers: { 'Accept': 'application/json', 'Content-Type': 'application/x-www-form-urlencoded', 'X-CSRFToken': form.querySelector('[name=csrfmiddlewaretoken]').value },
      body: new URLSearchParams({ amount: amount.value })
    }).then(function (r) { return r.json(); })
      .then(function (data) { say(data.message, data.ok); })
      .catch(function () { say('입찰하지 못했어요. 잠시 후 다시 시도해 주세요.', false); })
      .finally(function () { button.disabled = !!(topNote && !topNote.hidden); });
  });
})();
