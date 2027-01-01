"""Draw the scaling figures from the summary of the runs on replicated data."""
import argparse
import csv
from pathlib import Path

from src.cluster_figures import BLUE, COLORS, DARK, FIGURES, LIGHT, MUTED, frame, pick, plt
from src.cluster_scaling import RUNS

NUMBERS = ('scale', 'executors', 'shuffle_partitions', 'trials', 'rows', 'mean_seconds', 'sd_seconds', 'speedup',
           'efficiency')
CLUSTERS = {**{k: COLORS[k] for k in ('bench-n2-single', 'bench-n2-w2', 'bench-n2-w4')}, 'bench-n2-w6': '#6a4ce2'}
SIZES = {4: LIGHT, 8: BLUE, 12: DARK}


def load(path):
    with path.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        for key in NUMBERS:
            row[key] = float(row[key]) if row[key] else None
    return pick(rows, shuffle_partitions=8, cache='off')


def line(ax, rows, key, color):
    ax.plot([r['scale'] for r in rows], [r[key] for r in rows], color=color, linewidth=1.5, marker='o',
            markersize=7, markeredgecolor='white', markeredgewidth=1.5, clip_on=False, zorder=3)


def scale_axis(ax, rows):
    scales = sorted({r['scale'] for r in rows})
    millions = {r['scale']: r['rows']/1e6 for r in rows}
    ax.set_xscale('log')
    ax.set_xlim(scales[0]/1.15, scales[-1]*1.05)
    ax.set_xticks(scales, [f'{s:.0f}×\n{millions[s]:.0f} M rows' for s in scales])
    ax.minorticks_off()


def names(ax, ends):
    """Name each line at its end and keep close names apart."""
    figure = ax.figure
    figure.canvas.draw()
    placed = []
    for x, y, text in sorted(ends, key=lambda e: e[1]):
        height = ax.transData.transform((x, y))[1]*72/figure.dpi
        placed.append([x, y, text, height, max(height, placed[-1][4] + 12) if placed else height])
    for x, y, text, height, target in placed:
        ax.annotate(text, (x, y), xytext=(9, target - height), textcoords='offset points', va='center', color=MUTED)


def efficiency(rows):
    figure, (ax,) = frame('Efficiency by data size',
                          'Speedup over 2 executors divided by the growth in executors. 8 shuffle partitions, no cache,\n'
                          f"{rows[0]['trials']:.0f} runs each. The data is the original flights, replicated.",
                          right=0.84, bottom=0.14)
    ends = []
    top = max(1.0, max(r['efficiency'] for r in rows))
    ax.set_ylim(0, 1.08*top)
    scale_axis(ax, rows)
    ax.axhline(1, color=MUTED, linewidth=1.1, dashes=(5, 3.5))
    for size, color in SIZES.items():
        points = sorted(pick(rows, executors=size), key=lambda r: r['scale'])
        if points:
            line(ax, points, 'efficiency', color)
            ends.append((points[-1]['scale'], points[-1]['efficiency'],
                         f"{size} executors: {points[-1]['efficiency']:.2f}"))
    ax.set_ylabel('Efficiency', color=MUTED)
    names(ax, ends)
    return figure


def run_time(rows):
    figure, (ax,) = frame('Run time by data size',
                          'Mean seconds for the 16 aircraft groups, 8 shuffle partitions, no cache, log axes.\n'
                          'The dashed line grows with the data, starting from the smallest cluster.',
                          right=0.77, bottom=0.14)
    ax.set_yscale('log')
    scale_axis(ax, rows)
    base = min(pick(rows, source='bench-n2-single'), key=lambda r: r['scale'])
    scales = sorted({r['scale'] for r in rows})
    ax.plot(scales, [base['mean_seconds']*s/base['scale'] for s in scales], color=MUTED, linewidth=1.1,
            dashes=(5, 3.5))
    ends = []
    for source, color in CLUSTERS.items():
        points = sorted(pick(rows, source=source), key=lambda r: r['scale'])
        if points:
            line(ax, points, 'mean_seconds', color)
            ends.append((points[-1]['scale'], points[-1]['mean_seconds'],
                         f"{source}, {points[-1]['executors']:.0f} executors"))
    ticks = [t for t in (10, 20, 50, 100, 200, 500, 1000, 2000, 5000)
             if min(r['mean_seconds'] for r in rows)/2 < t < 2*max(r['mean_seconds'] for r in rows)]
    ax.set_yticks(ticks, [f'{t:,}' for t in ticks])
    ax.minorticks_off()
    names(ax, ends)
    return figure


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--summary', type=Path, default=RUNS / 'summary.csv')
    parser.add_argument('--output', type=Path, default=FIGURES)
    args = parser.parse_args()
    rows = load(args.summary)
    for name, draw in (('cluster_scaling_efficiency', efficiency), ('cluster_scaling_time', run_time)):
        figure = draw(rows)
        figure.savefig(args.output / f'{name}.png', dpi=200, facecolor='white')
        plt.close(figure)


if __name__ == '__main__':
    main()
