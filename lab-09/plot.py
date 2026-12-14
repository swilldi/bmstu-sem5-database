import csv
from statistics import mean

import matplotlib.pyplot as plt

titles = {
    "static": "Без изменений",
    "insert": "Добавление строки",
    "delete": "Удаление строки",
    "update": "Изменение числа кругов",
}

with open("results.csv", encoding="utf-8") as file:
    data = list(csv.DictReader(file))

fig, axes = plt.subplots(2, 2, figsize=(13, 8), sharey=True)
for ax, (mode, title) in zip(axes.flat, titles.items()):
    rows = [row for row in data if row["mode"] == mode]
    x = [float(row["elapsed_s"]) for row in rows]
    pg = [float(row["pg_ms"]) for row in rows]
    cache = [float(row["cache_ms"]) for row in rows]

    for t, row in zip(x, rows):
        if row["changed"] == "1":
            ax.axvline(t, color="0.7", linestyle="--", linewidth=1, zorder=0)

    ax.plot(x, pg, "o-", color="#2356A0", label="PostgreSQL")
    ax.plot(x, cache, "s-", color="#00816D", label="Через кэш")
    misses = [i for i, row in enumerate(rows) if row["state"] == "MISS"]
    ax.scatter([x[i] for i in misses], [cache[i] for i in misses],
               marker="x", color="#B32C13", s=90, linewidths=2,
               label="MISS", zorder=4)
    ax.set(title=title, xlabel="Время от старта, с", ylabel="Время чтения, мс")
    ax.set_ylim(bottom=0)
    ax.grid(axis="y", alpha=0.25)

    for state in ("HIT", "MISS"):
        times = [float(r["cache_ms"]) for r in rows if r["state"] == state]
        if times:
            print(f"{mode:6} {state:4}  n={len(times):2}  "
                  f"среднее {mean(times):.3f} мс")

handles, labels = axes[0, 0].get_legend_handles_labels()
fig.legend(handles, labels, loc="upper center", ncol=3, frameon=False)
fig.text(0.5, 0.02, "Вертикальный пунктир — изменение данных в PostgreSQL",
         ha="center")
fig.tight_layout(rect=(0, 0.05, 1, 0.94))
fig.savefig("timings.png", dpi=180)
