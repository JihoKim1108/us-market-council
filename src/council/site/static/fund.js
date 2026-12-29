(function () {
  "use strict";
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
