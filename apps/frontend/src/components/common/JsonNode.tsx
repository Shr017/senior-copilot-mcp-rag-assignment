// One value of a JSON document: a scalar, or an object or array that can be
// opened to show its members. Members are rendered only while their parent is
// open, so a large tool output costs nothing until it is inspected.

import { useState } from 'react';
import { formatCount } from '../../lib/format';
import { isRecord } from '../../lib/guards';
import { Icon } from '../icons/Icon';

const OPEN_DEPTH = 2;

interface JsonNodeProps {
  /** Property name or array index under which the value is stored. */
  name?: string;
  value: unknown;
  depth: number;
}

function scalarClass(value: unknown): string {
  if (value === null) {
    return 'json__null';
  }
  return `json__${typeof value}`;
}

export function JsonNode({ name, value, depth }: JsonNodeProps) {
  const [open, setOpen] = useState(depth < OPEN_DEPTH);
  const label = name !== undefined && <span className="json__key">{name}: </span>;

  if (!Array.isArray(value) && !isRecord(value)) {
    return (
      <div className="json__node">
        {label}
        <span className={scalarClass(value)}>{JSON.stringify(value)}</span>
      </div>
    );
  }

  const entries: [string, unknown][] = Array.isArray(value)
    ? value.map((item: unknown, index): [string, unknown] => [String(index), item])
    : Object.entries(value);
  const [opening, closing] = Array.isArray(value) ? ['[', ']'] : ['{', '}'];
  if (entries.length === 0) {
    return (
      <div className="json__node">
        {label}
        <span className="json__bracket">
          {opening}
          {closing}
        </span>
      </div>
    );
  }

  const size = Array.isArray(value)
    ? formatCount(entries.length, 'item')
    : formatCount(entries.length, 'key');
  return (
    <div className="json__node">
      <button
        type="button"
        className="json__toggle"
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <Icon name={open ? 'chevron-down' : 'chevron-right'} size={12} />
        {label}
        <span className="json__bracket">{open ? opening : `${opening} ${size} ${closing}`}</span>
      </button>
      {open && (
        <>
          <div className="json__children">
            {entries.map(([key, item]) => (
              <JsonNode key={key} name={key} value={item} depth={depth + 1} />
            ))}
          </div>
          <span className="json__bracket">{closing}</span>
        </>
      )}
    </div>
  );
}
