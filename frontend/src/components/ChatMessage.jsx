import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import robot_Pic from '../assets/robot.png'
import user_Pic from '../assets/user.png'

import './ChatMessage.css'

export function ChatMessage({ message, sender }) {
  return (
    <div
      className={
        sender === 'user'
          ? 'chat-message-user'
          : 'chat-message-robot'
      }
    >
      {sender === 'robot' && (
        <img className="chat-message-profile" src={robot_Pic} alt="robo Image" />
      )}

      <div className="chat-message-text">
        {sender === 'robot' ? (
          <ReactMarkdown remarkPlugins={[remarkGfm]}>
            {message}
          </ReactMarkdown>
        ) : (
          message
        )}
      </div>

      {sender === 'user' && (
        <img className="chat-message-profile" src={user_Pic} alt="user Image" />
      )}
    </div>
  )
}
