// The total by dates, with and without the volatile assets.
(() => {
    const canvas = document.getElementById("capitalChart");
    if (!canvas || !window.DaystatCharts) return;

    const { palette, baseOptions, register, applyTheme } = window.DaystatCharts;
    const data = JSON.parse(document.getElementById("capital-data").textContent);
    const colors = palette();
    const options = baseOptions();

    const usd = (value) =>
        `${value < 0 ? "−" : ""}$${Math.abs(value).toLocaleString("ru-RU")}`;

    options.plugins.legend.display = true;
    options.plugins.legend.position = "bottom";
    options.plugins.tooltip.displayColors = true;
    options.plugins.tooltip.callbacks = {
        label: (item) => `${item.dataset.label}: ${usd(item.parsed.y)}`,
    };
    options.scales.y.ticks.callback = usd;

    const line = (label, points, color) => ({
        label,
        data: points,
        borderColor: color,
        backgroundColor: color,
        borderWidth: 2.5,
        pointRadius: 3.5,
        pointHoverRadius: 6,
        // straight: what happened between two records is unknown
        tension: 0,
    });

    const chart = new Chart(canvas, {
        type: "line",
        data: {
            datasets: [
                line("Всего", data.total, colors.accent),
                line("Без волатильных", data.stable, colors.line2),
            ],
        },
        options,
    });

    register(chart, (instance, next) => {
        [next.accent, next.line2].forEach((color, index) => {
            instance.data.datasets[index].borderColor = color;
            instance.data.datasets[index].backgroundColor = color;
        });
        applyTheme(instance, next, ["x", "y"]);
    });
})();
