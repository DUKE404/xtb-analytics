// Motyw kolorów. Zwykły skrypt w <head> (nie moduł), żeby ekran nie mignął innym motywem przed startem aplikacji.
// Wybór dotyczy tego urządzenia i przeżywa wylogowanie: "dark" (domyślnie), "light" albo "system".
(function () {
  var KEY = "xtba-theme", media = window.matchMedia ? window.matchMedia("(prefers-color-scheme: light)") : null;
  function choice() { try { return localStorage.getItem(KEY) || "dark"; } catch (e) { return "dark"; } }
  function apply() {
    var c = choice(), theme = c === "system" ? (media && media.matches ? "light" : "dark") : c;
    document.documentElement.dataset.theme = theme;
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.content = theme === "light" ? "#f3f5f7" : "#0c1217";
  }
  window.appTheme = { get: choice, set: function (v) { try { localStorage.setItem(KEY, v); } catch (e) { /* tryb prywatny */ } apply(); } };
  if (media && media.addEventListener) media.addEventListener("change", apply);
  apply();
})();
