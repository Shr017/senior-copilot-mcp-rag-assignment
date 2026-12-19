// The investigation view: chat, execution and evidence. On wide screens the
// three regions stand side by side; on narrow screens the tabs choose one.

import type { ReactNode } from 'react';
import { RegionTabs, type Region } from './RegionTabs';
import './Workspace.css';

interface WorkspaceProps {
  activeRegion: Region;
  onRegionChange: (region: Region) => void;
  chat: ReactNode;
  execution: ReactNode;
  evidence: ReactNode;
}

export function Workspace({
  activeRegion,
  onRegionChange,
  chat,
  execution,
  evidence,
}: WorkspaceProps) {
  return (
    <div className="workspace">
      <RegionTabs active={activeRegion} onChange={onRegionChange} />
      <div className="workspace__regions" data-active-region={activeRegion}>
        <section className="workspace__region" data-region="chat" aria-label="Chat">
          {chat}
        </section>
        <section className="workspace__region" data-region="execution" aria-label="Execution">
          {execution}
        </section>
        <section className="workspace__region" data-region="evidence" aria-label="Evidence">
          {evidence}
        </section>
      </div>
    </div>
  );
}
