/* Interactividad ligera + respaldo progresivo cuando HTMX CDN no está disponible */
document.addEventListener("DOMContentLoaded", () => {
  // 1. Selector rápido de fecha mediante chips en /agendar/
  document.addEventListener("click", (event) => {
    const chip = event.target.closest("[data-pick-date]");
    if (!chip) return;
    const dateInput = document.querySelector("#id_date");
    if (!dateInput) return;
    dateInput.value = chip.getAttribute("data-pick-date");
    document.querySelectorAll("[data-pick-date]").forEach((el) => el.classList.remove("is-selected"));
    chip.classList.add("is-selected");
    dateInput.dispatchEvent(new Event("change", { bubbles: true }));
  });

  // 2. Respaldo fetch local para carga dinámica de horarios si window.htmx no cargó (offline)
  const serviceSelect = document.querySelector("#id_service");
  const dateInput = document.querySelector("#id_date");
  const slotsContainer = document.querySelector("#slots-container");

  async function refreshSlotsFallback() {
    if (window.htmx || !serviceSelect || !dateInput || !slotsContainer) return;
    const endpoint = slotsContainer.getAttribute("data-slots-url");
    if (!endpoint) return;
    const params = new URLSearchParams({
      service: serviceSelect.value,
      date: dateInput.value,
    });
    const resp = await fetch(`${endpoint}?${params.toString()}`, {
      headers: { "HX-Request": "true" },
    });
    if (resp.ok) {
      slotsContainer.innerHTML = await resp.text();
    }
  }

  if (serviceSelect && dateInput && slotsContainer) {
    serviceSelect.addEventListener("change", refreshSlotsFallback);
    dateInput.addEventListener("change", refreshSlotsFallback);
  }

  // 3. Toggle campos hora inicio/fin cuando se marca "Día completo" en bloqueos de horario
  const fullDayCheckbox = document.querySelector("#id_is_full_day");
  const timeFieldsWrap = document.querySelector("[data-block-time-fields]");
  if (fullDayCheckbox && timeFieldsWrap) {
    const syncVisibility = () => {
      timeFieldsWrap.style.display = fullDayCheckbox.checked ? "none" : "";
    };
    fullDayCheckbox.addEventListener("change", syncVisibility);
    syncVisibility();
  }
});

