// TMX GID：低 28 位图块编号 + 高 4 位翻转标志（与桌面 gid.py 一致）
export const GID_MASK = 0x0fffffff;
export const FLAG_H = 0x80000000;
export const FLAG_V = 0x40000000;
export const FLAG_D = 0x20000000;
export const FLAG_HEX = 0x10000000;

export function splitGid(raw) {
  const r = (raw >>> 0);
  return {
    gid: r & GID_MASK,
    h: !!(r & FLAG_H),
    v: !!(r & FLAG_V),
    d: !!(r & FLAG_D),
  };
}

export function makeGid(gid, h = false, v = false, d = false) {
  let raw = (gid >>> 0) & GID_MASK;
  if (h) raw = (raw | FLAG_H) >>> 0;
  if (v) raw = (raw | FLAG_V) >>> 0;
  if (d) raw = (raw | FLAG_D) >>> 0;
  return raw;
}

export function hasFlags(raw) {
  return !!((raw >>> 0) & 0xf0000000);
}
