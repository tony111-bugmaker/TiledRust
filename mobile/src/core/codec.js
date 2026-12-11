// 图层数据编解码：csv / base64+gzip / zlib / zstd / XML <tile gid>
import pako from 'pako';
import { decompress as zstdDecompress } from 'fzstd';

export function decompress(payload, declared) {
  if (payload.length >= 2 && payload[0] === 0x1f && payload[1] === 0x8b) return pako.ungzip(payload);
  if (payload.length >= 4 && payload[0] === 0x28 && payload[1] === 0xb5 && payload[2] === 0x2f && payload[3] === 0xfd) return zstdDecompress(payload);
  if (payload.length >= 1 && payload[0] === 0x78) return pako.inflate(payload);
  if (declared === 'gzip') return pako.ungzip(payload);
  if (declared === 'zlib') return pako.inflate(payload);
  if (declared === 'zstd') return zstdDecompress(payload);
  return payload;
}

function base64ToBytes(text) {
  const clean = String(text || '').replace(/\s+/g, '');
  const bin = atob(clean);
  const out = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) out[i] = bin.charCodeAt(i);
  return out;
}

function bytesToBase64(bytes) {
  let bin = '';
  const CH = 0x8000;
  for (let i = 0; i < bytes.length; i += CH) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + CH));
  return btoa(bin);
}

export function decodeData(dataElem, expected = null) {
  const encoding = dataElem?.getAttribute?.('encoding') || null;
  const compression = dataElem?.getAttribute?.('compression') || null;
  const text = dataElem?.textContent || '';
  let cells;
  if (!encoding) {
    cells = [];
    for (const child of Array.from(dataElem?.children || [])) {
      if (child.tagName === 'tile') cells.push((parseInt(child.getAttribute('gid') || '0', 10) >>> 0));
    }
  } else if (encoding === 'csv') {
    cells = text.split(',').map(s => s.trim()).filter(Boolean).map(s => parseInt(s, 10) >>> 0);
  } else if (encoding === 'base64') {
    const raw = decompress(base64ToBytes(text), compression);
    const dv = new DataView(raw.buffer, raw.byteOffset, raw.byteLength);
    const count = Math.floor(raw.byteLength / 4);
    cells = new Array(count);
    for (let i = 0; i < count; i++) cells[i] = dv.getUint32(i * 4, true);
  } else {
    throw new Error(`不支持的层数据编码: ${encoding}`);
  }
  if (expected != null) {
    if (cells.length < expected) cells = cells.concat(new Array(expected - cells.length).fill(0));
    else if (cells.length > expected) cells = cells.slice(0, expected);
  }
  return { cells, encoding, compression };
}

// 返回 { text, compression }：zstd 只支持读，写入降级为 gzip（调用方同步 compression 属性）
export function encodeData(cells, encoding = 'base64', compression = 'gzip') {
  if (!encoding) return { text: '', compression };
  if (encoding === 'csv') return { text: Array.from(cells, c => c >>> 0).join(','), compression };
  const n = cells.length;
  const buf = new Uint8Array(n * 4);
  const dv = new DataView(buf.buffer);
  for (let i = 0; i < n; i++) dv.setUint32(i * 4, cells[i] >>> 0, true);
  let payload = buf;
  let actual = compression;
  if (compression === 'gzip') payload = pako.gzip(buf, { mtime: 0 });
  else if (compression === 'zlib') payload = pako.deflate(buf, { level: 9 });
  else if (compression === 'zstd') { payload = pako.gzip(buf, { mtime: 0 }); actual = 'gzip'; }
  else if (compression && compression !== '') throw new Error(`不支持的压缩格式: ${compression}`);
  return { text: bytesToBase64(payload), compression: actual };
}
