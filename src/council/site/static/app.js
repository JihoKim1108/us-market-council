(function () {
  "use strict";
  var calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  function selectAgent(id, scroll) {
    document.querySelectorAll("[data-agent-panel]").forEach(function (p) {
      p.classList.toggle("active", p.getAttribute("data-agent-panel") === id);
    });
    document.querySelectorAll(".srow").forEach(function (r) { r.classList.toggle("selected", r.dataset.agent === id); });
    document.querySelectorAll(".chip-btn").forEach(function (b) { b.classList.toggle("active", b.dataset.agent === id); });
    if (scroll) { var el = document.getElementById("sec-agent-detail"); if (el) el.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" }); }
  }
  document.querySelectorAll(".srow").forEach(function (r) { r.addEventListener("click", function () { selectAgent(r.dataset.agent, true); }); });
  document.querySelectorAll(".chip-btn").forEach(function (b) { b.addEventListener("click", function () { selectAgent(b.dataset.agent, false); }); });
  var first = document.querySelector(".srow");
  if (first) selectAgent(first.dataset.agent, false);

  function selectThread(id, scroll) {
    document.querySelectorAll(".thread-btn").forEach(function (x) { x.classList.toggle("active", x.dataset.thread === id); });
    document.querySelectorAll("[data-thread-panel]").forEach(function (p) {
      p.classList.toggle("active", p.getAttribute("data-thread-panel") === id);
    });
    if (scroll) { var el = document.getElementById("sec-compare"); if (el) el.scrollIntoView({ behavior: calm ? "auto" : "smooth", block: "start" }); }
  }
  document.querySelectorAll(".thread-btn").forEach(function (b) { b.addEventListener("click", function () { selectThread(b.dataset.thread, false); }); });
  document.querySelectorAll(".to-thread").forEach(function (l) {
    l.addEventListener("click", function (ev) {
      ev.preventDefault();
      selectThread(l.dataset.thread, true);
    });
  });
  document.querySelectorAll(".map-agent").forEach(function (b) { b.addEventListener("click", function () { selectThread(b.dataset.thread, true); }); });

  // 토론이 별도 페이지로 옮겨 가기 전의 주소(#sec-compare, #agent-marks …)를 새 페이지의 같은 위치로 보낸다.
  function route(first) {
    var id = decodeURIComponent((window.location.hash || "").slice(1));
    if (!id) return;
    if (document.querySelector('[data-agent-panel="' + id.replace(/^agent-/, "") + '"]') && /^agent-/.test(id)) { selectAgent(id.slice(6), true); return; }
    if (!first) return;
    // 메인 페이지에서 다른 페이지로 옮긴 위치: 같은 id의 링크가 새 주소를 들고 있다.
    var moved = document.querySelector('.us-old-links a[id="' + id.replace(/[^a-z0-9-]/gi, "") + '"]');
    var debate = document.querySelector(".us-old-links a[href]");
    if (moved) window.location.replace(moved.getAttribute("href"));
    else if (debate && /^agent-[a-z]+$/.test(id)) window.location.replace(debate.getAttribute("href").split("#")[0] + "#" + id);
  }
  route(true);
  window.addEventListener("hashchange", function () { route(false); });

})();
