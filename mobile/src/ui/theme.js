// 配色与尺寸（深色，适配手机）
export const T = {
  bg: '#101418', canvasBg: '#0c1014', grid: '#1c252d',
  panel: '#202a33', panelHi: '#2d3b47', border: '#46515c',
  text: '#e8eef4', textDim: '#96a4b2', accent: '#4da3ff',
  tool: '#33465a', toolActive: '#2f7fd6', toolText: '#eaf2fb',
  ok: '#57c878', warn: '#e0a23c', danger: '#d05a5a',
  sel: '#7fd0ff', selFill: 'rgba(90,170,255,0.18)',
  tileSel: 'rgba(255,210,90,0.35)', minimapBg: '#151c22',
};

// dp 基准：以 360dp 宽为设计基准，运行时按 devicePixelRatio 折算
export function dp(px, dpr = 1) { return Math.round(px * dpr); }

export const TOUCH = { hitTol: 14, minTarget: 44 };
