(function () {
  "use strict";
  var tabs = document.querySelectorAll(".tab");
  tabs.forEach(function (t) {
    t.addEventListener("click", function () {
      tabs.forEach(function (x) { x.classList.remove("active"); x.setAttribute("aria-selected", "false"); });
      document.querySelectorAll(".panel").forEach(function (p) { p.classList.remove("active"); });
      t.classList.add("active"); t.setAttribute("aria-selected", "true");
      var p = document.getElementById(t.getAttribute("aria-controls"));
      if (p) p.classList.add("active");
    });
  });

  function selectAgent(id, scroll) {
    document.querySelectorAll("[data-agent-panel]").forEach(function (p) {
      p.classList.toggle("active", p.getAttribute("data-agent-panel") === id);
    });
    document.querySelectorAll(".srow").forEach(function (r) { r.classList.toggle("selected", r.dataset.agent === id); });
    document.querySelectorAll(".chip-btn").forEach(function (b) { b.classList.toggle("active", b.dataset.agent === id); });
    if (scroll) { var el = document.getElementById("sec-agent-detail"); if (el) el.scrollIntoView({ behavior: "smooth", block: "start" }); }
  }
  document.querySelectorAll(".srow").forEach(function (r) { r.addEventListener("click", function () { selectAgent(r.dataset.agent, true); }); });
  document.querySelectorAll(".chip-btn").forEach(function (b) { b.addEventListener("click", function () { selectAgent(b.dataset.agent, false); }); });
  var first = document.querySelector(".srow");
  if (first) selectAgent(first.dataset.agent, false);

  document.querySelectorAll("a.anchor-link").forEach(function (a) {
    a.addEventListener("click", function () { var d = document.querySelector("details.all-anchors"); if (d) d.open = true; });
  });

  function selectThread(id, scroll) {
    document.querySelectorAll(".thread-btn").forEach(function (x) { x.classList.toggle("active", x.dataset.thread === id); });
    document.querySelectorAll("[data-thread-panel]").forEach(function (p) {
      p.classList.toggle("active", p.getAttribute("data-thread-panel") === id);
    });
    if (scroll) { var el = document.getElementById("sec-compare"); if (el) el.scrollIntoView({ behavior: "smooth", block: "start" }); }
  }
  document.querySelectorAll(".thread-btn").forEach(function (b) { b.addEventListener("click", function () { selectThread(b.dataset.thread, false); }); });
  document.querySelectorAll(".to-thread").forEach(function (l) {
    l.addEventListener("click", function (ev) {
      ev.preventDefault();
      var t = document.getElementById("tab-compare"); if (t) t.click();
      selectThread(l.dataset.thread, true);
    });
  });
  document.querySelectorAll(".map-agent").forEach(function (b) { b.addEventListener("click", function () { selectThread(b.dataset.thread, true); }); });

  document.querySelectorAll(".to-tab").forEach(function (l) {
    l.addEventListener("click", function (ev) {
      ev.preventDefault();
      var t = document.getElementById(l.dataset.tab); if (t) { t.click(); t.scrollIntoView({ behavior: "smooth", block: "start" }); }
    });
  });

  var share = document.getElementById("share-link");
  if (share) {
    share.addEventListener("click", function () {
      var st = document.getElementById("copy-status");
      var url = location.href.split("#")[0];
      if (navigator.share) {
        navigator.share({ title: document.title, url: url }).catch(function () {});
      } else if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(url).then(function () { if (st) st.textContent = "링크를 복사했습니다."; },
          function () { if (st) st.textContent = "복사에 실패했습니다. 주소창의 링크를 복사하세요."; });
      }
    });
  }

  var btn = document.getElementById("copy-summary");
  var md = document.getElementById("summary-md");
  var status = document.getElementById("copy-status");
  if (btn && md) {
    btn.addEventListener("click", function () {
      var text = md.textContent;
      function done(ok) { if (status) status.textContent = ok ? "마크다운 요약을 복사했습니다." : "복사에 실패했습니다. 브라우저 권한을 확인하세요."; }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(false); });
      } else {
        var ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select();
        try { done(document.execCommand("copy")); } catch (e) { done(false); } document.body.removeChild(ta);
      }
    });
  }
})();
