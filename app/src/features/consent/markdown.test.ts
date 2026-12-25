import { NOTICE } from '@/lib/notice';

import { parseMarkdown, type Block, type Span } from './markdown';

const plain = (text: string): Span[] => [{ text, bold: false }];

describe('parseMarkdown', () => {
  it('reads headings, wrapped paragraphs, bold and code', () => {
    expect(parseMarkdown('# Title\n\nOne line\nand `more`, **very bold**.\n\n## Part')).toEqual([
      { kind: 'heading', level: 1, spans: plain('Title') },
      {
        kind: 'paragraph',
        spans: [
          { text: 'One line and more, ', bold: false },
          { text: 'very bold', bold: true },
          { text: '.', bold: false },
        ],
      },
      { kind: 'heading', level: 2, spans: plain('Part') },
    ]);
  });

  it('reads lists with wrapped items', () => {
    expect(parseMarkdown('1. First\n   goes on\n2. Second\n\n- Dash')).toEqual([
      { kind: 'item', marker: '1.', spans: plain('First goes on') },
      { kind: 'item', marker: '2.', spans: plain('Second') },
      { kind: 'item', marker: '•', spans: plain('Dash') },
    ]);
  });

  it('reads tables', () => {
    expect(parseMarkdown('| A | B |\n|---|---|\n| 1 | two words |\n')).toEqual([
      { kind: 'table', header: [plain('A'), plain('B')], rows: [[plain('1'), plain('two words')]] },
    ]);
  });

  it('loses no word of the real notice', () => {
    const words = (text: string) => text.match(/\w+/g) ?? [];
    const shown = parseMarkdown(NOTICE.text).flatMap((block: Block) => {
      if (block.kind === 'table') return [block.header, ...block.rows].flat(2);
      return block.kind === 'item' ? [...plain(block.marker), ...block.spans] : block.spans;
    });
    expect(shown.flatMap(({ text }) => words(text))).toEqual(words(NOTICE.text));
  });
});
