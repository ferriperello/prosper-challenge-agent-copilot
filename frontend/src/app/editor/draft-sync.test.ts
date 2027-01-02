import scheduler from '../../../../backend/example_flow.json';
import {
  AUTOSAVE_MS,
  type DraftApi,
  DraftSync,
  pendingSave,
  useSaveStatus,
  VALIDATE_MS,
} from './draft-sync';
import { useEditorStore } from './editor.store';
import type { Graph, Issue } from './editor.types';

const store = () => useEditorStore.getState();
const idOf = (name: string) =>
  store().nodeIds[(store().graph.nodes ?? []).findIndex((n) => n.name === name)];
const status = () => useSaveStatus.getState().status;

const missingPrompt: Issue = {
  severity: 'error',
  message: 'Node "offer_times" has no task message.',
  node: 'offer_times',
  function: null,
};

// A backend that answers at once, with no issues and version 2.
const fakeApi = () => ({
  saveDraft: vi.fn<DraftApi['saveDraft']>().mockResolvedValue([]),
  validate: vi.fn<DraftApi['validate']>().mockResolvedValue([]),
  saveVersion: vi.fn<DraftApi['saveVersion']>().mockResolvedValue({ version: 2 }),
});

let api: ReturnType<typeof fakeApi>;
let sync: DraftSync;

beforeEach(() => {
  vi.useFakeTimers();
  store().load('scheduler', structuredClone(scheduler) as Graph, {}, []);
  api = fakeApi();
  sync = new DraftSync('scheduler', api);
  sync.start();
});

afterEach(() => {
  sync.stop();
  vi.useRealTimers();
});

describe('DraftSync', () => {
  it('sends nothing while nothing changed', async () => {
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS * 2);
    expect(api.saveDraft).not.toHaveBeenCalled();
    expect(api.validate).not.toHaveBeenCalled();
    expect(status()).toBe('saved');
  });

  it('sends only the layout after a card was dragged', async () => {
    store().moveNode(idOf('confirm'), 900, 120);
    expect(status()).toBe('unsaved');

    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS);
    expect(api.saveDraft).toHaveBeenCalledTimes(1);
    const [agentId, body] = api.saveDraft.mock.calls[0];
    expect(agentId).toBe('scheduler');
    expect(Object.keys(body)).toEqual(['layout']);
    expect(body.layout?.confirm).toEqual({ x: 900, y: 120 });
    expect(status()).toBe('saved');
  });

  it("keeps the agent's persona, voice and model when a node changes", async () => {
    store().updateNode(idOf('confirm'), {
      task_messages: [{ role: 'developer', content: 'Read the booking back and say goodbye.' }],
    });
    await sync.flush();

    const sent = api.saveDraft.mock.calls[0][1].graph;
    expect(sent).toMatchObject({
      persona: scheduler.persona,
      voice_id: scheduler.voice_id,
      model: scheduler.model,
    });
  });

  it('validates once, a second after the last edit', async () => {
    for (const persona of ['Y', 'Yo', 'You']) {
      store().updateAgent({ persona });
      await vi.advanceTimersByTimeAsync(VALIDATE_MS / 2);
    }
    expect(api.validate).not.toHaveBeenCalled();

    await vi.advanceTimersByTimeAsync(VALIDATE_MS);
    expect(api.validate).toHaveBeenCalledTimes(1);
    expect(api.validate.mock.calls[0][0].persona).toBe('You');
  });

  it('flushes at once, without waiting for the autosave', async () => {
    store().updateAgent({ name: 'Riverside Clinic' });
    await sync.flush();
    expect(api.saveDraft).toHaveBeenCalledTimes(1);
    expect(api.saveDraft.mock.calls[0][1].graph?.name).toBe('Riverside Clinic');
  });

  it('drops issues for a graph that changed since it was validated', async () => {
    let answer: (issues: Issue[]) => void = () => {};
    api.validate.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));

    store().updateNode(idOf('offer_times'), { task_messages: [] });
    await vi.advanceTimersByTimeAsync(VALIDATE_MS);
    store().updateNode(idOf('offer_times'), {
      task_messages: [{ role: 'developer', content: 'Offer three free slots.' }],
    });
    answer([missingPrompt]);
    await vi.advanceTimersByTimeAsync(0);

    expect(store().issues).toEqual([]);
  });

  it('keeps a failed draft pending, and sends it again on the next tick', async () => {
    api.saveDraft.mockRejectedValueOnce(new Error('offline'));
    store().updateAgent({ name: 'Riverside Clinic' });

    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS);
    expect(status()).toBe('failed');
    await vi.advanceTimersByTimeAsync(AUTOSAVE_MS);
    expect(api.saveDraft).toHaveBeenCalledTimes(2);
    expect(api.saveDraft.mock.calls[1][1].graph?.name).toBe('Riverside Clinic');
    expect(status()).toBe('saved');
  });

  it('sends the pending draft when stopped', async () => {
    store().updateAgent({ name: 'Riverside Clinic' });
    sync.stop();
    await vi.advanceTimersByTimeAsync(0);
    expect(api.saveDraft).toHaveBeenCalledTimes(1);
  });

  it('holds a reopened editor back until the save it left when stopped has landed', async () => {
    let land: (issues: Issue[]) => void = () => {};
    api.saveDraft.mockReturnValueOnce(
      new Promise((resolve) => {
        land = resolve;
      }),
    );
    store().updateAgent({ persona: 'Warm and brief.' });
    sync.stop();

    let reopened = false;
    void pendingSave('scheduler').then(() => {
      reopened = true;
    });
    await vi.advanceTimersByTimeAsync(0);
    expect(reopened).toBe(false);

    land([]);
    await vi.advanceTimersByTimeAsync(0);
    expect(reopened).toBe(true);
  });

  it('flushes before saving a version', async () => {
    store().updateAgent({ name: 'Riverside Clinic' });
    await expect(sync.save()).resolves.toEqual({ version: 2 });
    expect(api.saveDraft.mock.invocationCallOrder[0]).toBeLessThan(
      api.saveVersion.mock.invocationCallOrder[0],
    );
  });

  it('marks the errors of a refused save, and clears the mark once validation stops reporting it', async () => {
    api.saveVersion.mockResolvedValueOnce({ issues: [missingPrompt] });
    await sync.save();
    expect(store().marks).toEqual([missingPrompt]);
    expect(store().issues).toEqual([missingPrompt]);

    store().updateNode(idOf('offer_times'), {
      task_messages: [{ role: 'developer', content: 'Offer three free slots.' }],
    });
    await vi.advanceTimersByTimeAsync(VALIDATE_MS);
    expect(store().marks).toEqual([]);
  });

  it('lets a call run on a draft without errors, after sending what was pending', async () => {
    store().updateAgent({ name: 'Riverside Clinic' });
    await expect(sync.readyForCall()).resolves.toBe(true);
    expect(api.saveDraft).toHaveBeenCalledTimes(1);
    expect(api.validate).toHaveBeenCalledWith(store().graph);
    expect(api.saveDraft.mock.invocationCallOrder[0]).toBeLessThan(
      api.validate.mock.invocationCallOrder[0],
    );
  });

  it('refuses a call on a draft with errors, and marks them', async () => {
    const unreachable: Issue = { ...missingPrompt, severity: 'warning', message: 'Unreachable.' };
    api.validate.mockResolvedValueOnce([missingPrompt, unreachable]);
    await expect(sync.readyForCall()).resolves.toBe(false);
    expect(store().marks).toEqual([missingPrompt]);
    expect(store().issues).toEqual([missingPrompt, unreachable]);
  });
});
