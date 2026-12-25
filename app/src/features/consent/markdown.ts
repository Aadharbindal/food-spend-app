/**
 * The little Markdown the privacy notice uses: headings, paragraphs, lists, tables, **bold** and
 * `code`. Anything else stays plain text, so no word of the notice can be lost.
 */
export type Span = { text: string; bold: boolean };
export type Block =
  | { kind: 'heading'; level: 1 | 2; spans: Span[] }
  | { kind: 'paragraph'; spans: Span[] }
  | { kind: 'item'; marker: string; spans: Span[] }
  | { kind: 'table'; header: Span[][]; rows: Span[][][] };

const HEADING = /^(#{1,2}) (.+)$/;
const ITEM = /^(-|\d+\.) (.+)$/;

export function parseMarkdown(text: string): Block[] {
  const blocks: Block[] = [];
  for (const chunk of text.split(/\n{2,}/)) {
    const lines = chunk.split('\n').filter((line) => line.trim() !== '');
    if (lines[0]?.startsWith('|')) blocks.push(parseTable(lines));
    else blocks.push(...parseLines(lines));
  }
  return blocks;
}

/** Headings, list items and paragraphs; a line that starts none of them continues the last one. */
function parseLines(lines: string[]): Block[] {
  const open: { block: (spans: Span[]) => Block; text: string }[] = [];
  for (const line of lines) {
    const heading = HEADING.exec(line);
    const item = ITEM.exec(line);
    const last = open.at(-1);
    if (heading) {
      const level = heading[1] === '#' ? 1 : 2;
      open.push({ block: (spans) => ({ kind: 'heading', level, spans }), text: heading[2] ?? '' });
    } else if (item) {
      const marker = item[1] === '-' ? '•' : (item[1] ?? '');
      open.push({ block: (spans) => ({ kind: 'item', marker, spans }), text: item[2] ?? '' });
    } else if (last) {
      last.text += ` ${line.trim()}`;
    } else {
      open.push({ block: (spans) => ({ kind: 'paragraph', spans }), text: line.trim() });
    }
  }
  return open.map(({ block, text }) => block(parseSpans(text)));
}

function parseTable(lines: string[]): Block {
  const cells = (line: string) =>
    line
      .replace(/^\||\|$/g, '')
      .split('|')
      .map((cell) => parseSpans(cell.trim()));
  const [header = '', , ...rows] = lines;
  return { kind: 'table', header: cells(header), rows: rows.map(cells) };
}

function parseSpans(text: string): Span[] {
  return text
    .split(/(\*\*.+?\*\*)/)
    .filter((part) => part !== '')
    .map((part) => {
      const bold = part.length > 4 && part.startsWith('**') && part.endsWith('**');
      return { text: (bold ? part.slice(2, -2) : part).replace(/`([^`]+)`/g, '$1'), bold };
    });
}
