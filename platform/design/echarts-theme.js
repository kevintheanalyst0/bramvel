export const BRAMVEL_ECHARTS_THEME = {
  color: ['#4F63E8', '#12B5A0', '#E8A33D', '#7C5CE0', '#1E8E3E', '#E8637A', '#F0688A'],
  backgroundColor: '#FFFFFF',
  textStyle: { fontFamily: 'Inter, system-ui, sans-serif', color: '#16181D' },
  title: { textStyle: { color: '#16181D', fontWeight: 600 }, subtextStyle: { color: '#6B7280' } },
  legend: { textStyle: { color: '#6B7280' } },
  categoryAxis: {
    axisLine: { lineStyle: { color: '#EAEAEC' } },
    axisLabel: { color: '#6B7280' },
    splitLine: { lineStyle: { color: '#F0F0F2' } }
  },
  valueAxis: {
    axisLine: { lineStyle: { color: '#EAEAEC' } },
    axisLabel: { color: '#6B7280' },
    splitLine: { lineStyle: { color: '#F0F0F2' } }
  },
  line: { lineStyle: { width: 2 }, symbolSize: 6, smooth: true },
  bar: { itemStyle: { borderRadius: [6, 6, 0, 0] } }
};
