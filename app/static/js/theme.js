// The theme switch (docs/design.md §3, §6): Auto -> Light -> Dark.
//
// Loaded in <head>, before the page is drawn, so a stored choice applies on
// the first paint instead of flashing the other theme. "Auto" removes
// data-theme from <html>, and the stylesheet's color-scheme follows the
// system; "light" or "dark" pins it.
//
// The choice is kept in this browser's localStorage and never sent anywhere.
// localStorage can be edited by anyone, so only the exact values below are
// accepted, and text is set with textContent, never as HTML.
(function () {
  "use strict";

  var KEY = "theme";
  var CHOICES = ["auto", "light", "dark"];
  var LABELS = { auto: "Auto", light: "Light", dark: "Dark" };
  var root = document.documentElement;

  function stored() {
    try {
      var value = localStorage.getItem(KEY);
      return value === "light" || value === "dark" ? value : "auto";
    } catch (error) {
      return "auto"; // storage blocked (private mode, settings): follow the system
    }
  }

  function remember(choice) {
    try {
      if (choice === "auto") {
        localStorage.removeItem(KEY);
      } else {
        localStorage.setItem(KEY, choice);
      }
    } catch (error) {
      // Can't store it: the choice still applies until the page is left.
    }
  }

  function apply(choice) {
    if (choice === "auto") {
      delete root.dataset.theme;
    } else {
      root.dataset.theme = choice;
    }
  }

  var current = stored();
  apply(current);

  document.addEventListener("DOMContentLoaded", function () {
    var button = document.querySelector("[data-theme-switch]");
    if (!button) {
      return;
    }
    var label = button.querySelector("[data-theme-label]");

    function show(choice) {
      button.dataset.choice = choice;
      label.textContent = LABELS[choice];
    }

    show(current);
    button.hidden = false;
    button.addEventListener("click", function () {
      current = CHOICES[(CHOICES.indexOf(current) + 1) % CHOICES.length];
      remember(current);
      apply(current);
      show(current);
    });
  });
})();
