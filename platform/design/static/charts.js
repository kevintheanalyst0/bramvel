// Shared premium ECharts component library. Registers the 'bramvel' theme
// and exports one builder function per chart type used across the platform.
// docs/governance/design-system.md: "No project defines its own colors,
// fonts, or chart styling." + "Every chart is built by calling a function
// from this file. No project writes an ECharts config object from scratch."
//
// Requires the ECharts UMD build loaded as a global `echarts` (each page's
// <head> already does this) before this module is imported.

import { BRAMVEL_ECHARTS_THEME } from '../echarts-theme.js';

if (typeof echarts === 'undefined') {
  throw new Error('charts.js requires <script src=".../echarts.min.js"> loaded before this module.');
}

echarts.registerTheme('bramvel', BRAMVEL_ECHARTS_THEME);

const COLORS = BRAMVEL_ECHARTS_THEME.color;
const BORDER_DIVIDER = '#EAEAEC';
const TEXT_PRIMARY = '#16181D';
const TEXT_SECONDARY = '#6B7280';
const TEXT_MUTED = '#9CA3AF';
const FONT = 'Inter, system-ui, sans-serif';
const POSITIVE = '#16A34A';
const NEGATIVE = '#DC2626';

// ---------------------------------------------------------------------------
// Shared building blocks -- every builder below composes these so the whole
// repository inherits the same tooltip, animation and interactivity defaults
// from one place.
// ---------------------------------------------------------------------------

const TOOLTIP_BASE = {
  backgroundColor: '#FFFFFF',
  borderColor: BORDER_DIVIDER,
  borderWidth: 1,
  borderRadius: 10,
  padding: [8, 12],
  textStyle: { fontFamily: FONT, color: TEXT_PRIMARY, fontSize: 12 },
  extraCssText: 'box-shadow: 0 6px 20px rgba(16,18,22,0.10); transition: opacity 0.25s ease-out, transform 0.25s ease-out;',
  transitionDuration: 0.25,
};

const ANIMATION_BASE = {
  animationDuration: 800,
  animationEasing: 'cubicOut',
  animationDurationUpdate: 400,
  animationEasingUpdate: 'cubicOut',
};

const EMPHASIS_SERIES_FOCUS = { emphasis: { focus: 'series', blurStyle: { opacity: 0.25 } } };

function mergeTooltip(overrides = {}) {
  return { ...TOOLTIP_BASE, ...overrides, textStyle: { ...TOOLTIP_BASE.textStyle, ...(overrides.textStyle || {}) } };
}

function initChart(el) {
  const instance = typeof el === 'string' ? document.getElementById(el) : el;
  return echarts.init(instance, 'bramvel');
}

function colorAt(i) {
  return COLORS[i % COLORS.length];
}

function withAlpha(hex, alpha) {
  const h = hex.replace('#', '');
  const r = parseInt(h.substring(0, 2), 16);
  const g = parseInt(h.substring(2, 4), 16);
  const b = parseInt(h.substring(4, 6), 16);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function lighten(hex, amount) {
  const h = hex.replace('#', '');
  const r = parseInt(h.substring(0, 2), 16);
  const g = parseInt(h.substring(2, 4), 16);
  const b = parseInt(h.substring(4, 6), 16);
  const mix = (c) => Math.round(c + (255 - c) * amount);
  return `rgb(${mix(r)}, ${mix(g)}, ${mix(b)})`;
}

function verticalGrid(overrides = {}) {
  return { top: 30, left: 50, right: 20, bottom: 30, containLabel: true, ...overrides };
}

// Category/value axis pair with the design system's reduced grid: only
// horizontal splitlines, 1px, --border-divider -- never a vertical one.
function categoryValueAxes({ categories, valueFormatter, horizontal = false, boundaryGap = true, valueAxisSplitNumber } = {}) {
  const categoryAxis = {
    type: 'category',
    data: categories,
    boundaryGap,
    axisTick: { show: false },
    axisLine: { lineStyle: { color: BORDER_DIVIDER } },
    axisLabel: { color: TEXT_SECONDARY },
    splitLine: { show: false },
  };
  const valueAxis = {
    type: 'value',
    // Undefined keeps ECharts' own default (5) -- only set when a caller
    // knows its own tile is narrow enough that 5 formatted labels would
    // collide (verified visually, not a guess -- see buildBarChart callers
    // passing this).
    splitNumber: valueAxisSplitNumber,
    axisLine: { show: false },
    axisTick: { show: false },
    axisLabel: { color: TEXT_SECONDARY, formatter: valueFormatter },
    splitLine: { show: true, lineStyle: { color: BORDER_DIVIDER, width: 1 } },
  };
  // Horizontal bars put the value axis on x; showing its splitline there
  // would draw vertical gridlines, which the design system forbids.
  return horizontal
    ? { xAxis: { ...valueAxis, splitLine: { show: false } }, yAxis: categoryAxis }
    : { xAxis: categoryAxis, yAxis: valueAxis };
}

function legendFor(names, overrides = {}) {
  return { data: names, top: 0, right: 0, itemWidth: 10, itemHeight: 10, textStyle: { color: TEXT_SECONDARY }, ...overrides };
}

function areaGradient(color, topOpacity = 0.2) {
  return new echarts.graphic.LinearGradient(0, 0, 0, 1, [
    { offset: 0, color: withAlpha(color, topOpacity) },
    { offset: 1, color: withAlpha(color, 0) },
  ]);
}

// ---------------------------------------------------------------------------
// buildLineChart
// ---------------------------------------------------------------------------
export function buildLineChart(el, {
  categories, series, valueFormatter, showLegend = (series || []).length > 1,
  grid, tooltipFormatter, smooth = true, extraOption = {},
} = {}) {
  const chart = initChart(el);
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({ trigger: 'axis', formatter: tooltipFormatter, valueFormatter }),
    legend: showLegend ? legendFor(series.map((s) => s.name)) : undefined,
    grid: verticalGrid(grid),
    ...categoryValueAxes({ categories, valueFormatter }),
    series: series.map((s, i) => {
      const color = s.color || colorAt(i);
      return {
        name: s.name,
        type: 'line',
        data: s.data,
        smooth,
        symbolSize: 6,
        showSymbol: s.showSymbol !== false,
        lineStyle: { width: 2, color, type: s.dashed ? 'dashed' : 'solid' },
        itemStyle: { color },
        hoverAnimation: true,
        areaStyle: s.area ? { color: areaGradient(color, s.areaOpacity ?? 0.2) } : undefined,
        ...EMPHASIS_SERIES_FOCUS,
      };
    }),
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildAreaChart -- always filled; supports stacking with one gradient per
// series so stacked bands stay visually distinct instead of going flat.
// ---------------------------------------------------------------------------
export function buildAreaChart(el, {
  categories, series, stacked = false, valueFormatter, showLegend = (series || []).length > 1,
  grid, tooltipFormatter, smooth = true, extraOption = {},
} = {}) {
  const chart = initChart(el);
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({ trigger: 'axis', formatter: tooltipFormatter, valueFormatter }),
    legend: showLegend ? legendFor(series.map((s) => s.name)) : undefined,
    grid: verticalGrid(grid),
    ...categoryValueAxes({ categories, valueFormatter, boundaryGap: false }),
    series: series.map((s, i) => {
      const color = s.color || colorAt(i);
      return {
        name: s.name,
        type: 'line',
        data: s.data,
        stack: stacked ? 'total' : undefined,
        smooth,
        symbolSize: 6,
        showSymbol: s.showSymbol ?? false,
        lineStyle: { width: 2, color },
        itemStyle: { color },
        areaStyle: { color: areaGradient(color, s.areaOpacity ?? 0.2), opacity: 1 },
        hoverAnimation: true,
        ...EMPHASIS_SERIES_FOCUS,
      };
    }),
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildBarChart
// ---------------------------------------------------------------------------
export function buildBarChart(el, {
  categories, series, horizontal = false, stacked = false,
  valueFormatter, showLegend = (series || []).length > 1, grid, tooltipFormatter,
  barMaxWidth = horizontal ? 28 : 36, valueAxisSplitNumber, extraOption = {},
} = {}) {
  const chart = initChart(el);
  // "Rounded on the leading edge": the exposed end of the bar -- top for
  // vertical bars, right for horizontal. In a stack only the outermost
  // segment has an exposed end.
  const outRadius = horizontal ? [0, 6, 6, 0] : [6, 6, 0, 0];
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({ trigger: 'axis', axisPointer: { type: 'shadow' }, formatter: tooltipFormatter, valueFormatter }),
    legend: showLegend ? legendFor(series.map((s) => s.name)) : undefined,
    grid: verticalGrid(grid),
    ...categoryValueAxes({ categories, valueFormatter, horizontal, valueAxisSplitNumber }),
    series: series.map((s, i) => {
      const color = s.color || colorAt(i);
      const isOutermost = !stacked || i === series.length - 1;
      return {
        name: s.name,
        type: 'bar',
        data: s.data,
        stack: stacked ? 'total' : undefined,
        barMaxWidth,
        itemStyle: { color, borderRadius: isOutermost ? outRadius : 0 },
        ...EMPHASIS_SERIES_FOCUS,
      };
    }),
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildDonutChart -- fixes the center-label overlap bug (Part 0): each line
// of the center label gets its own rich-text style with an explicit
// lineHeight and top padding, instead of one flat multi-line string.
// ---------------------------------------------------------------------------
function centerLabelGraphic(lines, top) {
  const rich = {};
  const text = lines
    .map((line, i) => {
      const key = `l${i}`;
      const fontSize = line.fontSize ?? (i === 0 ? 20 : 12);
      rich[key] = {
        fontSize,
        fontWeight: line.fontWeight ?? (i === 0 ? 600 : 400),
        color: line.color ?? (i === 0 ? TEXT_PRIMARY : TEXT_SECONDARY),
        fontFamily: FONT,
        lineHeight: Math.round(fontSize * 1.5),
        padding: [line.marginTop ?? (i === 0 ? 0 : 4), 0, 0, 0],
        align: 'center',
      };
      return `{${key}|${line.text}}`;
    })
    .join('\n');
  return { type: 'text', left: 'center', top: top ?? '46%', style: { text, rich, textAlign: 'center' }, z: 10 };
}

export function buildDonutChart(el, {
  data, centerLabel, tooltipFormatter, showLegend = true,
  radius = ['45%', '70%'], center = ['50%', '46%'], extraOption = {},
} = {}) {
  const chart = initChart(el);
  const graphic = centerLabel?.lines?.length ? [centerLabelGraphic(centerLabel.lines, centerLabel.top ?? center[1])] : [];
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({ trigger: 'item', formatter: tooltipFormatter ?? ((p) => `${p.marker} ${p.name}: ${p.percent}%`) }),
    legend: showLegend ? legendFor(data.map((d) => d.name), { bottom: 0, top: 'auto', right: 'auto', left: 'center' }) : undefined,
    graphic,
    series: [{
      type: 'pie',
      radius,
      center,
      data: data.map((d, i) => ({ name: d.name, value: d.value, itemStyle: { color: d.color || colorAt(i) } })),
      label: { show: false },
      labelLine: { show: false },
      hoverAnimation: true,
      itemStyle: { borderColor: '#FFFFFF', borderWidth: 2 },
      emphasis: { focus: 'series', scaleSize: 8, blurStyle: { opacity: 0.25 } },
    }],
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildHeatmap
// ---------------------------------------------------------------------------
export function buildHeatmap(el, {
  xCategories, yCategories, data, valueFormatter, tooltipFormatter,
  colorRange = ['#EEF1FE', COLORS[1]], grid, extraOption = {},
} = {}) {
  const chart = initChart(el);
  const values = data.map((d) => d[2]);
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({ position: 'top', formatter: tooltipFormatter, valueFormatter }),
    grid: verticalGrid({ left: 120, bottom: 80, ...grid }),
    xAxis: { type: 'category', data: xCategories, splitArea: { show: true }, axisLine: { lineStyle: { color: BORDER_DIVIDER } }, axisLabel: { color: TEXT_SECONDARY } },
    yAxis: { type: 'category', data: yCategories, splitArea: { show: true }, axisLine: { lineStyle: { color: BORDER_DIVIDER } }, axisLabel: { color: TEXT_SECONDARY } },
    visualMap: {
      min: 0,
      max: Math.max(...values),
      calculable: true,
      orient: 'horizontal',
      left: 'center',
      bottom: 8,
      itemWidth: 12,
      itemHeight: 100,
      formatter: valueFormatter,
      inRange: { color: colorRange },
      textStyle: { color: TEXT_SECONDARY },
    },
    series: [{
      type: 'heatmap',
      data,
      label: { show: false },
      itemStyle: { borderColor: '#FFFFFF', borderWidth: 2, borderRadius: 3 },
      // A heatmap is one series over a grid -- emphasis.focus (which blurs
      // *other* series) doesn't apply; the equivalent hover treatment is
      // outlining the single hovered cell.
      emphasis: { itemStyle: { borderColor: TEXT_PRIMARY, borderWidth: 2 } },
    }],
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildSankey
// ---------------------------------------------------------------------------
export function buildSankey(el, { nodes, links, tooltipFormatter, orient = 'horizontal', extraOption = {} } = {}) {
  const chart = initChart(el);
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({ trigger: 'item', formatter: tooltipFormatter }),
    series: [{
      type: 'sankey',
      orient,
      nodeWidth: 16,
      nodeGap: 10,
      draggable: false,
      data: nodes.map((n, i) => ({ name: n.name, itemStyle: { color: n.color || colorAt(i) } })),
      links,
      lineStyle: { color: 'gradient', opacity: 0.45, curveness: 0.5 },
      label: { color: TEXT_PRIMARY, fontFamily: FONT, fontSize: 11 },
      emphasis: { focus: 'adjacency', blurStyle: { opacity: 0.25 } },
    }],
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildWaterfall -- rendered as a stacked bar with an invisible base series,
// the standard ECharts waterfall recipe (there is no native series type).
// ---------------------------------------------------------------------------
export function buildWaterfall(el, { items, valueFormatter, tooltipFormatter, grid, extraOption = {} } = {}) {
  const chart = initChart(el);
  let cumulative = 0;
  const bases = [];
  const bars = [];
  items.forEach((it) => {
    if (it.type === 'subtotal' || it.type === 'total') {
      bases.push(0);
      bars.push(it.value);
      cumulative = it.value;
    } else {
      const signedDelta = it.type === 'decrease' ? -Math.abs(it.value) : Math.abs(it.value);
      bases.push(Math.min(cumulative, cumulative + signedDelta));
      bars.push(Math.abs(signedDelta));
      cumulative += signedDelta;
    }
  });
  const colorFor = (it) => (it.type === 'increase' ? POSITIVE : it.type === 'decrease' ? NEGATIVE : TEXT_MUTED);
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({
      trigger: 'axis',
      axisPointer: { type: 'shadow' },
      formatter: tooltipFormatter ?? ((params) => {
        const p = params.find((row) => row.seriesName === 'value');
        if (!p) return '';
        const v = items[p.dataIndex].value;
        return `${p.name}: ${valueFormatter ? valueFormatter(v) : v}`;
      }),
    }),
    grid: verticalGrid(grid),
    ...categoryValueAxes({ categories: items.map((i) => i.name), valueFormatter }),
    series: [
      { name: 'base', type: 'bar', stack: 'wf', silent: true, itemStyle: { color: 'transparent' }, data: bases, barMaxWidth: 40 },
      {
        name: 'value',
        type: 'bar',
        stack: 'wf',
        data: bars,
        barMaxWidth: 40,
        itemStyle: { color: (p) => colorFor(items[p.dataIndex]), borderRadius: 6 },
        ...EMPHASIS_SERIES_FOCUS,
      },
    ],
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildRangeBarChart -- one floating horizontal bar per category, spanning
// [low, high] on a value axis that may cross zero or sit entirely below it.
// A naive stacked bar with an invisible [0, low] base (buildWaterfall's
// trick) breaks here: ECharts accumulates a stack's positive and negative
// values *separately* from the zero baseline, so a negative low + positive
// (high - low) delta renders the visible segment at [0, high-low] instead
// of [low, high]. A 'custom' series with renderItem draws the rect straight
// from data coordinates instead, sidestepping stacking sign rules entirely
// -- the same technique buildGantt above uses for floating time-axis bars.
// ---------------------------------------------------------------------------
export function buildRangeBarChart(el, {
  categories, items, // items: [{ low, high, color? }], same order as categories
  valueFormatter, tooltipFormatter, grid, barHeight = 0.55, extraOption = {},
} = {}) {
  const chart = initChart(el);

  function renderItem(params, api) {
    const idx = api.value(0);
    const start = api.coord([api.value(1), idx]);
    const end = api.coord([api.value(2), idx]);
    const height = api.size([0, 1])[1] * barHeight;
    const rectShape = echarts.graphic.clipRectByRect(
      { x: start[0], y: start[1] - height / 2, width: Math.max(end[0] - start[0], 2), height },
      { x: params.coordSys.x, y: params.coordSys.y, width: params.coordSys.width, height: params.coordSys.height },
    );
    return rectShape && { type: 'rect', shape: { ...rectShape, r: 6 }, style: api.style() };
  }

  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({
      formatter: tooltipFormatter ?? ((p) => {
        const it = items[p.value[0]];
        const fmt = (v) => (valueFormatter ? valueFormatter(v) : v);
        return `${categories[p.value[0]]}: ${fmt(it.low)} – ${fmt(it.high)}`;
      }),
    }),
    grid: verticalGrid(grid),
    xAxis: { type: 'value', axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: TEXT_SECONDARY, formatter: valueFormatter }, splitLine: { show: true, lineStyle: { color: BORDER_DIVIDER, width: 1 } } },
    yAxis: { type: 'category', data: categories, axisTick: { show: false }, axisLine: { lineStyle: { color: BORDER_DIVIDER } }, axisLabel: { color: TEXT_SECONDARY }, splitLine: { show: false } },
    series: [{
      type: 'custom',
      renderItem,
      encode: { x: [1, 2], y: 0 },
      data: items.map((it, i) => ({
        value: [i, it.low, it.high],
        itemStyle: { color: it.color || colorAt(0) },
      })),
      emphasis: { focus: 'series', blurStyle: { opacity: 0.25 } },
    }],
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildScatter
// ---------------------------------------------------------------------------
export function buildScatter(el, {
  series, xName, yName, valueFormatter, tooltipFormatter,
  symbolSize = 10, axisScale = false, grid, extraOption = {},
} = {}) {
  const chart = initChart(el);
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({ trigger: 'item', formatter: tooltipFormatter, valueFormatter }),
    legend: series.length > 1 ? legendFor(series.map((s) => s.name)) : undefined,
    grid: verticalGrid(grid),
    // axisScale: true lets ECharts zoom the axis to the data's own range
    // (its native `scale` option) instead of forcing the origin to 0 --
    // off by default so every existing caller keeps today's behaviour.
    xAxis: { type: 'value', name: xName, scale: axisScale, nameTextStyle: { color: TEXT_MUTED }, axisLine: { show: false }, axisLabel: { color: TEXT_SECONDARY }, splitLine: { show: true, lineStyle: { color: BORDER_DIVIDER } } },
    yAxis: { type: 'value', name: yName, scale: axisScale, nameTextStyle: { color: TEXT_MUTED }, axisLine: { show: false }, axisLabel: { color: TEXT_SECONDARY }, splitLine: { show: true, lineStyle: { color: BORDER_DIVIDER } } },
    series: series.map((s, i) => {
      const color = s.color || colorAt(i);
      return {
        name: s.name,
        type: 'scatter',
        data: s.data,
        symbolSize: s.symbolSize || symbolSize,
        itemStyle: { color, opacity: 0.85 },
        hoverAnimation: true,
        emphasis: { focus: 'series', scale: 1.15, blurStyle: { opacity: 0.25 } },
      };
    }),
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildBubble -- "glass" bubbles: soft radial gradient, lighter center,
// more saturated edge, instead of a flat solid circle.
// ---------------------------------------------------------------------------
export function buildBubble(el, {
  data, xName, yName, valueFormatter, tooltipFormatter,
  sizeRange = [12, 55], axisScale = false, grid, extraOption = {},
} = {}) {
  const chart = initChart(el);
  const sizes = data.map((d) => d.size);
  const minS = Math.min(...sizes);
  const maxS = Math.max(...sizes);
  const scaleSize = (s) => (maxS === minS ? (sizeRange[0] + sizeRange[1]) / 2 : sizeRange[0] + ((s - minS) / (maxS - minS)) * (sizeRange[1] - sizeRange[0]));
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({ trigger: 'item', formatter: tooltipFormatter, valueFormatter }),
    grid: verticalGrid(grid),
    // axisScale: true lets ECharts zoom the axis to the data's own range
    // (its native `scale` option) instead of forcing the origin to 0 --
    // off by default so every existing caller keeps today's behaviour.
    xAxis: { type: 'value', name: xName, scale: axisScale, nameTextStyle: { color: TEXT_MUTED }, axisLine: { show: false }, axisLabel: { color: TEXT_SECONDARY }, splitLine: { show: true, lineStyle: { color: BORDER_DIVIDER } } },
    yAxis: { type: 'value', name: yName, scale: axisScale, nameTextStyle: { color: TEXT_MUTED }, axisLine: { show: false }, axisLabel: { color: TEXT_SECONDARY }, splitLine: { show: true, lineStyle: { color: BORDER_DIVIDER } } },
    series: [{
      type: 'scatter',
      data: data.map((d) => ({ name: d.name, value: [d.x, d.y, d.size] })),
      symbolSize: (val) => scaleSize(val[2]),
      itemStyle: {
        color: (params) => {
          const c = data[params.dataIndex].color || colorAt(params.dataIndex);
          return new echarts.graphic.RadialGradient(0.35, 0.3, 0.75, [
            { offset: 0, color: lighten(c, 0.6) },
            { offset: 1, color: c },
          ]);
        },
        borderColor: '#FFFFFF',
        borderWidth: 1,
        opacity: 0.92,
      },
      hoverAnimation: true,
      emphasis: { focus: 'series', scale: 1.08, blurStyle: { opacity: 0.25 } },
    }],
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildGaugeChart -- a single score on a needle dial (e.g. EATP-006's Data
// Quality Score on the Enterprise Data Platform group cockpit). One data
// point, not a series comparison -- the accent color fills both the
// progress arc and the needle so the whole dial reads as one value.
// ---------------------------------------------------------------------------
export function buildGaugeChart(el, {
  value, min = 0, max = 100, label, color, valueFormatter, tooltipFormatter, radius = '92%', extraOption = {},
} = {}) {
  const chart = initChart(el);
  const accent = color || COLORS[0];
  const fmt = (v) => (valueFormatter ? valueFormatter(v) : v);
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({ formatter: tooltipFormatter ?? (() => `${label ?? ''}: ${fmt(value)}`) }),
    series: [{
      type: 'gauge',
      min,
      max,
      startAngle: 210,
      endAngle: -30,
      radius,
      pointer: { width: 5, length: '58%', itemStyle: { color: TEXT_PRIMARY } },
      progress: { show: true, width: 14, itemStyle: { color: accent } },
      axisLine: { lineStyle: { width: 14, color: [[1, BORDER_DIVIDER]] } },
      axisTick: { show: false },
      splitLine: { distance: -14, length: 14, lineStyle: { color: '#FFFFFF', width: 2 } },
      axisLabel: { color: TEXT_MUTED, fontFamily: FONT, fontSize: 10, distance: -30 },
      anchor: { show: true, size: 14, itemStyle: { color: accent, borderWidth: 2, borderColor: '#FFFFFF' } },
      title: { show: !!label, offsetCenter: [0, '72%'], color: TEXT_SECONDARY, fontFamily: FONT, fontSize: 12 },
      detail: {
        valueAnimation: true,
        offsetCenter: [0, '38%'],
        formatter: fmt,
        color: TEXT_PRIMARY,
        fontFamily: FONT,
        fontSize: 26,
        fontWeight: 600,
      },
      data: [{ value, name: label || '' }],
    }],
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildRadarChart -- N axes, one polygon per series. Used to compare
// projects that each own one headline KPI on a shared 0-100 scale (e.g. the
// Business Intelligence group cockpit) -- the caller normalizes values
// before passing them in, since a raw EUR figure and a raw percentage can't
// share one radius.
// ---------------------------------------------------------------------------
export function buildRadarChart(el, {
  indicators, series, valueFormatter, tooltipFormatter, showLegend = (series || []).length > 1,
  radius = '65%', splitNumber = 4, extraOption = {},
} = {}) {
  const chart = initChart(el);
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({
      trigger: 'item',
      formatter: tooltipFormatter ?? ((p) => {
        const lines = [`<strong>${p.name}</strong>`];
        indicators.forEach((ind, i) => {
          const v = p.value[i];
          lines.push(`${ind.name}: ${valueFormatter ? valueFormatter(v, i) : v}`);
        });
        return lines.join('<br/>');
      }),
    }),
    legend: showLegend ? legendFor(series.map((s) => s.name)) : undefined,
    radar: {
      indicator: indicators,
      radius,
      splitNumber,
      // lineHeight matters when a caller pre-wraps a long axis name with
      // '\n' (radar's axisName doesn't reliably auto-wrap via width/overflow
      // the way plain axisLabel does, so long names arrive pre-broken).
      axisName: { color: TEXT_SECONDARY, fontFamily: FONT, fontSize: 11, lineHeight: 14 },
      splitLine: { lineStyle: { color: BORDER_DIVIDER } },
      splitArea: { areaStyle: { color: ['#FFFFFF', '#FAFAFA'] } },
      axisLine: { lineStyle: { color: BORDER_DIVIDER } },
    },
    series: [{
      type: 'radar',
      data: series.map((s, i) => {
        const color = s.color || colorAt(i);
        return {
          name: s.name,
          value: s.data,
          symbolSize: 5,
          lineStyle: { width: 2, color },
          itemStyle: { color },
          areaStyle: { color: withAlpha(color, s.areaOpacity ?? 0.18) },
        };
      }),
      ...EMPHASIS_SERIES_FOCUS,
    }],
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildGantt -- custom renderItem series, the standard ECharts Gantt recipe,
// with rounded bars.
// ---------------------------------------------------------------------------
export function buildGantt(el, { rows, tasks, tooltipFormatter, grid, extraOption = {} } = {}) {
  const chart = initChart(el);
  const rowIndex = new Map(rows.map((r, i) => [r.id, i]));
  const starts = tasks.map((t) => +new Date(t.start));
  const ends = tasks.map((t) => +new Date(t.end));

  function renderItem(params, api) {
    const rowIdx = api.value(0);
    const start = api.coord([api.value(1), rowIdx]);
    const end = api.coord([api.value(2), rowIdx]);
    const height = api.size([0, 1])[1] * 0.6;
    const rectShape = echarts.graphic.clipRectByRect(
      { x: start[0], y: start[1] - height / 2, width: Math.max(end[0] - start[0], 2), height },
      { x: params.coordSys.x, y: params.coordSys.y, width: params.coordSys.width, height: params.coordSys.height },
    );
    return rectShape && { type: 'rect', shape: { ...rectShape, r: 6 }, style: api.style() };
  }

  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({ formatter: tooltipFormatter ?? ((p) => p.value[3]) }),
    grid: verticalGrid({ left: 140, ...grid }),
    xAxis: { type: 'time', min: Math.min(...starts), max: Math.max(...ends), axisLine: { show: false }, axisLabel: { color: TEXT_SECONDARY }, splitLine: { show: true, lineStyle: { color: BORDER_DIVIDER } } },
    yAxis: { type: 'category', data: rows.map((r) => r.name), axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: TEXT_SECONDARY }, splitLine: { show: false } },
    series: [{
      type: 'custom',
      renderItem,
      encode: { x: [1, 2], y: 0 },
      data: tasks.map((t) => ({
        value: [rowIndex.get(t.rowId), +new Date(t.start), +new Date(t.end), t.name],
        itemStyle: { color: t.color || colorAt(rowIndex.get(t.rowId)), opacity: 0.9 },
      })),
      emphasis: { itemStyle: { opacity: 1 }, focus: 'series', blurStyle: { opacity: 0.25 } },
    }],
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildNetworkGraph -- 'force' (default) or 'circular' layout. Circular is
// for a manageable node count (<~40) showing every relationship at once
// (e.g. a semantic entity graph); force suits larger, exploratory graphs.
// ---------------------------------------------------------------------------
export function buildNetworkGraph(el, {
  nodes, links, categories, layout = 'force', symbol,
  tooltipFormatter, repulsion = 120, edgeCurveness, roam = true, extraOption = {},
} = {}) {
  const chart = initChart(el);
  const cats = (categories || []).map((c, i) => ({ name: c.name, itemStyle: { color: c.color || colorAt(i) } }));
  const curveness = edgeCurveness ?? (layout === 'circular' ? 0.25 : 0.1);
  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({
      formatter: tooltipFormatter ?? ((p) => (p.dataType === 'edge' ? `${p.data.source} → ${p.data.target}` : p.name)),
    }),
    legend: cats.length ? legendFor(cats.map((c) => c.name), { bottom: 0, top: 'auto', right: 'auto', left: 'center' }) : undefined,
    series: [{
      type: 'graph',
      layout,
      circular: layout === 'circular' ? { rotateLabel: true } : undefined,
      force: layout === 'force' ? { repulsion, edgeLength: [40, 100], gravity: 0.1 } : undefined,
      roam,
      draggable: layout === 'force',
      categories: cats,
      symbol: symbol,
      data: nodes.map((n, i) => ({
        ...n,
        id: n.id,
        name: n.name,
        symbol: n.symbol || symbol,
        symbolSize: n.size || 18,
        category: n.category,
        x: n.x,
        y: n.y,
        fixed: n.x != null && layout === 'none',
        itemStyle: {
          color: n.color || (cats.length || symbol ? undefined : colorAt(i)),
          borderColor: n.borderColor,
          borderWidth: n.borderWidth,
        },
        label: { show: n.showLabel !== false, position: n.labelPosition },
      })),
      links: links.map((l) => ({ source: l.source, target: l.target, value: l.value, lineStyle: { color: l.color, width: l.width || 1.4, curveness } })),
      edgeSymbol: ['none', 'arrow'],
      edgeSymbolSize: 6,
      lineStyle: { color: TEXT_MUTED, opacity: 0.4, curveness },
      label: { color: TEXT_PRIMARY, fontFamily: FONT, fontSize: 10.5, position: 'right' },
      emphasis: { focus: 'adjacency', blurStyle: { opacity: 0.25 }, lineStyle: { width: 3 } },
    }],
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildForecastBand -- historical actuals (solid line) + forecast (dashed
// line) + a shaded confidence interval, the chart docs/governance/
// visualization-guide.md assigns to EATP-016 Sales Forecasting (and, later,
// EATP-017/020/021's own forecast screens). The band is the standard
// ECharts confidence-interval recipe: an invisible "lower bound" series
// stacked under a visible "band width" (upper - lower) area series -- the
// same base+delta idea buildWaterfall above uses for its invisible base
// series, applied here to a continuous band instead of discrete bars.
//
// `categories` should span both the historical and forecast periods as one
// continuous axis; `historical`/`forecast`/`lowerBound`/`upperBound` are
// arrays the same length as `categories`, null outside their own period.
// Repeating the last historical value as the forecast array's first point
// (rather than leaving it null) makes the dashed line pick up exactly where
// the solid one ends instead of leaving a visual gap -- the caller's job,
// since only it knows which index is the split point.
// ---------------------------------------------------------------------------
export function buildForecastBand(el, {
  categories, historical, forecast, lowerBound, upperBound, color,
  historicalLabel = 'Historical', forecastLabel = 'Forecast', bandLabel = 'Confidence interval',
  valueFormatter, tooltipFormatter, grid, extraOption = {},
} = {}) {
  const chart = initChart(el);
  const accent = color || COLORS[0];
  const bandWidth = (upperBound || []).map((u, i) => {
    const l = lowerBound ? lowerBound[i] : null;
    return u == null || l == null ? null : u - l;
  });
  const fmt = (v) => (valueFormatter ? valueFormatter(v) : v);

  chart.setOption({
    ...ANIMATION_BASE,
    tooltip: mergeTooltip({
      trigger: 'axis',
      formatter: tooltipFormatter ?? ((params) => {
        const idx = params[0]?.dataIndex;
        if (idx == null) return '';
        const lines = [`<strong>${params[0].axisValueLabel ?? params[0].name}</strong>`];
        const h = historical ? historical[idx] : null;
        const f = forecast ? forecast[idx] : null;
        const lo = lowerBound ? lowerBound[idx] : null;
        const up = upperBound ? upperBound[idx] : null;
        if (h != null) lines.push(`${historicalLabel}: ${fmt(h)}`);
        if (f != null) lines.push(`${forecastLabel}: ${fmt(f)}`);
        if (lo != null && up != null) lines.push(`${bandLabel}: ${fmt(lo)} – ${fmt(up)}`);
        return lines.join('<br/>');
      }),
    }),
    legend: legendFor([historicalLabel, forecastLabel, bandLabel]),
    grid: verticalGrid(grid),
    ...categoryValueAxes({ categories, valueFormatter, boundaryGap: false }),
    series: [
      {
        name: bandLabel,
        type: 'line',
        stack: 'ci-band',
        data: lowerBound,
        symbol: 'none',
        lineStyle: { opacity: 0 },
        areaStyle: { opacity: 0 },
        tooltip: { show: false },
        silent: true,
        z: 1,
      },
      {
        name: `${bandLabel} width`,
        type: 'line',
        stack: 'ci-band',
        data: bandWidth,
        symbol: 'none',
        lineStyle: { opacity: 0 },
        areaStyle: { color: withAlpha(accent, 0.16), opacity: 1 },
        tooltip: { show: false },
        silent: true,
        legendHoverLink: false,
        z: 1,
      },
      {
        name: historicalLabel,
        type: 'line',
        data: historical,
        showSymbol: false,
        lineStyle: { width: 2, color: accent },
        itemStyle: { color: accent },
        hoverAnimation: true,
        z: 3,
        ...EMPHASIS_SERIES_FOCUS,
      },
      {
        name: forecastLabel,
        type: 'line',
        data: forecast,
        showSymbol: false,
        lineStyle: { width: 2, color: accent, type: 'dashed' },
        itemStyle: { color: accent },
        hoverAnimation: true,
        z: 3,
        ...EMPHASIS_SERIES_FOCUS,
      },
    ],
    ...extraOption,
  });
  return chart;
}

// ---------------------------------------------------------------------------
// buildKPICard -- plain HTML, not ECharts: icon badge, big number, trend
// pill. Supports a shimmer skeleton so no card ever appears in a dataless
// blank state while its fetch is in flight.
// ---------------------------------------------------------------------------
let _kpiStylesInjected = false;
function ensureKPIStyles() {
  if (_kpiStylesInjected) return;
  _kpiStylesInjected = true;
  const style = document.createElement('style');
  style.textContent = `
.bv-kpi-card { display: flex; flex-direction: column; gap: 8px; }
.bv-kpi-badge { width: 30px; height: 30px; border-radius: 8px; display: flex; align-items: center; justify-content: center; flex-shrink: 0; }
.bv-kpi-badge svg { width: 16px; height: 16px; }
.bv-kpi-label { font-size: var(--fs-2xs, 11px); color: ${TEXT_MUTED}; text-transform: uppercase; letter-spacing: .02em; }
.bv-kpi-value { font-size: var(--fs-2xl, 26px); font-weight: 600; font-variant-numeric: tabular-nums; color: ${TEXT_PRIMARY}; }
.bv-kpi-trend { display: inline-flex; align-items: center; gap: 3px; width: fit-content; font-size: var(--fs-xs, 12px); font-weight: 500; padding: 2px 8px; border-radius: 999px; }
.bv-kpi-trend.positive { color: ${POSITIVE}; background: rgba(22,163,74,0.1); }
.bv-kpi-trend.negative { color: ${NEGATIVE}; background: rgba(220,38,38,0.1); }
.bv-kpi-trend.flat { color: ${TEXT_MUTED}; background: rgba(156,163,175,0.12); }
.bv-kpi-note { font-size: var(--fs-2xs, 11px); color: ${TEXT_MUTED}; }
.bv-kpi-skeleton .bv-skel { background: linear-gradient(90deg, #F0F0F2 25%, #F7F7F8 37%, #F0F0F2 63%); background-size: 400% 100%; animation: bv-shimmer 1.4s ease infinite; border-radius: 6px; }
.bv-skel-badge { width: 30px; height: 30px; border-radius: 8px; }
.bv-skel-label { width: 60%; height: 10px; }
.bv-skel-value { width: 80%; height: 26px; }
@keyframes bv-shimmer { 0% { background-position: 100% 50%; } 100% { background-position: 0 50%; } }
`;
  document.head.appendChild(style);
}

export function buildKPICard(el, { icon, label, value, trend, note, color = COLORS[0], loading = false } = {}) {
  const container = typeof el === 'string' ? document.getElementById(el) : el;
  ensureKPIStyles();
  if (loading) {
    container.innerHTML = `
<div class="bv-kpi-card bv-kpi-skeleton">
  <div class="bv-skel bv-skel-badge"></div>
  <div class="bv-skel bv-skel-label"></div>
  <div class="bv-skel bv-skel-value"></div>
</div>`;
    return container;
  }
  const arrow = trend?.direction === 'down' ? '↓' : trend?.direction === 'flat' ? '→' : '↑';
  const trendClass = trend?.direction === 'down' ? 'negative' : trend?.direction === 'flat' ? 'flat' : 'positive';
  container.innerHTML = `
<div class="bv-kpi-card">
  ${icon ? `<div class="bv-kpi-badge" style="background:${withAlpha(color, 0.12)}; color:${color};">${icon}</div>` : ''}
  <div class="bv-kpi-label">${label}</div>
  <div class="bv-kpi-value">${value}</div>
  ${trend ? `<div class="bv-kpi-trend ${trendClass}">${arrow} ${trend.text}</div>` : ''}
  ${note ? `<div class="bv-kpi-note">${note}</div>` : ''}
</div>`;
  return container;
}
