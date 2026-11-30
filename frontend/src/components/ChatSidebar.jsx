import './ChatSidebar.css'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

function formatChatDate(dateStr) {
  if (!dateStr) return ''
  // Expected backend format: "YYYY-MM-DD HH:MM:SS"
  const match = /^(\d{4})-(\d{2})-(\d{2})\s+(\d{2}):(\d{2})/.exec(dateStr)
  if (!match) return dateStr

  const monthIndex = Number(match[2]) - 1
  const day = Number(match[3])
  const hours = match[4]
  const minutes = match[5]
  const monthName = MONTHS[monthIndex] || match[2]

  return `${day} ${monthName}, ${hours}:${minutes}`
}

export function ChatSidebar({
  chats,
  currentChatPath,
  onNewChat,
  onSelectChat,
  onRequestDelete,
  disabled,
}) {
  return (
    <aside className="chat-sidebar">
      <div className="chat-sidebar-header">Chats</div>

      <div className="new-chat-wrapper">
        <button
          type="button"
          className="new-chat-btn"
          onClick={onNewChat}
          disabled={disabled}
        >
          + New Chat
        </button>
      </div>

      <div className="chat-list">
        {chats.map((chat) => {
          const isActive = chat.path === currentChatPath
          return (
            <div
              key={chat.path}
              className={`chat-list-item ${isActive ? 'active' : ''}`}
              onClick={() => {
                if (!disabled) onSelectChat(chat.path)
              }}
              role="button"
              tabIndex={0}
              onKeyDown={(e) => {
                if ((e.key === 'Enter' || e.key === ' ') && !disabled) {
                  e.preventDefault()
                  onSelectChat(chat.path)
                }
              }}
            >
              <div className="chat-item-info">
                <div className="chat-item-title" title={chat.title}>
                  {chat.title}
                </div>
                <div className="chat-item-date">
                  {formatChatDate(chat.updated)}
                </div>
              </div>

              <button
                type="button"
                className="chat-item-menu-btn"
                title="Delete chat"
                aria-label={`Delete ${chat.title}`}
                disabled={disabled}
                onClick={(e) => {
                  e.stopPropagation()
                  onRequestDelete(chat)
                }}
              >
                <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
                  <circle cx="3" cy="8" r="1.4" />
                  <circle cx="8" cy="8" r="1.4" />
                  <circle cx="13" cy="8" r="1.4" />
                </svg>
              </button>
            </div>
          )
        })}
      </div>
    </aside>
  )
}
