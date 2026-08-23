(function () {
  var shell = document.querySelector(".admin-shell");
  if (!shell) return;

  // Desktop collapse — persisted so it doesn't reset on every navigation.
  var collapseBtn = document.getElementById("sidebarCollapseBtn");
  var COLLAPSE_KEY = "htsSidebarCollapsed";
  if (localStorage.getItem(COLLAPSE_KEY) === "1") {
    shell.classList.add("sidebar-collapsed");
  }
  if (collapseBtn) {
    collapseBtn.addEventListener("click", function () {
      var collapsed = shell.classList.toggle("sidebar-collapsed");
      localStorage.setItem(COLLAPSE_KEY, collapsed ? "1" : "0");
    });
  }

  // Mobile slide-out menu.
  var mobileBtn = document.getElementById("sidebarMobileBtn");
  var overlay = document.querySelector(".sidebar-overlay");
  function closeMobile() { shell.classList.remove("sidebar-mobile-open"); }
  if (mobileBtn) {
    mobileBtn.addEventListener("click", function () {
      shell.classList.toggle("sidebar-mobile-open");
    });
  }
  if (overlay) {
    overlay.addEventListener("click", closeMobile);
  }
  window.addEventListener("resize", function () {
    if (window.innerWidth > 760) closeMobile();
  });
})();
