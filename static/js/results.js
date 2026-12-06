// The Results page: focus goes to its heading when the page opens, so a keyboard or screen reader user lands
// on the result after "See your results" and not at the top of the page.
(function () {
  var heading = document.getElementById("results-heading");
  if (heading) { heading.focus(); }
})();
