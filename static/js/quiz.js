// The quiz page helpers (EXPERIENCE, Interaction Primitives): "Check answer" is enabled when an option is
// chosen, and after each swap focus moves to the result line (or the question) so it is read once.
(function () {
  function prepare() {
    var form = document.querySelector("form[data-quiz-answer]");
    if (!form) { return; }
    var check = form.querySelector("[data-check]");
    var hint = form.querySelector("[data-choose-hint]");
    function update() {
      var chosen = form.querySelector("input[name=choice]:checked");
      check.disabled = !chosen;
      if (hint) { hint.hidden = !!chosen; }
    }
    form.addEventListener("change", update);
    update();
  }
  function moveFocus() {
    var target = document.getElementById("quiz-result") || document.getElementById("quiz-question");
    if (target) { target.focus(); }
  }
  function afterSwap(event) {
    if (!document.getElementById("quiz-panel")) { return; }
    prepare();
    var issuer = event.detail && event.detail.requestConfig && event.detail.requestConfig.elt;
    var polled = issuer && issuer.hasAttribute && issuer.hasAttribute("data-poll");
    // The 3 second poll must not take focus while the questions are still being made.
    if (polled && document.querySelector("[data-poll]")) { return; }
    moveFocus();
  }
  prepare();
  document.body.addEventListener("htmx:afterSwap", afterSwap);
})();
