import { describe, expect, it } from 'vitest';
import { SseParser, type SseMessage } from './sse';

function parse(chunks: string[]): SseMessage[] {
  const messages: SseMessage[] = [];
  const parser = new SseParser((message) => messages.push(message));
  for (const chunk of chunks) {
    parser.push(chunk);
  }
  return messages;
}

describe('SseParser', () => {
  it('dispatches a message when the blank line arrives', () => {
    expect(parse(['event: step_started\ndata: {"a":1}\n\n'])).toEqual([
      { event: 'step_started', data: '{"a":1}' },
    ]);
  });

  it('keeps an incomplete message until the rest arrives', () => {
    const messages: SseMessage[] = [];
    const parser = new SseParser((message) => messages.push(message));

    parser.push('event: plan_created\ndata: {"pl');
    expect(messages).toEqual([]);

    parser.push('an":true}\n');
    expect(messages).toEqual([]);

    parser.push('\n');
    expect(messages).toEqual([{ event: 'plan_created', data: '{"plan":true}' }]);
  });

  it('gives the same result however the text is split into chunks', () => {
    const text = 'event: a\ndata: first\n\n: keep-alive\n\nevent: b\r\ndata: second\r\n\r\n';
    const whole = parse([text]);

    expect(whole).toEqual([
      { event: 'a', data: 'first' },
      { event: 'b', data: 'second' },
    ]);
    expect(parse(text.split(''))).toEqual(whole);
    for (let cut = 1; cut < text.length; cut += 1) {
      expect(parse([text.slice(0, cut), text.slice(cut)])).toEqual(whole);
    }
  });

  it('joins the data lines of one message with line feeds', () => {
    expect(parse(['data: line one\ndata: line two\ndata:\n\n'])).toEqual([
      { event: 'message', data: 'line one\nline two\n' },
    ]);
  });

  it('accepts CRLF and lone CR line breaks', () => {
    expect(parse(['event: a\r\ndata: 1\r\n\r\n'])).toEqual([{ event: 'a', data: '1' }]);
    expect(parse(['event: b\rdata: 2\r\r', 'event: c\rdata: 3\r\r\n'])).toEqual([
      { event: 'b', data: '2' },
      { event: 'c', data: '3' },
    ]);
  });

  it('does not treat a CRLF split across chunks as two line breaks', () => {
    expect(parse(['data: 1\r', '\ndata: 2\r', '\n\r', '\n'])).toEqual([
      { event: 'message', data: '1\n2' },
    ]);
  });

  it('ignores comment lines and unknown fields', () => {
    expect(parse([': ping\nid: 7\nretry: 1000\ndata: kept\n\n'])).toEqual([
      { event: 'message', data: 'kept' },
    ]);
  });

  it('strips one leading space of a value and no more', () => {
    expect(parse(['data:tight\n\n', 'data:  two spaces\n\n'])).toEqual([
      { event: 'message', data: 'tight' },
      { event: 'message', data: ' two spaces' },
    ]);
  });

  it('reads a line without a colon as a field with an empty value', () => {
    expect(parse(['data\n\n'])).toEqual([{ event: 'message', data: '' }]);
  });

  it('dispatches nothing for an event name without data, and forgets the name', () => {
    expect(parse(['event: orphan\n\ndata: next\n\n'])).toEqual([
      { event: 'message', data: 'next' },
    ]);
  });

  it('discards a message that the stream never terminates', () => {
    expect(parse(['data: unfinished\n'])).toEqual([]);
  });
});
