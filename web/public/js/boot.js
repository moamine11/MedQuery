// Runs before first paint: apply saved theme + language direction (avoids a flash).
(function () {
  var d = document.documentElement;
  var th = localStorage.getItem('dalil.theme');
  d.dataset.theme = th === 'light' || th === 'dark' ? th : 'dark';
  var l = localStorage.getItem('dalil.lang');
  if (!l) { var n = (navigator.language || 'en').slice(0, 2); l = ['en', 'fr', 'ar'].indexOf(n) >= 0 ? n : 'en'; }
  d.lang = l; d.dir = l === 'ar' ? 'rtl' : 'ltr';
})();
