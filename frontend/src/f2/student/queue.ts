/**
 * IndexedDB queue for student answers that are not confirmed by the server yet.
 *
 * Database and store names are English on purpose. Every record stores the
 * attempt, the item, the pending response, the last known server revision and an
 * increasing local sequence. Answer keys, NIE, PINs and session tokens are never
 * written here.
 */

const DB_NAME = "assessment-student-portal";
const DB_VERSION = 1;
const PENDING_STORE = "pending_answers";
const META_STORE = "queue_meta";
const SEQ_KEY = "localSeq";

export interface PendingAnswer {
  attemptId: string;
  itemId: string;
  response: unknown;
  expectedRevision: number;
  localSeq: number;
  updatedAt: number;
}

const memoryPending = new Map<string, PendingAnswer>();
let memorySeq = 0;
let dbPromise: Promise<IDBDatabase | null> | null = null;

function memoryKey(entry: Pick<PendingAnswer, "attemptId" | "itemId">): string {
  return `${entry.attemptId}:${entry.itemId}`;
}

function openDatabase(): Promise<IDBDatabase | null> {
  if (dbPromise) return dbPromise;
  dbPromise = new Promise((resolve) => {
    if (typeof indexedDB === "undefined") {
      resolve(null);
      return;
    }
    let request: IDBOpenDBRequest;
    try {
      request = indexedDB.open(DB_NAME, DB_VERSION);
    } catch {
      resolve(null);
      return;
    }
    request.onupgradeneeded = () => {
      const database = request.result;
      if (!database.objectStoreNames.contains(PENDING_STORE)) {
        database.createObjectStore(PENDING_STORE, { keyPath: ["attemptId", "itemId"] });
      }
      if (!database.objectStoreNames.contains(META_STORE)) {
        database.createObjectStore(META_STORE, { keyPath: "key" });
      }
    };
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => resolve(null);
    request.onblocked = () => resolve(null);
  });
  return dbPromise;
}

export async function readLocalSeq(): Promise<number> {
  const database = await openDatabase();
  if (!database) return memorySeq;
  try {
    return await new Promise<number>((resolve) => {
      const transaction = database.transaction(META_STORE, "readonly");
      const request = transaction.objectStore(META_STORE).get(SEQ_KEY);
      request.onsuccess = () => {
        const record = request.result as { key: string; value: number } | undefined;
        resolve(typeof record?.value === "number" ? record.value : 0);
      };
      request.onerror = () => resolve(0);
    });
  } catch {
    return memorySeq;
  }
}

export async function putPending(entry: PendingAnswer): Promise<void> {
  const database = await openDatabase();
  memoryPending.set(memoryKey(entry), entry);
  memorySeq = Math.max(memorySeq, entry.localSeq);
  if (!database) return;
  try {
    await new Promise<void>((resolve) => {
      const transaction = database.transaction([PENDING_STORE, META_STORE], "readwrite");
      transaction.objectStore(PENDING_STORE).put(entry);
      const meta = transaction.objectStore(META_STORE);
      const read = meta.get(SEQ_KEY);
      read.onsuccess = () => {
        const record = read.result as { key: string; value: number } | undefined;
        const current = typeof record?.value === "number" ? record.value : 0;
        meta.put({ key: SEQ_KEY, value: Math.max(current, entry.localSeq) });
      };
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => resolve();
      transaction.onabort = () => resolve();
    });
  } catch {
    // The in-memory copy above keeps the newest answer for this tab.
  }
}

export async function listPending(attemptId: string): Promise<PendingAnswer[]> {
  const database = await openDatabase();
  if (!database) {
    return Array.from(memoryPending.values())
      .filter((entry) => entry.attemptId === attemptId)
      .sort((left, right) => left.localSeq - right.localSeq);
  }
  try {
    return await new Promise<PendingAnswer[]>((resolve) => {
      const transaction = database.transaction(PENDING_STORE, "readonly");
      const request = transaction.objectStore(PENDING_STORE).getAll();
      request.onsuccess = () => {
        const records = (request.result as PendingAnswer[]).filter(
          (entry) => entry.attemptId === attemptId,
        );
        records.sort((left, right) => left.localSeq - right.localSeq);
        resolve(records);
      };
      request.onerror = () => resolve([]);
    });
  } catch {
    return [];
  }
}

/**
 * Delete a queued answer only when it is still the newest local version. A newer
 * edit made during the request must survive the flush.
 */
export async function deletePendingIfLatest(
  attemptId: string,
  itemId: string,
  localSeq: number,
): Promise<void> {
  const key = memoryKey({ attemptId, itemId });
  const memoryEntry = memoryPending.get(key);
  if (memoryEntry && memoryEntry.localSeq === localSeq) memoryPending.delete(key);
  const database = await openDatabase();
  if (!database) return;
  try {
    await new Promise<void>((resolve) => {
      const transaction = database.transaction(PENDING_STORE, "readwrite");
      const store = transaction.objectStore(PENDING_STORE);
      const read = store.get([attemptId, itemId]);
      read.onsuccess = () => {
        const record = read.result as PendingAnswer | undefined;
        if (record && record.localSeq === localSeq) store.delete([attemptId, itemId]);
      };
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => resolve();
      transaction.onabort = () => resolve();
    });
  } catch {
    // Nothing else to do: the record stays queued for the next flush.
  }
}

export async function clearAttempt(attemptId: string): Promise<void> {
  for (const key of Array.from(memoryPending.keys())) {
    if (key.startsWith(`${attemptId}:`)) memoryPending.delete(key);
  }
  const database = await openDatabase();
  if (!database) return;
  try {
    await new Promise<void>((resolve) => {
      const transaction = database.transaction(PENDING_STORE, "readwrite");
      const store = transaction.objectStore(PENDING_STORE);
      const request = store.getAll();
      request.onsuccess = () => {
        for (const record of request.result as PendingAnswer[]) {
          if (record.attemptId === attemptId) store.delete([attemptId, record.itemId]);
        }
      };
      transaction.oncomplete = () => resolve();
      transaction.onerror = () => resolve();
      transaction.onabort = () => resolve();
    });
  } catch {
    // Leaving stale records is safer than throwing after a confirmed submission.
  }
}
