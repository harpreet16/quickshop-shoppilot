import type { ChatMessage } from '@/types'

// The chat is kept in sessionStorage: it survives a refresh, but is gone when the tab is closed.
// The backend deletes a chat after two hours idle, so a saved chat older than that is dropped here too.
const STORAGE_KEY = 'quickshop.chat'
export const SESSION_IDLE_MS = 2 * 60 * 60 * 1000

interface SavedChat {
  sessionId: string | null
  messages: ChatMessage[]
  updatedAt: number
}

export function saveChat(sessionId: string | null, messages: ChatMessage[]): void {
  try {
    const saved: SavedChat = { sessionId, messages, updatedAt: Date.now() }
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(saved))
  } catch {
    // storage full or blocked: the chat still works, it just will not survive a refresh
  }
}

export function clearChat(): void {
  try {
    sessionStorage.removeItem(STORAGE_KEY)
  } catch {
    // nothing to clear
  }
}

export function loadChat(): { sessionId: string | null; messages: ChatMessage[] } | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY)
    if (!raw) return null
    const saved = JSON.parse(raw) as Partial<SavedChat>
    if (!Array.isArray(saved.messages) || typeof saved.updatedAt !== 'number') return null
    if (Date.now() - saved.updatedAt > SESSION_IDLE_MS) {
      clearChat()
      return null
    }
    return {
      sessionId: typeof saved.sessionId === 'string' ? saved.sessionId : null,
      // dates are saved as text, so turn them back into dates
      messages: saved.messages.map((message) => ({ ...message, timestamp: new Date(message.timestamp) })),
    }
  } catch {
    return null
  }
}
