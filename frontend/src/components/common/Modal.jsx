import { createPortal } from "react-dom";
import Icon from "./Icon";

export default function Modal({ open, title, onClose, children, wide = false }) {
  if (!open) return null;
  // Portal to <body> so no ancestor (e.g. the blurred sticky header) can clip it.
  return createPortal(
    <div className="modal-backdrop" onClick={onClose}>
      <div
        className={wide ? "modal modal-wide" : "modal"}
        onClick={(event) => {
          event.stopPropagation();
        }}
      >
        <div className="modal-header">
          <h3>{title}</h3>
          <button type="button" className="icon-btn" onClick={onClose} aria-label="Close">
            <Icon name="close" size={16} strokeWidth={2} />
          </button>
        </div>
        <div className="modal-body">{children}</div>
      </div>
    </div>,
    document.body
  );
}
