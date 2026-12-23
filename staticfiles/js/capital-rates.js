// Current exchange rates on the capital page: they load after the page itself.
(() => {
    const card = document.getElementById("current-rates");
    if (!card) return;

    const rows = [...card.querySelectorAll("[data-asset]")];
    const show = (row, text, note) => {
        const value = row.querySelector("[data-rate-value]");
        value.textContent = text;
        value.classList.remove("skeleton");
        row.querySelector("[data-rate-note]").textContent = note;
    };

    const query = new URLSearchParams();
    rows.forEach((row) => query.append("asset", row.dataset.asset));
    fetch(`${card.dataset.ratesUrl}?${query}`)
        .then((response) => {
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            return response.json();
        })
        .then(({ rates }) => {
            rows.forEach((row) => {
                const rate = rates[row.dataset.asset];
                show(row, rate.text || "—", rate.note || rate.error);
            });
        })
        .catch((error) => {
            console.error("Не удалось получить курсы:", error);
            rows.forEach((row) => show(row, "—", "Не удалось загрузить"));
        })
        .finally(() => card.setAttribute("aria-busy", "false"));
})();
