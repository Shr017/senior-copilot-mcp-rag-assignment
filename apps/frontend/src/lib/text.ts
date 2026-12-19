// Preparing document text for display in a narrow column.

const STARTS_BLOCK = /^\s*(?:[-*+] |\d+[.)] |[|#>])/;
const STANDS_ALONE = /^\s*[|#]/;

function isBlank(line: string): boolean {
  return line.trim() === '';
}

/**
 * Rejoin lines that were wrapped at a fixed width in the source file.
 *
 * The documents of the corpus are wrapped at about 90 characters. Shown in a
 * column narrower than that, those breaks fall in the middle of a line. Only
 * whitespace changes: a break is kept where it carries structure, which is at
 * a blank line, before a list item, a table row, a heading or a quotation,
 * and after a heading or a table row.
 */
export function unwrapLines(text: string): string {
  const [first = '', ...rest] = text.split(/\r?\n/);
  let result = first;
  let previous = first;
  for (const line of rest) {
    const keepBreak =
      isBlank(line) || isBlank(previous) || STARTS_BLOCK.test(line) || STANDS_ALONE.test(previous);
    result += keepBreak ? `\n${line}` : ` ${line.trimStart()}`;
    previous = line;
  }
  return result;
}
