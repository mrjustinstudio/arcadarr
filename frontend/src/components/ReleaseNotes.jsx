// Release notes as written on GitHub (Markdown), shown as plain React
// elements: headings, lists, paragraphs, **bold**, `code` and links that
// go to http(s) addresses. No HTML from the notes reaches the page.
import { t } from '../i18n.js';

function inline(text, keyBase) {
  const out = [];
  const re = /(\*\*([^*]+)\*\*)|(`([^`]+)`)|(\[([^\]]+)\]\(([^)\s]+)\))/g;
  let last = 0;
  let m;
  let i = 0;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const key = `${keyBase}-${i++}`;
    if (m[2]) out.push(<strong key={key}>{m[2]}</strong>);
    else if (m[4]) out.push(<code key={key} className="font-mono text-[0.85em]">{m[4]}</code>);
    else if (/^https?:\/\//i.test(m[7])) {
      out.push(
        <a key={key} href={m[7]} target="_blank" rel="noreferrer" className="underline">
          {m[6]}
        </a>,
      );
    } else out.push(m[6]);
    last = re.lastIndex;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export default function ReleaseNotes({ text }) {
  const lines = String(text ?? '').replace(/\r\n/g, '\n').split('\n');
  const blocks = [];
  let list = null;
  let para = [];
  const flushPara = () => {
    if (para.length) blocks.push({ kind: 'p', text: para.join(' ') });
    para = [];
  };
  const flushList = () => {
    if (list) blocks.push({ kind: 'ul', items: list });
    list = null;
  };
  for (const raw of lines) {
    const line = raw.trimEnd();
    const heading = /^(#{1,6})\s+(.*)$/.exec(line);
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
    if (heading) {
      flushPara();
      flushList();
      blocks.push({ kind: 'h', text: heading[2] });
    } else if (bullet) {
      flushPara();
      (list ??= []).push(bullet[1]);
    } else if (!line.trim()) {
      flushPara();
      flushList();
    } else if (list && /^\s+/.test(raw)) {
      list[list.length - 1] += ` ${line.trim()}`; // a wrapped list item
    } else {
      flushList();
      para.push(line.trim());
    }
  }
  flushPara();
  flushList();
  if (blocks.length === 0) {
    return <p className="text-sm" style={{ color: 'var(--color-ink-dim)' }}>{t('No notes for this version.')}</p>;
  }
  return (
    <div className="text-sm space-y-2">
      {blocks.map((b, i) => {
        if (b.kind === 'h') return <h4 key={i} className="font-semibold mt-3">{inline(b.text, i)}</h4>;
        if (b.kind === 'ul') {
          return (
            <ul key={i} className="list-disc pl-5 space-y-1">
              {b.items.map((it, j) => <li key={j}>{inline(it, `${i}-${j}`)}</li>)}
            </ul>
          );
        }
        return <p key={i}>{inline(b.text, i)}</p>;
      })}
    </div>
  );
}
