export type AccessEvent = {
  evento_id: string; tenant: string; visitante_id: string; evento: string;
  recurso: string; dispositivo: string; dados: Record<string, unknown>;
};
type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem' | 'key' | 'length'>;
type Transport = (event: AccessEvent) => Promise<'ok' | 'retry' | 'discard'>;
const PREFIX = 'elo_acesso_pendente_v1:';

/** Each event has its own key, so tabs do not overwrite one another's queue. */
export class AccessOutbox {
  private queue = new Map<string, AccessEvent>();
  private running: Promise<void> | null = null;

  constructor(private store: Store | undefined, private send: Transport) {
    try {
      for (let i = 0; store && i < store.length; i++) {
        const key = store.key(i);
        if (!key?.startsWith(PREFIX)) continue;
        try {
          const event = JSON.parse(store.getItem(key) || 'null') as AccessEvent | null;
          if (event && typeof event.evento_id === 'string' && typeof event.tenant === 'string' && typeof event.evento === 'string' && typeof event.visitante_id === 'string' && key === PREFIX + event.evento_id) this.queue.set(event.evento_id, event);
        } catch { /* Ignore an unreadable pending item. */ }
      }
    } catch { /* A blocked local store must not break navigation or sharing. */ }
  }

  enqueue(event: AccessEvent) {
    this.queue.set(event.evento_id, event);
    try { this.store?.setItem(PREFIX + event.evento_id, JSON.stringify(event)); } catch { /* Keep the in-memory copy. */ }
  }

  get pending() { return this.queue.size; }

  flush(): Promise<void> {
    if (this.running) return this.running;
    const drain = async () => {
      for (const [id, event] of this.queue) {
        let result: 'ok' | 'retry' | 'discard';
        try { result = await this.send(event); } catch { break; }
        if (result === 'retry') break;
        this.queue.delete(id);
        try { this.store?.removeItem(PREFIX + id); } catch { /* Server deduplicates retries after reload. */ }
      }
    };
    this.running = drain().finally(() => { this.running = null; });
    return this.running;
  }
}

export function eventId(): string {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
    const value = Math.floor(Math.random() * 16);
    return (c === 'x' ? value : (value & 3) | 8).toString(16);
  });
}
