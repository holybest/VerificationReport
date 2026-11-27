// 상세 페이지 동작. JS 가 없어도 내용은 모두 보인다(탭은 모두 펼쳐지고 필터만 동작하지 않는다).
(function () {
  "use strict";
  function all(root, sel) { return Array.prototype.slice.call(root.querySelectorAll(sel)); }

  // ---- 필터: 각 filter-bar 는 가장 가까운 [data-filter-scope] (없으면 문서) 안에서만 동작 ----
  all(document, "[data-filter-root]").forEach(function (root) {
    var scope = root.closest("[data-filter-scope]") || document;
    var text = root.querySelector("[data-filter-text]");
    var boxes = all(root, "[data-filter-key]");
    var rows = all(scope, "[data-row]");
    var groups = all(scope, "[data-group]").reverse(); // 안쪽 묶음부터
    var empty = scope.querySelector("[data-filter-empty]");

    function apply() {
      var q = text.value.trim().toLowerCase();
      var allowed = {};
      boxes.forEach(function (b) {
        var key = b.getAttribute("data-filter-key");
        allowed[key] = allowed[key] || {};
        allowed[key][b.value] = b.checked;
      });
      var shown = 0;
      rows.forEach(function (row) {
        var ok = !q || (row.getAttribute("data-text") || "").indexOf(q) !== -1;
        Object.keys(allowed).forEach(function (key) {
          var v = row.getAttribute("data-" + key);
          if (v !== null && allowed[key][v] === false) ok = false;
        });
        row.hidden = !ok;
        if (ok) shown++;
      });
      groups.forEach(function (g) {
        if (!g.querySelector("[data-row]")) return; // 행이 없는 묶음(함수 정보 없음)은 그대로 둔다
        g.hidden = !g.querySelector("[data-row]:not([hidden])");
      });
      if (empty) empty.hidden = shown !== 0;
    }

    text.addEventListener("input", apply);
    boxes.forEach(function (b) { b.addEventListener("change", apply); });
    all(root, "[data-expand]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        var open = btn.getAttribute("data-expand") === "open";
        groups.forEach(function (g) { g.open = open; });
      });
    });
  });

  // ---- 탭: 주소의 #id 를 따르고, 없으면 첫 탭 ----
  all(document, "[data-tabs]").forEach(function (bar) {
    var tabs = all(bar, "[data-tab]");
    var panels = tabs.map(function (t) {
      return document.querySelector('[data-tab-panel="' + t.getAttribute("data-tab") + '"]');
    });
    function show(id) {
      tabs.forEach(function (t, i) {
        var on = t.getAttribute("data-tab") === id;
        t.classList.toggle("active", on);
        t.setAttribute("aria-selected", on ? "true" : "false");
        if (panels[i]) panels[i].hidden = !on;
      });
    }
    tabs.forEach(function (t) {
      t.addEventListener("click", function (e) {
        e.preventDefault();
        show(t.getAttribute("data-tab"));
        if (history.replaceState) history.replaceState(null, "", "#" + t.getAttribute("data-tab"));
      });
    });
    var initial = location.hash.slice(1);
    var known = tabs.some(function (t) { return t.getAttribute("data-tab") === initial; });
    if (tabs.length) show(known ? initial : tabs[0].getAttribute("data-tab"));
  });
})();
