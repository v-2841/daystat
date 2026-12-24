// The symbol of an asset: hints by a name while typing, then its current rate.
(() => {
    const form = document.getElementById("asset-form");
    const symbol = form?.querySelector('[name="symbol"]');
    // the dollar has none
    if (!symbol) return;

    const name = form.querySelector('[name="name"]');
    const list = document.getElementById("asset-options");
    const template = document.getElementById("asset-option");
    const note = document.getElementById("asset-note");
    const hint = note.textContent;
    // only the symbol changes then, the rest is already as the user wants it
    const saved = form.dataset.savedSymbol;
    const catalog = JSON.parse(
        document.getElementById("asset-catalog").textContent
    );
    let timer = null;
    let pending = null;
    let active = 0;
    let picked = "";

    // a slower earlier answer must not describe what is typed now
    const cancel = () => {
        clearTimeout(timer);
        pending?.abort();
    };

    const ask = (url, params) => {
        cancel();
        pending = new AbortController();
        return fetch(`${url}?${new URLSearchParams(params)}`, {
            signal: pending.signal,
        })
            .then((response) => {
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                return response.json();
            })
            .catch((error) => {
                // nobody waits for it any more, so it never resolves
                if (error.name === "AbortError") return new Promise(() => {});
                console.error("Не удалось спросить сервер:", error);
                return { error: "Не удалось связаться с сайтом" };
            });
    };

    // ----------------------------------------------------------- rate
    // a switch set by the user differs from its hidden initial value and
    // stays; an untouched one follows the suggestion here and on the server
    const suggest = ([key, value]) => {
        const box = form.querySelector(`[name="${key}"]`);
        const initial = form.querySelector(`[name="initial-${key}"]`);
        if (String(box.checked) === initial.value.toLowerCase()) box.checked = value;
        initial.value = value;
    };

    const check = () => {
        cancel();
        if (!symbol.value.trim()) return;
        if (symbol.value === saved) return;
        note.textContent = "Спрашиваю Yahoo Finance…";
        ask(form.dataset.checkUrl, { symbol: symbol.value }).then((data) => {
            note.textContent = data.error || data.found;
            if (data.error || saved) return;
            Object.entries(data.switches).forEach(suggest);
        });
    };

    // ---------------------------------------------------------- hints
    const mark = (index) => {
        active = index;
        [...list.children].forEach((row, position) => {
            row.setAttribute("aria-selected", String(position === index));
        });
        symbol.setAttribute(
            "aria-activedescendant", list.children[index]?.id ?? ""
        );
    };

    const show = (items, index = 0) => {
        list.replaceChildren(...items.map((item, position) => {
            const row = template.content.firstElementChild.cloneNode(true);
            row.id = `asset-option-${position}`;
            row.querySelector("[data-option-name]").textContent = item.name;
            row.querySelector("[data-option-symbol]").textContent = item.symbol;
            row.querySelector("[data-option-kind]").textContent = item.kind;
            row.addEventListener("click", () => pick(item));
            return row;
        }));
        list.hidden = !items.length;
        symbol.setAttribute("aria-expanded", String(!list.hidden));
        mark(index);
    };

    const pick = (item) => {
        symbol.value = item.symbol;
        if (!saved) {
            picked = item.name.slice(0, name.maxLength);
            name.value = picked;
        }
        show([]);
        check();
    };

    const plain = (text) => text.toLowerCase().replaceAll("ё", "е");

    symbol.addEventListener("input", () => {
        cancel();
        note.textContent = hint;
        // the name of another asset, unless it was corrected by hand
        if (picked && name.value === picked) name.value = "";
        const text = symbol.value.trim();
        // from the start of any word: «драм», «армянский драм», «amd»
        const own = text
            ? catalog.filter(({ name, symbol, also }) =>
                plain(` ${name} ${symbol} ${also}`).includes(` ${plain(text)}`))
            : [];
        // «eth» is Ethereum in the first place, not Ethena
        const exact = ({ code }) => plain(code) === plain(text);
        own.sort((one, other) => exact(other) - exact(one));
        show(own);
        if (text.length < 2) return;
        timer = setTimeout(() => {
            ask(form.dataset.searchUrl, { q: text }).then((data) => {
                if (document.activeElement !== symbol) return;
                const known = new Set(own.map((item) => item.symbol));
                const items = own.concat(
                    (data.found ?? []).filter((item) => !known.has(item.symbol))
                );
                show(items, active);
                if (data.error) note.textContent = data.error;
                else if (!items.length) {
                    note.textContent =
                        "Ничего не нашлось. Акции и фонды ищите по-английски";
                }
            });
        }, 300);
    });

    symbol.addEventListener("keydown", (event) => {
        // a hint on its way must not open the list again
        if (event.key === "Escape") cancel();
        if (list.hidden) return;
        const count = list.children.length;
        if (event.key === "ArrowDown") mark((active + 1) % count);
        else if (event.key === "ArrowUp") mark((active + count - 1) % count);
        else if (event.key === "Enter") list.children[active].click();
        else if (event.key === "Escape") show([]);
        else return;
        event.preventDefault();
        list.children[active]?.scrollIntoView({ block: "nearest" });
    });

    // a press on a hint keeps the focus, so the list lives till the click
    list.addEventListener("mousedown", (event) => event.preventDefault());
    symbol.addEventListener("blur", () => show([]));
    symbol.addEventListener("change", check);
})();
