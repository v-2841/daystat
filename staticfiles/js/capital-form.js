// The capital record form: rows of holdings, exchange rates, live totals.
(() => {
    const form = document.getElementById("snapshot-form");
    if (!form) return;

    const assets = JSON.parse(
        document.getElementById("capital-assets").textContent
    );
    const list = document.getElementById("holdings");
    const template = document.getElementById("holding-template");
    const count = form.querySelector('[name="holdings-TOTAL_FORMS"]');
    const ratesCard = document.getElementById("rates");
    const status = document.getElementById("rates-status");
    const loadButton = document.getElementById("rates-load");

    const field = (row, name) => row.querySelector(`[name$="-${name}"]`);
    const rows = () =>
        [...list.querySelectorAll("[data-holding]")].filter((row) => !row.hidden);
    const rateBlock = (id) => form.querySelector(`[data-rate="${id}"]`);

    // «1 500 000,5» and «1500000.5» are the same number, as on the server
    const parse = (text) => {
        const clean = text.replace(/\s/g, "").replace(",", ".");
        return clean === "" ? NaN : Number(clean);
    };

    const usd = (value) => {
        const rounded = Math.round(Math.abs(value));
        const digits = rounded
            .toString()
            .replace(/\B(?=(\d{3})+$)/g, "\u202f");
        return `${value < 0 && rounded ? "−" : ""}$${digits}`;
    };

    // dollars for one unit, NaN while the rate is unknown
    const price = (id) => {
        const asset = assets[id];
        if (asset.dollar) return 1;
        const rate = parse(rateBlock(id).querySelector("input").value);
        if (!(rate > 0)) return NaN;
        return asset.perDollar ? 1 / rate : rate;
    };

    const refresh = () => {
        const used = new Set(rows().map((row) => field(row, "asset").value));
        form.querySelectorAll("[data-rate]").forEach((block) => {
            block.hidden = !used.has(block.dataset.rate);
            // a disabled field is not sent, so an old value cannot fail
            block.querySelector("input").disabled = block.hidden;
        });
        ratesCard.hidden = !form.querySelector("[data-rate]:not([hidden])");

        let total = 0;
        let stable = 0;
        rows().forEach((row) => {
            const id = field(row, "asset").value;
            const amount = parse(field(row, "amount").value);
            const label = row.querySelector("[data-holding-dollars]");
            if (Number.isNaN(amount) || !id) {
                label.textContent = "";
                return;
            }
            const sign = field(row, "kind").value === "owed" ? -1 : 1;
            const dollars = amount ? sign * amount * price(id) : 0;
            label.textContent = Number.isNaN(dollars)
                ? "нет курса"
                : `≈ ${usd(dollars)}`;
            // one unknown rate makes the whole total unknown
            total += dollars;
            if (!assets[id].volatile) stable += dollars;
        });
        const show = (id, value) => {
            document.getElementById(id).textContent = Number.isNaN(value)
                ? "—"
                : usd(value);
        };
        show("total-all", total);
        show("total-stable", stable);
    };

    // ------------------------------------------------------------- rows
    document.getElementById("holding-add").addEventListener("click", () => {
        const holder = document.createElement("div");
        holder.innerHTML = template.innerHTML.replaceAll("__prefix__", count.value);
        const row = holder.firstElementChild;
        list.append(row);
        count.value = Number(count.value) + 1;
        field(row, "place").focus();
        refresh();
    });

    // the row stays in the form, marked: the server removes it on save
    list.addEventListener("click", (event) => {
        const button = event.target.closest("[data-holding-remove]");
        if (!button) return;
        const row = button.closest("[data-holding]");
        field(row, "DELETE").checked = true;
        row.hidden = true;
        refresh();
    });

    // ------------------------------------------------------------ rates
    const load = () => {
        status.textContent = "";
        const query = new URLSearchParams();
        form.querySelectorAll("[data-rate]:not([hidden])").forEach((block) =>
            query.append("asset", block.dataset.rate)
        );
        const label = loadButton.querySelector("span");
        loadButton.disabled = true;
        label.textContent = "Получаю…";
        fetch(`${form.dataset.ratesUrl}?${query}`)
            .then((response) => {
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                return response.json();
            })
            .then(({ rates }) => {
                Object.entries(rates).forEach(([id, rate]) => {
                    const block = rateBlock(id);
                    if (rate.value) block.querySelector("input").value = rate.value;
                    block.querySelector("[data-rate-note]").textContent =
                        rate.note || rate.error;
                });
                refresh();
            })
            .catch((error) => {
                console.error("Не удалось получить курсы:", error);
                status.textContent =
                    "Не удалось получить курсы. Попробуйте ещё раз или впишите сами.";
            })
            .finally(() => {
                loadButton.disabled = false;
                label.textContent = "Получить курсы";
            });
    };
    // only a new record has the button
    loadButton?.addEventListener("click", load);

    form.addEventListener("input", refresh);
    refresh();
})();
