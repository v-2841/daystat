// Shows what Yahoo Finance knows about a symbol before it is saved.
(() => {
    const form = document.getElementById("asset-form");
    if (!form) return;

    const symbol = form.querySelector('[name="symbol"]');
    const volatile = form.querySelector('[name="volatile"]');
    const reversed = form.querySelector('[name="show_reversed"]');
    const note = document.getElementById("asset-check");
    let pending = null;

    symbol.addEventListener("change", () => {
        // a slower earlier answer must not describe the current symbol
        pending?.abort();
        if (!symbol.value.trim()) return;
        pending = new AbortController();
        note.textContent = "Спрашиваю Yahoo Finance…";
        const query = new URLSearchParams({ symbol: symbol.value });
        fetch(`${form.dataset.checkUrl}?${query}`, { signal: pending.signal })
            .then((response) => {
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                return response.json();
            })
            .then((data) => {
                note.textContent = data.error || data.found;
                if (data.error) return;
                volatile.checked = data.volatile;
                reversed.checked = data.reversed;
            })
            .catch((error) => {
                if (error.name === "AbortError") return;
                console.error("Не удалось проверить код:", error);
                note.textContent = "Не удалось проверить код";
            });
    });
})();
