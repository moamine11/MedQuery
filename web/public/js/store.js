// Conversation history state for the sidebar (SRS CHAT-03).
import { api } from './api.js';

const listeners = new Set();
const emit = () => listeners.forEach((fn) => fn(convos));

export const convos = {
  items: [],
  active: null,
  loaded: false,
  seen: new Set(),
  async refresh() {
    try {
      const r = await api('/conversations', { timeout: 8000 });
      this.items = r.conversations;
      this.loaded = true;
    } catch { /* keep the last known list */ }
    emit();
  },
  setActive(id) { this.active = id; emit(); },
  remove(id) { this.items = this.items.filter((c) => c.id !== id); emit(); },
  subscribe(fn) { listeners.add(fn); return () => listeners.delete(fn); },
};
