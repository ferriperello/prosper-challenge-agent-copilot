import ExpandLess from '@mui/icons-material/ExpandLess';
import ExpandMore from '@mui/icons-material/ExpandMore';
import { Box, IconButton, Tab, Tabs } from '@mui/material';
import { type ReactNode, useState } from 'react';

export type StripTab = { id: string; label: ReactNode; content: ReactNode };

// The strip under the canvas: tabs, such as Issues and Scenarios, over a short panel
// that scrolls, and a button that folds the panel away. A tab's content is mounted the
// first time it's opened and kept after, so leaving a tab doesn't lose its state (a
// running scenario run keeps polling), and a tab never opened fetches nothing.
export function Strip({ tabs }: { tabs: StripTab[] }) {
  const [chosen, setActive] = useState(tabs[0].id);
  // A tab can go away, such as Changes after a proposal is accepted: then the first shows.
  const active = tabs.some((tab) => tab.id === chosen) ? chosen : tabs[0].id;
  const [opened, setOpened] = useState<string[]>([tabs[0].id]);
  const [open, setOpen] = useState(true);

  const choose = (id: string) => {
    setActive(id);
    setOpen(true);
    if (!opened.includes(id)) setOpened([...opened, id]);
  };

  return (
    <Box sx={{ borderTop: 1, borderColor: 'divider', bgcolor: 'background.paper' }}>
      <Box sx={{ display: 'flex', alignItems: 'center', pr: 1 }}>
        <Tabs
          value={active}
          onChange={(_, id: string) => choose(id)}
          sx={{ flex: 1, minHeight: 36, '& .MuiTab-root': { minHeight: 36, py: 0.5 } }}
        >
          {tabs.map((tab) => (
            <Tab key={tab.id} value={tab.id} label={tab.label} sx={{ textTransform: 'none' }} />
          ))}
        </Tabs>
        <IconButton
          size="small"
          aria-label={open ? 'Fold the strip' : 'Unfold the strip'}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {open ? <ExpandMore /> : <ExpandLess />}
        </IconButton>
      </Box>
      {tabs
        .filter((tab) => opened.includes(tab.id))
        .map((tab) => (
          <Box
            key={tab.id}
            role="tabpanel"
            hidden={!open || tab.id !== active}
            // About five rows, scrolling beyond that.
            sx={{ maxHeight: 220, overflowY: 'auto' }}
          >
            {tab.content}
          </Box>
        ))}
    </Box>
  );
}
