(function () {
  const picker = document.getElementById("layout-picker");
  const svg = document.getElementById("controller-svg");
  const titleEl = document.getElementById("layout-title");
  const noteEl = document.getElementById("layout-note");
  const infoEmpty = document.getElementById("info-empty");
  const infoContent = document.getElementById("info-content");
  const infoTitle = document.getElementById("info-title");
  const infoBody = document.getElementById("info-body");

  let selectedEl = null;

  function selectControl(target) {
    if (selectedEl) selectedEl.classList.remove("selected");
    selectedEl = target;
    target.classList.add("selected");

    const type = target.dataset.controlType;
    const name = target.dataset.controlName;
    const brand = target.dataset.brand;

    infoTitle.textContent = name;
    infoBody.textContent = desc(type, brand);
    infoEmpty.hidden = true;
    infoContent.hidden = false;
  }

  svg.addEventListener("click", (e) => {
    const target = e.target.closest(".ctrl");
    if (!target) return;
    selectControl(target);
  });

  function renderLayout(key) {
    const layout = LAYOUTS[key];
    if (!layout) return;

    // Reset info panel + selection when switching layouts.
    selectedEl = null;
    infoEmpty.hidden = false;
    infoContent.hidden = true;

    // Clear and rebuild the SVG.
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    svg.setAttribute("viewBox", layout.viewBox || "0 0 1200 760");
    layout.build(svg);

    titleEl.textContent = layout.title;
    noteEl.textContent = layout.note;

    // Update picker active state.
    [...picker.children].forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.key === key);
    });
  }

  function buildPicker() {
    Object.entries(LAYOUTS).forEach(([key, layout]) => {
      const btn = document.createElement("button");
      btn.textContent = layout.title;
      btn.dataset.key = key;
      btn.addEventListener("click", () => renderLayout(key));
      picker.appendChild(btn);
    });
  }

  buildPicker();
  renderLayout(Object.keys(LAYOUTS)[0]);
})();
