import '@xyflow/react/dist/style.css';
import { Button } from '@mui/material';
import {
  Background,
  BackgroundVariant,
  type Connection,
  Controls,
  type Edge,
  type NodeChangeset,
  Panel,
  ReactFlow,
  useReactFlow,
  useReactFlowStoreApi,
} from '@xyflow/react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useShallow } from 'zustand/react/shallow';
import { CallsOverlayControl, useCallTraffic } from './calls-overlay';
import { useEditorStore } from './editor.store';
import {
  type ChangeMarks,
  END,
  type Graph,
  type Layout,
  type NodeId,
  nodesOf,
  START,
} from './editor.types';
import {
  type FlowNode,
  type FlowNodeCache,
  type Measured,
  toFlowEdges,
  toFlowNodes,
} from './graph-to-flow';
import { LabelledEdge } from './labelled-edge';
import { MarkerNodeView } from './marker-node';
import { NodeCard } from './node-card';

// Defined once, outside the component: React Flow warns when these objects change.
const nodeTypes = { card: NodeCard, marker: MarkerNodeView };
const edgeTypes = { labelled: LabelledEdge, marker: LabelledEdge };

const isMarker = (id: string) => id === START || id === END;

// A graph the canvas shows instead of the draft, such as a Copilot proposal under review:
// with its own node ids and layout, and each node's and edge's change.
export interface CanvasView {
  graph: Graph;
  nodeIds: NodeId[];
  layout: Layout;
  changes: ChangeMarks;
}

// The React Flow canvas. It draws what the store holds and turns every gesture into a
// store action: React Flow never owns the graph. Read-only, it still pans, zooms and
// selects, but nothing moves, connects, is added or is deleted. `versions` are the
// agent's saved versions, which the calls overlay counts.
// The edges a delete removes for themselves. The edges of a deleted card are `deleteNode`'s:
// it keeps the ones into a name another node still has.
export const ownEdges = <E extends Edge>(edges: E[], deletedNodes: { id: string }[]) => {
  const gone = new Set(deletedNodes.map((node) => node.id));
  return edges.filter((edge) => !gone.has(edge.source) && !gone.has(edge.target));
};

export function Canvas({
  agentId,
  versions,
  readOnly = false,
  view = null,
}: {
  agentId: string;
  versions: number[];
  readOnly?: boolean;
  // Shown instead of the draft; selection still goes through the store, by the view's ids.
  view?: CanvasView | null;
}) {
  // While a proposal is open, the canvas and the side panel read a separate review graph
  // (the proposal plus what it removed) instead of the draft, which never holds it.
  // `useShallow` re-renders only when one of these values changes, not on every store update.
  const draft = useEditorStore(
    useShallow((s) => ({
      graph: s.graph,
      nodeIds: s.nodeIds,
      layout: s.layout,
      selection: s.selection,
      marks: s.marks,
      activeNode: s.activeNode,
    })),
  );
  const { selection } = draft;
  // A view has no marks, no live call and no traffic: those belong to the draft.
  const { graph, nodeIds, layout } = view ?? draft;
  const marks = view ? noMarks : draft.marks;
  const activeNode = view ? null : draft.activeNode;
  const changes = view?.changes ?? null;
  const actions = useEditorStore.getState();
  const calls = useCallTraffic(agentId, versions);
  const traffic = view ? null : calls.traffic;

  // React Flow measures each node; a node object passed without its size is hidden until
  // measured again, so sizes are kept here and passed back in.
  const [measured, setMeasured] = useState<ReadonlyMap<string, Measured>>(new Map());
  const cache = useRef<FlowNodeCache>(new Map()).current;

  const nodes = useMemo(
    () =>
      toFlowNodes(
        { graph, nodeIds, layout, selection, marks, activeNode, traffic, changes },
        measured,
        cache,
      ),
    [graph, nodeIds, layout, selection, marks, activeNode, traffic, changes, measured, cache],
  );
  const edges = useMemo(
    () => toFlowEdges(graph, nodeIds, selection, marks, traffic, changes),
    [graph, nodeIds, selection, marks, traffic, changes],
  );

  const onNodesChange = useCallback(
    (changes: NodeChangeset<FlowNode>) => {
      // React Flow 13 hands over a changeset, which iterates like an array of changes.
      const sizes: [string, Measured][] = [];
      for (const change of changes) {
        if (change.type === 'dimensions' && change.dimensions)
          sizes.push([change.id, change.dimensions]);
        if (change.type === 'position' && change.position) {
          actions.moveNode(change.id, Math.round(change.position.x), Math.round(change.position.y));
        }
      }
      if (sizes.length) setMeasured((prev) => new Map([...prev, ...sizes]));
    },
    [actions],
  );

  // Delete and Backspace: the selected card or edge, and React Flow adds every edge of a deleted card.
  const onDelete = useCallback(
    ({ nodes: gone, edges: cut }: { nodes: FlowNode[]; edges: Edge[] }) => {
      for (const node of gone) if (!isMarker(node.id)) actions.deleteNode(node.id);
      for (const edge of ownEdges(cut, gone)) {
        if (edge.target === END) actions.setEnd(edge.source, false);
        else if (edge.type === 'labelled')
          actions.deleteEdge(edge.source, String(edge.data?.function));
      }
    },
    [actions],
  );

  const onConnect = useCallback(
    ({ source, target }: Connection) => {
      if (source === START && !isMarker(target)) actions.setInitialNode(target);
      else if (target === END && !isMarker(source)) actions.setEnd(source, true);
      else if (!isMarker(source) && !isMarker(target)) actions.connect(source, target);
    },
    [actions],
  );

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      nodeTypes={nodeTypes}
      edgeTypes={edgeTypes}
      onNodesChange={onNodesChange}
      onDelete={onDelete}
      onConnect={onConnect}
      onNodeClick={(_, node) => !isMarker(node.id) && actions.select({ kind: 'node', id: node.id })}
      onEdgeClick={(_, edge) =>
        edge.type === 'labelled' &&
        actions.select({ kind: 'edge', source: edge.source, function: String(edge.data?.function) })
      }
      onPaneClick={() => actions.select(null)}
      // Selection lives in the store: one element at a time, no box selection.
      selectionKeyCode={null}
      multiSelectionKeyCode={null}
      deleteKeyCode={readOnly ? null : ['Backspace', 'Delete']}
      nodesDraggable={!readOnly}
      nodesConnectable={!readOnly}
      fitView
      fitViewOptions={{ padding: 0.2 }}
      proOptions={{ hideAttribution: true }}
      // A dark canvas under white cards, whatever the OS mode: React Flow's stylesheet
      // would otherwise follow it.
      style={{ colorScheme: 'dark' }}
    >
      <Background variant={BackgroundVariant.Dots} gap={18} size={1} color="#4b5563" />
      <Controls showInteractive={false} />
      <FollowActiveNode />
      <FitWhenShown cards={view ? nodeIds.length : null} />
      {!readOnly && (
        <Panel position="top-left">
          <AddNodeButton />
        </Panel>
      )}
      {!view && (
        <Panel position="top-right">
          <CallsOverlayControl {...calls} />
        </Panel>
      )}
    </ReactFlow>
  );
}

const noMarks: never[] = [];

// Fits the whole graph in view when a view starts or ends, and when a view gains or loses
// cards, so a proposal's new nodes are never off screen. `cards` is null for the draft.
function FitWhenShown({ cards }: { cards: number | null }) {
  const { fitView } = useReactFlow();
  const first = useRef(true);
  // biome-ignore lint/correctness/useExhaustiveDependencies: fit again each time `cards` changes.
  useEffect(() => {
    // The first render is fitted by `fitView` on the canvas itself.
    if (first.current) {
      first.current = false;
      return;
    }
    // After React Flow has the new nodes.
    const frame = requestAnimationFrame(() => void fitView({ padding: 0.2, duration: 300 }));
    return () => cancelAnimationFrame(frame);
  }, [cards, fitView]);
  return null;
}

// Zooms to the card a live call is in each time the call moves, so it stays in sight.
function FollowActiveNode() {
  const { fitView } = useReactFlow();
  // The first card with the active node's name, as edges to a duplicated name go there.
  const activeId = useEditorStore((s) => {
    if (s.activeNode === null) return null;
    const index = nodesOf(s.graph).findIndex((node) => (node.name ?? '') === s.activeNode);
    return index === -1 ? null : s.nodeIds[index];
  });

  useEffect(() => {
    if (activeId)
      void fitView({ nodes: [{ id: activeId }], duration: 600, maxZoom: 1.1, padding: 0.5 });
  }, [activeId, fitView]);

  return null;
}

// Adds a node at the centre of what the user is looking at, moved to the nearest free
// spot, so a new card never lands off-screen or under another one.
function AddNodeButton() {
  const { screenToFlowPosition } = useReactFlow();
  const flowStore = useReactFlowStoreApi();
  const addNode = useEditorStore((s) => s.addNode);

  const add = () => {
    const pane = flowStore.optionsStore.getState().domNode;
    if (!pane) return;
    const rect = pane.getBoundingClientRect();
    addNode(screenToFlowPosition({ x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 }));
  };

  return (
    <Button variant="contained" size="small" onClick={add}>
      Add node
    </Button>
  );
}
