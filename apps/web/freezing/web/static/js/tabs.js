// Keep the shown tab in the URL hash, so a tab can be bookmarked or shared.
// Loaded after each page's own scripts, so their shown.bs.tab handlers see
// the tab the hash restores.
$(function () {
  const tabs = [...document.querySelectorAll('[data-bs-toggle="tab"]')];
  const show = () => {
    const tab = tabs.find((t) => t.getAttribute("href") === location.hash);
    if (tab) bootstrap.Tab.getOrCreateInstance(tab).show();
  };
  tabs.forEach((tab) =>
    tab.addEventListener("shown.bs.tab", () =>
      history.replaceState(null, "", tab.getAttribute("href")),
    ),
  );
  window.addEventListener("hashchange", show);
  show();
});
