import React, { useState, useRef, useEffect } from 'react';

function pickDocIcon(filename = '') {
  const lower = filename.toLowerCase();
  if (lower.endsWith('.pdf')) return 'picture_as_pdf';
  if (/\.(xlsx?|csv|ods|tsv)$/.test(lower)) return 'table_chart';
  if (/\.(pptx?|odp)$/.test(lower)) return 'slideshow';
  if (/\.(json|ya?ml|xml)$/.test(lower)) return 'data_object';
  return 'description';
}

function formatSize(bytes) {
  if (!bytes) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function findUploadMessageId(att, messages) {
  for (const m of messages || []) {
    if (m.role !== 'user') continue;
    const list = m.attachments || m.forge_data?.attachments || [];
    if (list.some((x) => (att.id && x.id === att.id) || (att.filename && x.filename === att.filename))) {
      return m.id;
    }
  }
  // Fallback: match assistant message if uploaded via older message format
  for (const m of messages || []) {
    const list = m.attachments || m.forge_data?.attachments || [];
    if (list.some((x) => (att.id && x.id === att.id) || (att.filename && x.filename === att.filename))) {
      return m.id;
    }
  }
  return null;
}

const ConversationDocsPopover = ({ attachments = [], messages = [], onJumpToMessage }) => {
  const [open, setOpen] = useState(false);
  const rootRef = useRef(null);

  useEffect(() => {
    if (!open) return undefined;
    const onOutside = (e) => {
      if (rootRef.current && !rootRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onOutside);
    return () => document.removeEventListener('mousedown', onOutside);
  }, [open]);

  return (
    <div ref={rootRef} className="relative">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={`flex items-center space-x-1.5 px-2.5 py-1 rounded-lg text-xs border transition ${
          open
            ? 'bg-indigo-600/20 border-indigo-500/50 text-indigo-300'
            : 'bg-slate-900 hover:bg-slate-800 text-slate-300 border-slate-800'
        }`}
        title="View documents uploaded in this conversation"
      >
        <span className="material-symbols-outlined text-[15px] text-indigo-400">folder_open</span>
        <span className="hidden sm:inline">Docs</span>
        {attachments.length > 0 && (
          <span className="px-1.5 py-0.2 rounded-full bg-indigo-500/25 text-indigo-300 text-[10px] font-mono font-semibold">
            {attachments.length}
          </span>
        )}
      </button>

      {open && (
        <div className="absolute right-0 mt-2 w-72 sm:w-80 rounded-2xl bg-slate-950/95 backdrop-blur-xl border border-slate-800 shadow-2xl z-50 overflow-hidden animate-fadeIn">
          <div className="px-3.5 py-2.5 border-b border-slate-800 flex items-center justify-between bg-slate-900/60">
            <span className="text-xs font-semibold text-slate-200">
              Conversation Documents ({attachments.length})
            </span>
            <button
              type="button"
              onClick={() => setOpen(false)}
              className="text-slate-400 hover:text-slate-200 p-0.5 rounded"
            >
              <span className="material-symbols-outlined text-[16px]">close</span>
            </button>
          </div>

          <div className="max-h-72 overflow-y-auto p-2 space-y-1.5 custom-scrollbar">
            {attachments.length === 0 ? (
              <div className="py-6 text-center text-xs text-slate-500 space-y-1">
                <span className="material-symbols-outlined text-[24px] text-slate-600">upload_file</span>
                <p>No documents uploaded in this chat yet.</p>
              </div>
            ) : (
              attachments.map((att, idx) => {
                const msgId = findUploadMessageId(att, messages);
                return (
                  <button
                    key={att.id || `${att.filename}-${idx}`}
                    type="button"
                    onClick={() => {
                      setOpen(false);
                      onJumpToMessage?.(att, msgId);
                    }}
                    className="w-full text-left p-2.5 rounded-xl bg-slate-900/60 hover:bg-slate-800/80 border border-slate-800/80 hover:border-indigo-500/40 transition flex items-center justify-between gap-2.5 group"
                  >
                    <div className="flex items-center space-x-2.5 min-w-0">
                      <div className="w-8 h-8 rounded-lg bg-indigo-500/15 text-indigo-300 border border-indigo-500/20 flex items-center justify-center shrink-0">
                        <span className="material-symbols-outlined text-[17px]">{pickDocIcon(att.filename)}</span>
                      </div>
                      <div className="min-w-0">
                        <p className="text-xs font-medium text-slate-100 truncate">{att.filename}</p>
                        <p className="text-[10px] font-mono text-slate-400">
                          {formatSize(att.size_bytes)} • {msgId ? 'Jump to upload message' : 'Pending in composer'}
                        </p>
                      </div>
                    </div>
                    <span className="material-symbols-outlined text-[16px] text-slate-500 group-hover:text-indigo-400 shrink-0">
                      arrow_forward
                    </span>
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
};

export default ConversationDocsPopover;
