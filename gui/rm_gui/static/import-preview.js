/* The mapping page's live preview: the form as it stands is posted to the
   preview route and its fragment swapped in, as pdf-import.js does for a
   PDF's extraction. Only the latest answer is shown: a large sheet can answer
   after a newer, quicker request. */
(function () {
  "use strict";

  document.addEventListener("DOMContentLoaded", function () {
    var container = document.getElementById("import-preview");
    var form = document.getElementById("import-mapping-form");
    if (!container || !form) return; // not the mapping page

    var timer = null;
    var latest = 0;

    function refresh() {
      var ticket = ++latest;
      container.setAttribute("aria-busy", "true");
      fetch(container.dataset.previewUrl, { method: "POST", body: new FormData(form), headers: { Accept: "text/html" } })
        .then(function (r) { return r.text(); })
        .then(function (html) {
          if (ticket === latest) container.innerHTML = html;
        })
        .catch(function () {
          if (ticket === latest) {
            container.innerHTML = '<p class="text-danger mb-0">Preview failed — the import itself is not affected.</p>';
          }
        })
        .finally(function () {
          if (ticket === latest) container.removeAttribute("aria-busy");
        });
    }

    function schedule() {
      clearTimeout(timer);
      timer = setTimeout(refresh, 400);
    }

    form.addEventListener("input", schedule);
    form.addEventListener("change", schedule);
    refresh();
  });
})();
