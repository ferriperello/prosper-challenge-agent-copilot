import { create } from 'zustand';
import { useEditorStore } from './editor.store';
import type { Graph, Issue, Layout } from './editor.types';

// What the sync needs from the backend, and nothing more, so tests pass plain functions.
export interface DraftApi {
  saveDraft: (agentId: string, body: { graph?: Graph; layout?: Layout }) => Promise<Issue[]>;
  validate: (graph: Graph) => Promise<Issue[]>;
  // A saved version's number, or the issues that refused it.
  saveVersion: (agentId: string) => Promise<SaveResult>;
}

export type SaveResult = { version: number } | { issues: Issue[] };
export type SaveStatus = 'saved' | 'unsaved' | 'saving' | 'failed';

export const AUTOSAVE_MS = 30_000;
export const VALIDATE_MS = 1_000;

// The autosave status of the open editor, for the header.
export const useSaveStatus = create<{ status: SaveStatus }>(() => ({ status: 'saved' }));

type Snapshot = { graph: Graph; layout: Layout };

// The save a closed editor left running, per agent.
const leaving = new Map<string, Promise<void>>();

// Resolves once the save a closed editor left for this agent has landed, so a reopened
// editor never loads the draft from before it.
export const pendingSave = (agentId: string): Promise<void> =>
  leaving.get(agentId) ?? Promise.resolve();

// Keeps the backend's draft in step with the editor store:
// - autosave: every 30 s while the graph or layout changed, sending only what changed;
// - flush: sends the pending draft at once, before Save, a test call or a Copilot request;
// - live validation: 1 s after the last graph change, the issues refresh;
// - Save: flush, then save a version; a refusal marks the faulty nodes and edges.
// Changes are found by identity: every store action replaces the graph or layout it edits.
// Issues for a graph that changed since it was sent are dropped; a newer answer follows.
export class DraftSync {
  // What the backend's draft holds, as far as this sync knows.
  private sent: Snapshot;
  // Draft saves run one after another, so an older body never lands after a newer one.
  private queue: Promise<void> = Promise.resolve();
  private saving = false;
  private failed = false;
  private stopped = false;
  private unsubscribe = () => {};
  private autosaveTimer: ReturnType<typeof setInterval> | undefined;
  private validateTimer: ReturnType<typeof setTimeout> | undefined;

  constructor(
    private readonly agentId: string,
    private readonly api: DraftApi,
  ) {
    this.sent = current();
  }

  // Starts from the store as it is now, which is taken to match the backend's draft.
  start(): void {
    this.sent = current();
    this.showStatus();
    this.unsubscribe = useEditorStore.subscribe((state, prev) => {
      if (state.graph !== prev.graph) this.scheduleValidation();
      if (state.graph !== prev.graph || state.layout !== prev.layout) this.showStatus();
    });
    this.autosaveTimer = setInterval(() => void this.flush(), AUTOSAVE_MS);
  }

  // Stops listening, and sends what's pending without waiting for the answer, so
  // leaving the editor in the app never loses an edit.
  stop(): void {
    this.unsubscribe();
    clearInterval(this.autosaveTimer);
    clearTimeout(this.validateTimer);
    this.stopped = true;
    // The next editor may load another agent before this save runs, so it takes the
    // store's contents now.
    const last = current();
    const done = this.queue.then(() => this.send(last));
    this.queue = done;
    leaving.set(this.agentId, done);
    // `send` never rejects, so this always runs once the save has landed or failed.
    void done.then(() => {
      if (leaving.get(this.agentId) === done) leaving.delete(this.agentId);
    });
  }

  // Sends the pending draft, if any, and resolves once the backend has answered.
  flush(): Promise<void> {
    this.queue = this.queue.then(() => this.send(current()));
    return this.queue;
  }

  // Before a call on the draft: sends what's pending, validates what was sent, and
  // marks its errors. Resolves to whether the draft can run.
  async readyForCall(): Promise<boolean> {
    await this.flush();
    if (this.failed) throw new Error("The draft couldn't be saved.");
    // What the bot will load: the draft as last sent.
    const graph = this.sent.graph;
    const issues = await this.api.validate(graph);
    applyIfCurrent(graph, issues);
    const errors = issues.filter((issue) => issue.severity === 'error');
    if (errors.length) useEditorStore.getState().markIssues(errors);
    return errors.length === 0;
  }

  // Saves the draft as a new version. A refusal marks its errors on the canvas.
  async save(): Promise<SaveResult> {
    await this.flush();
    if (this.failed) throw new Error("The draft couldn't be saved.");
    const result = await this.api.saveVersion(this.agentId);
    if ('issues' in result) {
      const store = useEditorStore.getState();
      if (store.graph === this.sent.graph) store.setIssues(result.issues);
      store.markIssues(result.issues);
    }
    return result;
  }

  private async send(snapshot: Snapshot): Promise<void> {
    const body: { graph?: Graph; layout?: Layout } = {};
    if (snapshot.graph !== this.sent.graph) body.graph = snapshot.graph;
    if (snapshot.layout !== this.sent.layout) body.layout = snapshot.layout;
    if (!body.graph && !body.layout) return;

    this.saving = true;
    this.showStatus();
    try {
      const issues = await this.api.saveDraft(this.agentId, body);
      this.sent = snapshot;
      this.failed = false;
      applyIfCurrent(snapshot.graph, issues);
    } catch {
      // `sent` stays as it was, so the next flush sends the same changes again.
      this.failed = true;
    } finally {
      this.saving = false;
      this.showStatus();
    }
  }

  // Validates once the edits pause, instead of on every keystroke.
  private scheduleValidation() {
    clearTimeout(this.validateTimer);
    this.validateTimer = setTimeout(() => void this.validate(), VALIDATE_MS);
  }

  private async validate() {
    const { graph } = useEditorStore.getState();
    try {
      applyIfCurrent(graph, await this.api.validate(graph));
    } catch {
      // The panel keeps the last issues; the next change validates again.
    }
  }

  private showStatus() {
    // A stopped sync's late answers must not overwrite the next editor's status.
    if (this.stopped) return;
    const { graph, layout } = useEditorStore.getState();
    const dirty = graph !== this.sent.graph || layout !== this.sent.layout;
    const status: SaveStatus = this.saving
      ? 'saving'
      : this.failed
        ? 'failed'
        : dirty
          ? 'unsaved'
          : 'saved';
    useSaveStatus.setState({ status });
  }
}

const current = (): Snapshot => {
  const { graph, layout } = useEditorStore.getState();
  return { graph, layout };
};

// Issues found for `graph` reach the store only if it still holds that graph.
const applyIfCurrent = (graph: Graph, issues: Issue[]) => {
  const store = useEditorStore.getState();
  if (store.graph === graph) store.setIssues(issues);
};
