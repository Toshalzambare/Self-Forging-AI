import React from 'react';
import { useNavigate } from 'react-router-dom';
import ConversationDocsPopover from './ConversationDocsPopover.jsx';
import ResponseDepthPopover from './ResponseDepthPopover.jsx';

const ConversationHeader = ({
  isSidebarOpen,
  onToggleSidebar,
  title,
  backendStatus,
  selectedModel,
  onOpenModelModal,
  responseConfig,
  onUpdateResponseConfig,
  attachments,
  messages,
  onJumpToDocument,
  activeId,
  onToggleLogsDrawer,
  showToast,
}) => {
  const navigate = useNavigate();

  return (
    <header className="h-12 border-b border-slate-800/80 bg-slate-950/70 backdrop-blur-md px-3 sm:px-4 flex items-center justify-between shrink-0 z-10">
      <div className="flex items-center space-x-2 sm:space-x-3 min-w-0">
        <button
          type="button"
          onClick={onToggleSidebar}
          className="p-1.5 text-slate-400 hover:text-slate-100 hover:bg-slate-800/80 rounded-lg transition"
          title={isSidebarOpen ? 'Close sidebar' : 'Open sidebar'}
        >
          <span className="material-symbols-outlined text-[20px]">
            {isSidebarOpen ? 'left_panel_close' : 'left_panel_open'}
          </span>
        </button>

        <span className="text-xs sm:text-sm font-semibold text-slate-200 truncate max-w-[150px] sm:max-w-xs">
          {title || 'New Chat'}
        </span>

        <div
          className={`hidden sm:inline-flex items-center space-x-1.5 px-2 py-0.5 rounded-full text-[10px] font-medium border ${
            backendStatus === 'online'
              ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-400'
              : backendStatus === 'offline'
              ? 'bg-rose-500/10 border-rose-500/30 text-rose-400'
              : 'bg-slate-800 border-slate-700 text-slate-400'
          }`}
        >
          <span
            className={`w-1.5 h-1.5 rounded-full ${
              backendStatus === 'online'
                ? 'bg-emerald-400 animate-pulse'
                : backendStatus === 'offline'
                ? 'bg-rose-400'
                : 'bg-slate-400 animate-pulse'
            }`}
          />
          <span>{backendStatus === 'online' ? 'Online' : backendStatus === 'offline' ? 'Offline' : 'Checking'}</span>
        </div>
      </div>

      <div className="flex items-center space-x-1 sm:space-x-2">
        <button
          type="button"
          onClick={onOpenModelModal}
          className="flex items-center space-x-1.5 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 text-xs text-slate-300 border border-slate-800 transition"
          title="Select LLM model"
        >
          <span className="material-symbols-outlined text-[15px] text-indigo-400">tune</span>
          <span className="truncate max-w-[100px] sm:max-w-[150px] font-mono">{selectedModel || 'Select Model'}</span>
        </button>

        <ConversationDocsPopover
          attachments={attachments}
          messages={messages}
          onJumpToMessage={onJumpToDocument}
        />

        <ResponseDepthPopover
          responseConfig={responseConfig}
          onUpdateResponseConfig={onUpdateResponseConfig}
          showToast={showToast}
        />

        {activeId && (
          <button
            type="button"
            onClick={() => navigate(`/activity-logs?session_id=${encodeURIComponent(activeId)}`)}
            className="hidden sm:flex items-center space-x-1 px-2.5 py-1 text-xs text-slate-300 hover:text-slate-100 hover:bg-slate-800 rounded-lg transition border border-slate-800"
            title="View audit logs for this conversation"
          >
            <span className="material-symbols-outlined text-[16px] text-primary">description</span>
            <span>Session Logs</span>
          </button>
        )}

        <button
          type="button"
          onClick={onToggleLogsDrawer}
          className="p-1.5 text-slate-400 hover:text-slate-100 hover:bg-slate-800 rounded-lg transition"
          title="Toggle live agent activity stream"
        >
          <span className="material-symbols-outlined text-[20px]">browse_activity</span>
        </button>
      </div>
    </header>
  );
};

export default ConversationHeader;
