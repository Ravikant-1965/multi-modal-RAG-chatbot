import './DeleteChatModal.css'

export function DeleteChatModal({ chat, onConfirm, onCancel }) {
  if (!chat) return null

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <div className="delete-modal" onClick={(e) => e.stopPropagation()}>
        <h3 className="delete-modal-title">Delete chat?</h3>
        <p className="delete-modal-text">
          Are you sure you want to delete <strong>&ldquo;{chat.title}&rdquo;</strong>?
        </p>
        <div className="delete-modal-actions">
          <button type="button" className="modal-btn-no" onClick={onCancel}>
            No
          </button>
          <button type="button" className="modal-btn-yes" onClick={onConfirm}>
            Yes
          </button>
        </div>
      </div>
    </div>
  )
}
