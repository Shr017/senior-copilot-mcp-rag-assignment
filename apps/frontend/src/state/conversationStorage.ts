// Remembers the conversation identifier for the lifetime of the browser tab,
// so that reloading the page continues the same conversation.

const STORAGE_KEY = 'operations-copilot.conversation-id';

export function readConversationId(): string | null {
  return window.sessionStorage.getItem(STORAGE_KEY);
}

export function writeConversationId(conversationId: string): void {
  window.sessionStorage.setItem(STORAGE_KEY, conversationId);
}

export function clearConversationId(): void {
  window.sessionStorage.removeItem(STORAGE_KEY);
}
