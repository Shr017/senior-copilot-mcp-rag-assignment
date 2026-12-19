// One tool as its MCP server advertises it: name, description, whether it
// only reads or also writes, whether a write needs approval, and its schemas.

import type { ToolDescriptor } from '../../api/types';
import { Badge } from '../common/Badge';
import { Disclosure } from '../common/Disclosure';
import { SchemaView } from '../common/SchemaView';

interface ToolEntryProps {
  tool: ToolDescriptor;
}

export function ToolEntry({ tool }: ToolEntryProps) {
  return (
    <li className="tool">
      <div className="tool__header">
        <code className="tool__name">{tool.name}</code>
        {tool.read_only ? (
          <Badge tone="neutral" icon="eye">
            Read-only
          </Badge>
        ) : (
          <Badge tone="warning" icon="pencil">
            Write
          </Badge>
        )}
        {tool.requires_approval && (
          <Badge tone="attention" icon="lock">
            Requires approval
          </Badge>
        )}
      </div>
      <p className="tool__title">{tool.title}</p>
      <p className="tool__description">{tool.description}</p>
      <div className="tool__schemas">
        <Disclosure label="Input schema">
          <SchemaView schema={tool.input_schema} label={`Input schema of ${tool.name}`} />
        </Disclosure>
        <Disclosure label="Output schema">
          <SchemaView schema={tool.output_schema} label={`Output schema of ${tool.name}`} />
        </Disclosure>
      </div>
    </li>
  );
}
