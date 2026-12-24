// Weight / calories chart with range switching and labelled highs and lows.
(() => {
    const canvas = document.getElementById("myChart");
    if (!canvas || !window.DaystatCharts) return;

    const { palette, fade, baseOptions, register, applyTheme, say, fail } =
        window.DaystatCharts;
    const typeButtons = document.querySelectorAll('input[name="type"]');
    const rangeButtons = document.querySelectorAll('input[name="range"]');

    const selected = (buttons) => {
        const active = [...buttons].find((button) => button.checked);
        return active ? active.id.replace("Button", "").toLowerCase() : null;
    };

    // the value of every key point, above a high and below a low
    const keyLabels = {
        id: "keyLabels",
        afterDatasetsDraw(chart, args, options) {
            const { ctx, chartArea } = chart;
            const number = new Intl.NumberFormat(chart.options.locale, {
                minimumFractionDigits: options.digits,
                maximumFractionDigits: options.digits,
            });
            ctx.save();
            ctx.font = "bold 11px Nunito";
            ctx.textAlign = "center";
            ctx.lineJoin = "round";
            ctx.lineWidth = 3;
            ctx.strokeStyle = options.halo;
            ctx.fillStyle = options.color;
            chart.data.datasets.forEach((dataset, index) => {
                if (!dataset.keyPoint) return;
                const above = dataset.keyPoint === "high";
                ctx.textBaseline = above ? "bottom" : "top";
                chart.getDatasetMeta(index).data.forEach((point, i) => {
                    // still outside the plot: it flies in with the first line
                    if (point.x < chartArea.left - 1) return;
                    const text = number.format(dataset.data[i][1]);
                    const half = ctx.measureText(text).width / 2;
                    // the first and the last day would push it off the plot
                    const x = Math.min(
                        Math.max(point.x, chartArea.left + half),
                        chartArea.right - half
                    );
                    const y = point.y + (above ? -8 : 8);
                    ctx.strokeText(text, x, y);
                    ctx.fillText(text, x, y);
                });
            });
            ctx.restore();
        },
    };

    // a tap this close to a key point picks it: on a long range a finger
    // would otherwise land on one of the dense neighbouring dates of the line
    const keyHitRadius = 24;

    // the key point within reach together with the line on the same day,
    // or the nearest date when there is none
    Chart.Interaction.modes.keyPoint = (chart, event, options, useFinal) => {
        let hit = null;
        chart.data.datasets.forEach((dataset, datasetIndex) => {
            if (!dataset.keyPoint) return;
            chart.getDatasetMeta(datasetIndex).data.forEach((element, index) => {
                const { x, y } = element.getProps(["x", "y"], useFinal);
                const distance = Math.hypot(x - event.x, y - event.y);
                if (distance <= keyHitRadius && (!hit || distance < hit.distance)) {
                    hit = { element, datasetIndex, index, distance };
                }
            });
        });
        if (!hit) {
            return Chart.Interaction.modes.nearest(chart, event, options, useFinal);
        }
        const items = [
            { element: hit.element, datasetIndex: hit.datasetIndex, index: hit.index },
        ];
        const [day] = chart.data.datasets[hit.datasetIndex].data[hit.index];
        const line = chart.data.datasets[0].data.findIndex(([date]) => date === day);
        if (line !== -1) {
            items.push({
                element: chart.getDatasetMeta(0).data[line],
                datasetIndex: 0,
                index: line,
            });
        }
        return items;
    };

    const colors = palette();
    const options = baseOptions();
    options.interaction = { mode: "keyPoint", axis: "x", intersect: false };
    // room for the labels above the highs and below the lows
    options.scales.y.grace = "12%";
    options.plugins.keyLabels = {
        color: colors.tooltipText,
        halo: colors.surface,
        digits: 1,
    };
    options.plugins.tooltip.callbacks = {
        label: (item) => {
            const value = `${item.formattedValue} ${canvas.dataset.unit || ""}`.trim();
            return item.dataset.keyPoint
                ? `${item.dataset.label}: ${value}`
                : value;
        },
    };

    const keyDataset = (kind, label) => ({
        keyPoint: kind,
        label,
        data: [],
        // drawn over the line and its fill
        order: 0,
        showLine: false,
        pointRadius: 4.5,
        pointHoverRadius: 6,
        pointBorderWidth: 2,
        pointHoverBorderWidth: 2,
        pointBackgroundColor: colors.accent,
        pointHoverBackgroundColor: colors.accent,
        pointBorderColor: colors.surface,
        pointHoverBorderColor: colors.surface,
    });

    const chart = new Chart(canvas, {
        type: "line",
        data: {
            datasets: [
                {
                    data: [],
                    order: 1,
                    borderColor: colors.accent,
                    borderWidth: 2.5,
                    tension: 0.4,
                    fill: true,
                    backgroundColor: (ctx) => fade(ctx, palette().accent),
                    // a single day makes no line
                    pointRadius: (ctx) => (ctx.dataset.data.length === 1 ? 4.5 : 0),
                    pointBackgroundColor: colors.accent,
                    pointHoverRadius: 5,
                    pointHoverBorderWidth: 2,
                    pointHoverBackgroundColor: colors.accent,
                    pointHoverBorderColor: "#fff",
                },
                keyDataset("high", "максимум"),
                keyDataset("low", "минимум"),
            ],
        },
        options,
        plugins: [keyLabels],
    });

    register(chart, (instance, next) => {
        const [line, ...keys] = instance.data.datasets;
        line.borderColor = next.accent;
        line.pointBackgroundColor = next.accent;
        line.pointHoverBackgroundColor = next.accent;
        keys.forEach((dataset) => {
            dataset.pointBackgroundColor = next.accent;
            dataset.pointHoverBackgroundColor = next.accent;
            dataset.pointBorderColor = next.surface;
            dataset.pointHoverBorderColor = next.surface;
        });
        instance.options.plugins.keyLabels.color = next.tooltipText;
        instance.options.plugins.keyLabels.halo = next.surface;
        applyTheme(instance, next, ["x", "y"]);
    });

    let pending = null;

    const show = ({ data, highs, lows }) => {
        [data, highs, lows].forEach((points, index) => {
            chart.data.datasets[index].data = points;
        });
        chart.update();
        canvas.classList.remove("opacity-40");
    };

    const load = () => {
        const type = selected(typeButtons);
        const range = selected(rangeButtons);
        if (!type || !range) return;
        // a slower earlier request must not overwrite the current range
        pending?.abort();
        pending = new AbortController();
        say("");
        // until the answer comes it is the chart of the previous choice
        canvas.classList.add("opacity-40");
        fetch(`/chart/${type}/${range}/`, { signal: pending.signal })
            .then((response) => {
                if (!response.ok) throw new Error(`HTTP ${response.status}`);
                return response.json();
            })
            .then((data) => {
                canvas.dataset.unit = type === "weight" ? "кг" : "ккал";
                // «56,0» next to «56,9», not «56»
                chart.options.plugins.keyLabels.digits = type === "weight" ? 1 : 0;
                show(data);
                if (!data.data.length) say("За этот период записей нет");
            })
            .catch((error) => {
                if (error.name === "AbortError") return;
                show({ data: [], highs: [], lows: [] });
                fail(error);
            });
    };

    [...typeButtons, ...rangeButtons].forEach((button) =>
        button.addEventListener("change", load)
    );

    load();
})();
