// The import review page: Apply waits until every conflict has a choice
// (the server refuses an undecided one anyway), and the plain changes can be
// ticked or unticked all at once.
(function () {
  "use strict";

  var form = document.querySelector("form[data-review-form]");
  if (!form) return;
  var apply = form.querySelector("[data-apply]");
  var conflicts = form.querySelectorAll("[data-conflict]");

  function refresh() {
    apply.disabled = Array.prototype.some.call(conflicts, function (row) {
      return !row.querySelector("input[type=radio]:checked");
    });
  }

  form.addEventListener("change", refresh);
  form.querySelectorAll("[data-tick-all]").forEach(function (button) {
    button.addEventListener("click", function () {
      form.querySelectorAll("input[name=take]").forEach(function (box) {
        box.checked = button.dataset.tickAll === "1";
      });
    });
  });
  refresh();
})();
