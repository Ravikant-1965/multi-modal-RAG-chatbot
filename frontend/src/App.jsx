import { useState, useEffect, useCallback } from 'react'
import './App.css'

import { ChatInput } from './components/ChatInput'
import ChatMessages from './components/ChatMessages'
import { ChatSidebar } from './components/ChatSidebar'
import { DeleteChatModal } from './components/DeleteChatModal'

const API_BASE = 'http://localhost:8000'

function mapApiMessages(apiMessages) {
  return (apiMessages || []).map((msg) => ({
    id: crypto.randomUUID(),
    sender: msg.role === 'user' ? 'user' : 'robot',
    message: msg.content,
  }))
}

function App() {
  const [chatMessages, setChatMessages] = useState([])
  const [chats, setChats] = useState([])
  const [currentChatPath, setCurrentChatPath] = useState(null)
  const [isLoading, setIsLoading] = useState(false)
  const [chatToDelete, setChatToDelete] = useState(null)

  const refreshChats = useCallback(async (syncMessages = false) => {
    try {
      const res = await fetch(`${API_BASE}/api/chats`)
      if (!res.ok) return
      const data = await res.json()
      setChats(data.chats || [])
      setCurrentChatPath(data.current_path ?? null)
      if (syncMessages) {
        setChatMessages(mapApiMessages(data.messages))
      }
    } catch (error) {
      console.error('Error loading chats:', error)
    }
  }, [])

  useEffect(() => {
    refreshChats(true)
  }, [refreshChats])

  async function handleNewChat() {
    if (isLoading) return
    try {
      const res = await fetch(`${API_BASE}/api/chats/new`, { method: 'POST' })
      if (!res.ok) return
      setChatMessages([])
      setCurrentChatPath(null)
    } catch (error) {
      console.error('Error starting new chat:', error)
    }
  }

  async function handleSelectChat(path) {
    if (isLoading || path === currentChatPath) return
    try {
      const res = await fetch(`${API_BASE}/api/chats/resume`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path }),
      })
      if (!res.ok) return
      const data = await res.json()
      setCurrentChatPath(data.current_path ?? path)
      setChatMessages(mapApiMessages(data.messages))
    } catch (error) {
      console.error('Error resuming chat:', error)
    }
  }

  async function handleConfirmDelete() {
    if (!chatToDelete || isLoading) return
    const targetPath = chatToDelete.path
    setChatToDelete(null)

    try {
      const res = await fetch(`${API_BASE}/api/chats`, {
        method: 'DELETE',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: targetPath }),
      })
      if (!res.ok) return
      const data = await res.json()
      setCurrentChatPath(data.current_path ?? null)
      if (targetPath === currentChatPath) {
        setChatMessages([])
      }
      await refreshChats(false)
    } catch (error) {
      console.error('Error deleting chat:', error)
    }
  }

  return (
    <div className="app-layout">
      <ChatSidebar
        chats={chats}
        currentChatPath={currentChatPath}
        onNewChat={handleNewChat}
        onSelectChat={handleSelectChat}
        onRequestDelete={setChatToDelete}
        disabled={isLoading}
      />

      <main className="chat-main">
        <div className="app-container">
          <ChatMessages chatMessages={chatMessages} />

          <ChatInput
            setChatMessages={setChatMessages}
            isLoading={isLoading}
            setIsLoading={setIsLoading}
            onMessageComplete={() => refreshChats(false)}
          />
        </div>
      </main>

      <DeleteChatModal
        chat={chatToDelete}
        onConfirm={handleConfirmDelete}
        onCancel={() => setChatToDelete(null)}
      />
    </div>
  )
}

export default App
