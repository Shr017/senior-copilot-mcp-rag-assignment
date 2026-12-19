// A parser for the text/event-stream format (server-sent events).
//
// The browser's EventSource cannot send a POST body, so the chat stream is read
// with fetch and decoded here. Text arrives in arbitrary chunks: a chunk may
// end in the middle of a line, or between the CR and the LF of one line break.

export interface SseMessage {
  event: string;
  data: string;
}

const DEFAULT_EVENT = 'message';
const LINE_BREAK = /\r\n|\n|\r/;

export class SseParser {
  private buffer = '';
  private eventName = '';
  private dataLines: string[] = [];
  private readonly onMessage: (message: SseMessage) => void;

  constructor(onMessage: (message: SseMessage) => void) {
    this.onMessage = onMessage;
  }

  /** Feed the next chunk of decoded text; complete messages are dispatched. */
  push(chunk: string): void {
    this.buffer += chunk;
    for (;;) {
      const match = LINE_BREAK.exec(this.buffer);
      if (match === null) {
        return;
      }
      const lineEnd = match.index + match[0].length;
      if (match[0] === '\r' && lineEnd === this.buffer.length) {
        // The LF of a CRLF pair may still be on its way.
        return;
      }
      const line = this.buffer.slice(0, match.index);
      this.buffer = this.buffer.slice(lineEnd);
      this.processLine(line);
    }
  }

  private processLine(line: string): void {
    if (line === '') {
      this.dispatch();
      return;
    }
    if (line.startsWith(':')) {
      return;
    }
    const colon = line.indexOf(':');
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) {
      value = value.slice(1);
    }
    if (field === 'event') {
      this.eventName = value;
    } else if (field === 'data') {
      this.dataLines.push(value);
    }
  }

  private dispatch(): void {
    if (this.dataLines.length > 0) {
      this.onMessage({
        event: this.eventName === '' ? DEFAULT_EVENT : this.eventName,
        data: this.dataLines.join('\n'),
      });
    }
    this.eventName = '';
    this.dataLines = [];
  }
}
