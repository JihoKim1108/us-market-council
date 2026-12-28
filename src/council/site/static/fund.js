(function () {
  "use strict";
  // 내 금액 계산기: 이 브라우저 안에서만 계산하고 저장한다.
  var box = document.getElementById("sec-calc");
  if (box) {
    var mix = JSON.parse(box.getAttribute("data-mix")), out = box.querySelector(".fund-out"), KEY = "us.fund.holdings.v1";
    var inputs = Array.prototype.slice.call(box.querySelectorAll("input[data-asset]"));
    var fmt = function (n) { return Math.round(n).toLocaleString("ko-KR"); };
    var read = function (el) { return parseFloat(el.value.replace(/[^0-9.]/g, "")) || 0; };
    var save = function (h) { try { if (h) localStorage.setItem(KEY, JSON.stringify(h)); else localStorage.removeItem(KEY); } catch (e) { /* 저장이 막힌 브라우저 */ } };
    var draw = function (keep) {
      var have = {}, total = 0;
      inputs.forEach(function (el) { have[el.dataset.asset] = read(el); total += have[el.dataset.asset]; });
      if (keep) save(total ? have : null);
      out.textContent = "";
      if (!total) return;
      var t = document.createElement("table"), far = mix.some(function (m) { return Math.abs(have[m.id] / total - m.w) >= 0.05; });
      var p = document.createElement("p");
      p.textContent = "합계 " + fmt(total) + "만원" + (far ? "" : ". 모든 자산이 목표와 5%p 안쪽이라 지금은 옮기지 않아도 됩니다.");
      out.appendChild(p);
      if (!far) return;
      mix.forEach(function (m) {
        var d = m.w * total - have[m.id], r = t.insertRow(), h = document.createElement("th");
        h.scope = "row"; h.textContent = m.label; r.appendChild(h);
        r.insertCell().textContent = "목표 " + fmt(m.w * total) + "만원";
        r.insertCell().textContent = Math.abs(d) < 0.5 ? "그대로" : fmt(Math.abs(d)) + "만원 " + (d > 0 ? "늘리기" : "줄이기");
      });
      out.appendChild(t);
    };
    try { var s = JSON.parse(localStorage.getItem(KEY) || "null"); if (s) inputs.forEach(function (el) { if (s[el.dataset.asset]) el.value = fmt(s[el.dataset.asset]); }); } catch (e) { /* 무시 */ }
    inputs.forEach(function (el) {
      el.addEventListener("input", function () { draw(true); });
      el.addEventListener("blur", function () { var v = read(el); el.value = v ? fmt(v) : ""; });
    });
    draw(false);
  }
  // 그래프: 가장 가까운 달의 값을 보여 준다.
  document.querySelectorAll(".fund-chart").forEach(function (fig) {
    var d = JSON.parse(fig.querySelector("script").textContent), svg = fig.querySelector("svg"), x = fig.querySelector(".fx"), tip = fig.querySelector(".fund-tip");
    var span = d.t[d.t.length - 1] || 1, at = d.t.length - 1;
    function show(i) {
      at = Math.max(0, Math.min(d.t.length - 1, i));
      var px = d.x[0] + (d.x[1] - d.x[0]) * d.t[at] / span, r = svg.getBoundingClientRect(), left = px / 720 * r.width;
      x.setAttribute("x1", px); x.setAttribute("x2", px); x.removeAttribute("hidden"); tip.hidden = false; tip.textContent = "";
      var b = document.createElement("b"); b.textContent = d.d[at]; tip.appendChild(b);
      d.names.forEach(function (n, k) { var l = document.createElement("div"), c = document.createElement("i"); c.className = d.cls[k]; l.appendChild(c); l.appendChild(document.createTextNode(n + " " + d.v[k][at])); tip.appendChild(l); });
      tip.style.left = (left > r.width / 2 ? left - tip.offsetWidth - 10 : left + 10) + "px";
    }
    function hide() { x.setAttribute("hidden", ""); tip.hidden = true; }
    svg.setAttribute("tabindex", "0");
    svg.addEventListener("pointermove", function (e) {
      var r = svg.getBoundingClientRect(), m = ((e.clientX - r.left) / r.width * 720 - d.x[0]) / (d.x[1] - d.x[0]) * span, lo = 0, hi = d.t.length - 1;
      while (lo < hi) { var mid = (lo + hi) >> 1; if (d.t[mid] < m) lo = mid + 1; else hi = mid; }
      show(lo);
    });
    svg.addEventListener("pointerleave", hide); svg.addEventListener("focus", function () { show(at); }); svg.addEventListener("blur", hide);
    svg.addEventListener("keydown", function (e) { if (e.key === "ArrowLeft") { show(at - 1); e.preventDefault(); } if (e.key === "ArrowRight") { show(at + 1); e.preventDefault(); } });
  });
})();
