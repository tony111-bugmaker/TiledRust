// 文件桥接：原生走 Android SAF 插件；PC 浏览器降级为 input / download
import { registerPlugin } from '@capacitor/core';

const SafFile = registerPlugin('SafFile');

export function isNative() {
  return !!(window?.Capacitor?.isNativePlatform?.() || window?.cordova);
}

// 剥掉原生异常前缀，给 alertBox 用
export function friendlyMessage(e, fallback = '未知错误') {
  let m = String(e?.message || e || fallback);
  m = m.replace(/^.*?(threw exception|failed because|Exception):\s*/i, '');
  return m || fallback;
}

// 取消统一转 null，调用方静默返回
function normalizePicked(r) {
  if (!r || r.canceled) return null;
  return {
    uri: r.uri || '',
    name: r.name || '地图.tmx',
    content: typeof r.content === 'string' ? r.content : null,
    writable: !!r.writable,
  };
}

// 统一返回 { uri, name, content, writable } | null（浏览器为 { file, name }）
export async function pickFile(exts = ['.tmx']) {
  if (isNative()) {
    const r = await SafFile.openFile({ extensions: exts });
    return normalizePicked(r);
  }
  return new Promise(resolve => {
    const inp = document.createElement('input');
    inp.type = 'file';
    inp.accept = exts.join(',');
    const done = value => {
      inp.onchange = null;
      inp.oncancel = null;
      resolve(value);
    };
    inp.onchange = () => {
      const f = inp.files?.[0];
      done(f ? { file: f, name: f.name, uri: '', content: null, writable: false } : null);
    };
    inp.oncancel = () => done(null);
    inp.click();
  });
}

// 导入图集 PNG（原生多选；浏览器降级为 input multiple）
export async function pickTileImages() {
  if (isNative()) {
    const r = await SafFile.openImages({});
    if (!r || r.canceled) return null;
    return { files: r.files || [] };
  }
  return new Promise(resolve => {
    const inp = document.createElement('input');
    inp.type = 'file';
    inp.accept = 'image/*';
    inp.multiple = true;
    const done = value => { inp.onchange = null; inp.oncancel = null; resolve(value); };
    inp.onchange = () => {
      const files = [...(inp.files || [])];
      if (!files.length) return done(null);
      Promise.all(files.map(async f => ({ name: f.name, data: await new Promise((res, rej) => {
        const fr = new FileReader(); fr.onload = () => res(fr.result); fr.onerror = rej; fr.readAsDataURL(f);
      }) }))).then(list => done({ files: list })).catch(() => done(null));
    };
    inp.oncancel = () => done(null);
    inp.click();
  });
}

// ref: { uri, name, content, writable } | { file, name }
export async function readFileText(ref) {
  if (!ref) throw new Error('没有可读取的文件');
  if (typeof ref.content === 'string') return ref.content;
  if (ref.file) return await ref.file.text();
  throw new Error('文件内容不可用，请重新打开');
}

// 原生：有 uri 则静默写回，无 uri 则弹系统另存为；浏览器：Blob 下载
// 返回 { uri, name, written, mode } | null
export async function writeFileText(text, opts = {}) {
  const name = opts.name || '地图.tmx';
  const uri = opts.uri || '';
  if (isNative()) {
    const payload = { text, suggestedName: name };
    if (uri) payload.uri = uri;
    const r = await SafFile.saveFile(payload);
    if (!r || r.canceled) return null;
    return {
      uri: r.uri || '',
      name: r.name || name,
      written: !!r.written,
      mode: r.mode || (uri ? 'overwrite' : 'create'),
    };
  }
  const blob = new Blob([text], { type: 'application/xml;charset=utf-8' });
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  return { uri: '', name, written: true, mode: 'download' };
}
