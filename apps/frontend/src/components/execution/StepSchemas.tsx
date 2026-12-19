// The input and output schema of the tool a step called, taken from the
// discovery result. A retrieval step calls no MCP tool and has no schema.

import type { ServerDescriptor, StepRun } from '../../api/types';
import type { Resource } from '../../hooks/useResource';
import { findTool } from '../../lib/tools';
import { Disclosure } from '../common/Disclosure';
import { SchemaView } from '../common/SchemaView';

interface StepSchemasProps {
  step: StepRun;
  servers: Resource<ServerDescriptor[]>;
}

export function StepSchemas({ step, servers }: StepSchemasProps) {
  if (step.server === null || step.tool === null) {
    return (
      <p className="muted small">
        Document retrieval runs inside the copilot, not on an MCP server, so it has no tool schema.
      </p>
    );
  }
  if (servers.status === 'loading') {
    return <p className="muted small">Loading the tool schemas.</p>;
  }
  if (servers.status === 'error') {
    return <p className="muted small">The tool schemas could not be loaded: {servers.message}</p>;
  }
  const tool = findTool(servers.data, step.server, step.tool);
  if (tool === null) {
    return (
      <p className="muted small">
        The current discovery result does not list {step.server}.{step.tool}.
      </p>
    );
  }
  return (
    <>
      <Disclosure label="Input schema">
        <SchemaView schema={tool.input_schema} label={`Input schema of ${tool.name}`} />
      </Disclosure>
      <Disclosure label="Output schema">
        <SchemaView schema={tool.output_schema} label={`Output schema of ${tool.name}`} />
      </Disclosure>
    </>
  );
}
