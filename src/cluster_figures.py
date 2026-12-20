"""Draw the cluster benchmark figures from the summary table."""
import argparse
import csv
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Patch, PathPatch
from matplotlib.path import Path as Outline

from src.cluster_summary import RUNS

FIGURES = Path('docs/figures')
INK, MUTED, GRID, AXIS, EXCLUDED = '#191919', '#666666', '#e7e7e7', '#c2c2c2', '#c2c2c2'
LIGHT, BLUE, DARK = '#84b9f3', '#257de0', '#1757ac'
COLORS = {'bench-n2-single': '#257de0', 'bench-n2-w2': '#f47230', 'bench-n2-w4': '#00b894',
          'bench-e2-w4': '#f2a600', 'local': '#ee7fac'}
DISKS = {'pd-standard': '#008a17', 'pd-ssd': '#6a4ce2'}
ENGINES = {'spark': COLORS['local'], 'duckdb': '#008a17'}
NUMBERS = ('disk_gb', 'executors', 'cores', 'shuffle_partitions', 'trials', 'mean_seconds', 'sd_seconds',
           'mean_cache_fill_seconds')
BAR = 18

plt.rcParams.update({'font.family': 'sans-serif', 'font.size': 8.5, 'text.color': INK,
                     'font.sans-serif': ['Segoe UI', 'Helvetica Neue', 'Arial', 'DejaVu Sans']})


def load(path):
    with path.open(newline='') as stream:
        rows = list(csv.DictReader(stream))
    for row in rows:
        for key in NUMBERS:
            row[key] = float(row[key]) if row[key] else None
    return rows


def pick(rows, **where):
    return [r for r in rows if all(r[k] == v for k, v in where.items())]


def frame(title, subtitle, panels=1, right=0.97, bottom=0.15):
    figure, axes = plt.subplots(1, panels, figsize=(7.6, 4.4), sharey=True, squeeze=False)
    figure.subplots_adjust(left=0.075, right=right, top=0.78, bottom=bottom, wspace=0.06)
    figure.text(0.02, 0.93, title, fontsize=13, fontweight='bold')
    figure.text(0.02, 0.855, subtitle, color=MUTED, linespacing=1.45)
    for i, ax in enumerate(axes[0]):
        ax.set_axisbelow(True)
        ax.grid(axis='y', color=GRID, linewidth=0.8)
        for side in ('top', 'right', 'left'):
            ax.spines[side].set_visible(False)
        ax.spines['bottom'].set_color(AXIS)
        ax.tick_params(colors=MUTED, length=0, pad=5)
        if i == 0:
            ax.set_ylabel('Seconds', color=MUTED)
    return figure, axes[0]


def units(ax, points):
    """Size of a length in points along each data axis."""
    pixels = points*ax.figure.dpi/72
    (x0, y0), (x1, y1) = ax.transData.inverted().transform([(0, 0), (pixels, pixels)])
    return x1 - x0, y1 - y0


def column(ax, x, bottom, top, color, rounded=True):
    half, _ = units(ax, BAR/2)
    rx, ry = units(ax, 3) if rounded else (0, 0)
    left, right = x - half, x + half
    points = [(left, bottom), (left, top - ry), (left, top), (left + rx, top), (right - rx, top),
              (right, top), (right, top - ry), (right, bottom), (left, bottom)]
    codes = [Outline.MOVETO, Outline.LINETO, Outline.CURVE3, Outline.CURVE3, Outline.LINETO,
             Outline.CURVE3, Outline.CURVE3, Outline.LINETO, Outline.CLOSEPOLY]
    ax.add_patch(PathPatch(Outline(points, codes), facecolor=color, edgecolor='none'))


def whisker(ax, x, row):
    mean, sd = row['mean_seconds'], row['sd_seconds']
    ax.plot([x, x], [mean - sd, mean + sd], color=INK, linewidth=1, solid_capstyle='butt')


def note(ax, x, y, text, dx=0, dy=3, **style):
    style = dict(dict(ha='center', va='bottom', fontsize=8), **style)
    ax.annotate(text, (x, y), xytext=(dx, dy), textcoords='offset points', **style)


def legend(ax, entries, **style):
    handles = [Patch(facecolor=color, label=label) for label, color in entries]
    style = dict(dict(loc='upper right', frameon=False, labelcolor=MUTED, handlelength=1, handleheight=1,
                      borderaxespad=0), **style)
    ax.legend(handles=handles, **style)


def groups(ax, labels, limit):
    """Leave equal room for each group of bars; return the offset of a pair's bars."""
    ax.set_xlim(-0.5, len(labels) - 0.5)
    ax.set_ylim(0, limit)
    ax.set_xticks(range(len(labels)), labels)
    return units(ax, BAR/2 + 1)[0]


def executors(rows):
    sizes = sorted(pick(rows, machine='n2-standard-4', disk_type='pd-standard', cache='off',
                        shuffle_partitions=8), key=lambda r: r['executors'])
    best = [min(pick(rows, source='local', engine=e), key=lambda r: r['mean_seconds'])
            for e in ('spark', 'duckdb')]
    figure, (ax,) = frame('Run time by number of executors',
                          'Mean seconds for the 16 aircraft groups on n2-standard-4, no cache, 3 runs each. '
                          'Whiskers show ±1 SD.\nDashed lines mark the fastest local setting of each engine.',
                          right=0.74)
    shift = groups(ax, [f"{r['executors']:.0f} executors\n{r['source']}" for r in sizes], 125)
    for i, size in enumerate(sizes):
        for partitions, side, color in ((8, -shift, LIGHT), (16, shift, DARK)):
            row, = pick(rows, source=size['source'], cache='off', shuffle_partitions=partitions)
            column(ax, i + side, 0, row['mean_seconds'], color)
            whisker(ax, i + side, row)
            note(ax, i + side, row['mean_seconds'] + row['sd_seconds'], f"{row['mean_seconds']:.1f}")
    for row, dy in zip(best, (3, -3)):
        ax.axhline(row['mean_seconds'], color=MUTED, linewidth=1.1, dashes=(5, 3.5))
        name = {'spark': 'Spark', 'duckdb': 'DuckDB'}[row['engine']]
        ax.annotate(f"Local {name}, {row['cores']:.0f} threads: {row['mean_seconds']:.1f} s",
                    (1, row['mean_seconds']), xycoords=('axes fraction', 'data'), xytext=(6, dy),
                    textcoords='offset points', va='center', color=MUTED)
    legend(ax, [('8 shuffle partitions', LIGHT), ('16 shuffle partitions', DARK)])
    return figure


def partitions(rows):
    threads = min(pick(rows, source='local', engine='spark'), key=lambda r: r['mean_seconds'])['cores']
    figure, (ax,) = frame('Run time by shuffle partitions',
                          'Mean seconds for the 16 aircraft groups, no cache.\n'
                          'Clusters: 3 runs each. Local Spark: 5 runs each.', right=0.75)
    settings = sorted({r['shuffle_partitions'] for r in rows if r['shuffle_partitions']})
    ax.set_xlim(-0.3, len(settings) - 0.7)
    ax.set_ylim(0, 140)
    ax.set_xticks(range(len(settings)), [f'{p:.0f}' for p in settings])
    ax.set_xlabel('Shuffle partitions', color=MUTED)
    ends = []
    for source, color in COLORS.items():
        line = sorted(pick(rows, source=source, engine='spark', cache='off',
                           **({'cores': threads} if source == 'local' else {})),
                      key=lambda r: r['shuffle_partitions'])
        means = [r['mean_seconds'] for r in line]
        ax.plot(range(len(line)), means, color=color, linewidth=1.5, marker='o', markersize=7,
                markeredgecolor='white', markeredgewidth=1.5, clip_on=False)
        name = f'Local Spark, {threads:.0f} threads' if source == 'local' else \
            f"{source}, {line[0]['executors']:.0f} executors"
        ends.append([means[-1], name])
    gap = units(ax, 11)[1]
    ends.sort()
    for lower, upper in zip(ends, ends[1:]):
        if upper[0] - lower[0] < gap:
            middle = (upper[0] + lower[0])/2
            lower.append(middle - gap/2)
            upper.append(middle + gap/2)
    for value, name, *moved in ends:
        ax.annotate(name, (len(settings) - 1, moved[-1] if moved else value), xytext=(9, 0),
                    textcoords='offset points', va='center', color=MUTED)
    return figure


def cache(rows, shuffle_partitions=16):
    names = [s for s in COLORS if s != 'local']
    figure, (ax,) = frame('Measured time with and without the cache',
                          f'Mean seconds for the 16 aircraft groups at {shuffle_partitions} shuffle partitions, '
                          '3 runs each.\nWith the cache on, the measured time starts after each group has '
                          'been read into memory.', bottom=0.17)
    shift = groups(ax, [''] * len(names), 230)
    gap = units(ax, 1.5)[1]
    ticks = []
    for i, name in enumerate(names):
        off, = pick(rows, source=name, cache='off', shuffle_partitions=shuffle_partitions)
        on, = pick(rows, source=name, cache='on', shuffle_partitions=shuffle_partitions)
        total = on['mean_seconds'] + on['mean_cache_fill_seconds']
        column(ax, i - shift, 0, off['mean_seconds'], BLUE)
        note(ax, i - shift, off['mean_seconds'], f"{off['mean_seconds']:.1f}")
        column(ax, i + shift, 0, on['mean_seconds'], BLUE, rounded=False)
        column(ax, i + shift, on['mean_seconds'] + gap, total, EXCLUDED)
        side = dict(dx=BAR/2 + 4, dy=0, ha='left', va='center')
        note(ax, i + shift, on['mean_seconds']/2, f"{on['mean_seconds']:.1f}", **side)
        note(ax, i + shift, (on['mean_seconds'] + total)/2, f"{on['mean_cache_fill_seconds']:.1f}", **side)
        ticks += [(i - shift, 'off'), (i + shift, 'on')]
        ax.annotate(f"{name}\n{off['executors']:.0f} executors", (i, 0), xytext=(0, -22),
                    textcoords='offset points', ha='center', va='top', color=MUTED)
    ax.set_xticks(*zip(*ticks))
    legend(ax, [('Measured time', BLUE), ('Cache fill, outside the measured time', EXCLUDED)])
    return figure


def machines(rows):
    figure, axes = frame('n2-standard-4 against e2-standard-4',
                         'Mean seconds for the 16 aircraft groups on 1 master and 4 workers with 8 executors, '
                         '3 runs each.\nWhiskers show ±1 SD. Labels give the extra time on e2.',
                         panels=2)
    settings = sorted({r['shuffle_partitions'] for r in rows if r['shuffle_partitions']})
    for ax, (setting, title) in zip(axes, (('off', 'Cache off'), ('on', 'Cache on'))):
        shift = groups(ax, [f'{p:.0f}' for p in settings], 72)
        ax.set_xlabel('Shuffle partitions', color=MUTED)
        ax.set_title(title, loc='left', fontsize=9, color=INK, pad=8)
        for i, p in enumerate(settings):
            pair = [pick(rows, source=s, cache=setting, shuffle_partitions=p)[0]
                    for s in ('bench-n2-w4', 'bench-e2-w4')]
            for row, side in zip(pair, (-shift, shift)):
                column(ax, i + side, 0, row['mean_seconds'], COLORS[row['source']])
                whisker(ax, i + side, row)
            n2, e2 = pair
            note(ax, i, max(r['mean_seconds'] + r['sd_seconds'] for r in pair),
                 f"+{100*(e2['mean_seconds']/n2['mean_seconds'] - 1):.0f}%")
    legend(axes[1], [('n2-standard-4 (bench-n2-w4)', COLORS['bench-n2-w4']),
                     ('e2-standard-4 (bench-e2-w4)', COLORS['bench-e2-w4'])])
    return figure


def disks(rows):
    figure, axes = frame('pd-standard against pd-ssd boot disks',
                         'Mean seconds for the 16 aircraft groups on n2-standard-4, 3 runs each. '
                         'Whiskers show ±1 SD.\nLabels give the change from 50 GB pd-standard to 100 GB '
                         'pd-ssd. 2 executors share a single node, 8 run on 4 workers.', panels=4)
    panels = [(name, setting) for name in ('bench-n2-single', 'bench-n2-w4') for setting in ('off', 'on')]
    for ax, (name, setting) in zip(axes, panels):
        shift = groups(ax, ['8', '16'], 125)
        ax.set_xlabel('Shuffle partitions', color=MUTED)
        for i, p in enumerate((8, 16)):
            pair = [pick(rows, source=name + end, cache=setting, shuffle_partitions=p)[0]
                    for end in ('', '-ssd')]
            for row, side in zip(pair, (-shift, shift)):
                column(ax, i + side, 0, row['mean_seconds'], DISKS[row['disk_type']])
                whisker(ax, i + side, row)
            standard, ssd = pair
            change = round(100*(ssd['mean_seconds']/standard['mean_seconds'] - 1))
            note(ax, i, max(r['mean_seconds'] + r['sd_seconds'] for r in pair),
                 f'{change:+d}%'.replace('-', '−') if change else '0%')
        ax.set_title(f"{standard['executors']:.0f} executors, cache {setting}", loc='left', fontsize=9,
                     color=INK, pad=8)
    legend(axes[3], [(f"{name}, {pick(rows, disk_type=name)[0]['disk_gb']:.0f} GB", color)
                     for name, color in DISKS.items()], frameon=True, facecolor='white', edgecolor='none',
           framealpha=1)
    return figure


def threads(rows):
    local = pick(rows, source='local')
    counts = sorted({r['cores'] for r in local})
    figure, (ax,) = frame('Local run time by number of threads',
                          'Mean seconds for the 16 aircraft groups on an Apple M4, 5 runs each. '
                          'Whiskers show ±1 SD.\nSpark ran with 8 shuffle partitions and no cache.')
    shift = groups(ax, [f"{c:.0f} thread{'s' if c > 1 else ''}" for c in counts], 55)
    for i, cores in enumerate(counts):
        pair = pick(local, engine='spark', cores=cores, shuffle_partitions=8) + \
            pick(local, engine='duckdb', cores=cores)
        for row, side in zip(pair, (-shift, shift)):
            column(ax, i + side, 0, row['mean_seconds'], ENGINES[row['engine']])
            whisker(ax, i + side, row)
            note(ax, i + side, row['mean_seconds'] + row['sd_seconds'], f"{row['mean_seconds']:.1f}")
    legend(ax, [('Spark, 8 shuffle partitions', ENGINES['spark']), ('DuckDB', ENGINES['duckdb'])])
    return figure


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--summary', type=Path, default=RUNS / 'summary.csv')
    parser.add_argument('--output', type=Path, default=FIGURES)
    args = parser.parse_args()
    rows = load(args.summary)
    for name, draw in (('cluster_executors', executors), ('cluster_shuffle_partitions', partitions),
                       ('cluster_cache', cache), ('cluster_machine_types', machines),
                       ('cluster_disk_types', disks), ('local_scaling', threads)):
        figure = draw(rows)
        figure.savefig(args.output / f'{name}.png', dpi=200, facecolor='white')
        plt.close(figure)


if __name__ == '__main__':
    main()
