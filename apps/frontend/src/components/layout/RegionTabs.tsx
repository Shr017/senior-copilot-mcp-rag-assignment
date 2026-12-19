// The switch between the three regions of the investigation view. It is
// shown on narrow screens only, where one region is visible at a time; on
// wide screens the regions stand side by side and the switch is hidden.

import './RegionTabs.css';

export type Region = 'chat' | 'execution' | 'evidence';

const REGIONS: { id: Region; label: string }[] = [
  { id: 'chat', label: 'Chat' },
  { id: 'execution', label: 'Execution' },
  { id: 'evidence', label: 'Evidence' },
];

interface RegionTabsProps {
  active: Region;
  onChange: (region: Region) => void;
}

export function RegionTabs({ active, onChange }: RegionTabsProps) {
  return (
    <nav className="region-tabs" aria-label="Regions of the investigation">
      {REGIONS.map((region) => (
        <button
          key={region.id}
          type="button"
          className="region-tabs__tab"
          aria-current={region.id === active ? 'true' : undefined}
          onClick={() => onChange(region.id)}
        >
          {region.label}
        </button>
      ))}
    </nav>
  );
}
