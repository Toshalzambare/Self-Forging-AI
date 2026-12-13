import React, { useRef, useEffect, useState } from 'react';
import ConversationSidebar from '../components/conversation/ConversationSidebar.jsx';
import ChatMessage from '../components/conversation/ChatMessage.jsx';
import ChatInput from '../components/conversation/ChatInput.jsx';
import EmptyChatStarters from '../components/conversation/EmptyChatStarters.jsx';
import ForgeStateBanner from '../components/conversation/ForgeStateBanner.jsx';
import ConversationDropOverlay from '../components/conversation/ConversationDropOverlay.jsx';
import ConversationHeader from '../components/conversation/ConversationHeader.jsx';
import { useConversationAttachments } from '../components/conversation/useConversationAttachments.js';
import { usePanelFileDropPaste } from '../components/conversation/usePanelFileDropPaste.js';

const ConversationPage = ({
  selectedModel,
  conversationManager,
  responseConfig,
  onUpdateResponseConfig,
  onOpenModelModal,
  onToggleLogsDrawer,
  showToast,
}) => {
  const [inputText, setInputText] = useState('');
  const [highlightedMsgId, setHighlightedMsgId] = useState(null);
  const messagesEndRef = useRef(null);
  const scrollContainerRef = useRef(null);
  const isNearBottomRef = useRef(true);

  const {
    conversations,
    activeId,
    messages,
    isLoadingMessages,
    isSending,
    activeForgeState,
    backendStatus,
    isSidebarOpen,
    setIsSidebarOpen,
    selectConversation,
    createConversation,
    renameConversation,
    togglePin,
    deleteConversation,
    sendMessage,
  } = conversationManager;

  const {
    attachments,
    pendingAttachments,
    isUploading: isUploadingAttachment,
    uploadAttachment,
    removeAttachment,
    clearPendingAttachments,
  } = useConversationAttachments(activeId, showToast, createConversation);

  const { isDraggingFiles, dragHandlers } = usePanelFileDropPaste({
    onFilesAdded: uploadAttachment,
    disabled: isSending,
  });

  const handleScroll = () => {
    const el = scrollContainerRef.current;
    if (!el) return;
    const threshold = 120;
    const distanceFromBottom = el.scrollHeight - el.scrollTop - el.clientHeight;
    isNearBottomRef.current = distanceFromBottom <= threshold;
  };

  // Smart auto-scroll: smoothly scroll to bottom if user is already near bottom
  useEffect(() => {
    if (isNearBottomRef.current) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, activeForgeState]);

  const handleSend = () => {
    if ((!inputText.trim() && !pendingAttachments.length) || isSending || isUploadingAttachment) return;
    const text = inputText.trim() || 'Please analyze the attached document(s) and assist with the data.';
    const filesToSend = [...pendingAttachments];
    setInputText('');
    clearPendingAttachments(filesToSend.map((a) => a.id));
    isNearBottomRef.current = true;
    sendMessage(text, filesToSend);
  };

  const handleJumpToDocument = (att, msgId) => {
    if (msgId) {
      const el = document.getElementById(`msg-${msgId}`);
      if (el) {
        el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        setHighlightedMsgId(msgId);
        setTimeout(() => setHighlightedMsgId((cur) => (cur === msgId ? null : cur)), 2200);
        return;
      }
    }
    showToast?.('Pending Attachment', `${att.filename} is ready in the message composer.`);
  };

  const activeConv = conversations.find((c) => c.id === activeId);

  return (
    <div className="flex h-[100dvh] pt-16 overflow-hidden bg-slate-950 text-slate-100">
      {/* Collapsible Left Sidebar */}
      <ConversationSidebar
        isOpen={isSidebarOpen}
        onClose={() => setIsSidebarOpen(false)}
        conversations={conversations}
        activeId={activeId}
        onSelectConversation={selectConversation}
        onNewChat={() => createConversation('New Conversation')}
        onRenameConversation={renameConversation}
        onTogglePin={togglePin}
        onDeleteConversation={deleteConversation}
      />

      {/* Main Conversation Stream (supports full-panel drag-and-drop & clipboard file paste) */}
      <main {...dragHandlers} className="flex-1 flex flex-col min-w-0 h-full relative">
        <ConversationDropOverlay visible={isDraggingFiles} />
        <ConversationHeader
          isSidebarOpen={isSidebarOpen}
          onToggleSidebar={() => setIsSidebarOpen((prev) => !prev)}
          title={activeConv ? activeConv.title : 'New Chat'}
          backendStatus={backendStatus}
          selectedModel={selectedModel}
          onOpenModelModal={onOpenModelModal}
          responseConfig={responseConfig}
          onUpdateResponseConfig={onUpdateResponseConfig}
          attachments={attachments}
          messages={messages}
          onJumpToDocument={handleJumpToDocument}
          activeId={activeId}
          onToggleLogsDrawer={onToggleLogsDrawer}
          showToast={showToast}
        />

        {/* Message Stream */}
        <div
          ref={scrollContainerRef}
          onScroll={handleScroll}
          className="flex-1 overflow-y-auto px-3 sm:px-6 md:px-8 py-6 custom-scrollbar"
        >
          <div className="max-w-4xl mx-auto w-full">
            {isLoadingMessages ? (
              <div className="flex flex-col items-center justify-center py-24 text-slate-500 space-y-3">
                <span className="material-symbols-outlined text-[32px] animate-spin text-indigo-400">sync</span>
                <span className="text-xs">Loading conversation history...</span>
              </div>
            ) : messages.length === 0 ? (
              <EmptyChatStarters onSelectPrompt={(p) => !isSending && sendMessage(p)} />
            ) : (
              <>
                {(() => {
                  let lastUserPrompt = '';
                  return messages.map((m) => {
                    const retryTarget = lastUserPrompt;
                    if (m.role === 'user') {
                      lastUserPrompt = m.content || m.text || '';
                    }
                    return (
                      <ChatMessage
                        key={m.id}
                        message={m}
                        attachments={attachments}
                        conversationId={activeId}
                        isHighlighted={highlightedMsgId === m.id}
                        onRetry={retryTarget && !isSending ? () => sendMessage(retryTarget) : undefined}
                      />
                    );
                  });
                })()}

                {/* Animated Forge Reasoning Banner */}
                {activeForgeState && <ForgeStateBanner state={activeForgeState} />}
              </>
            )}
            <div ref={messagesEndRef} className="h-4" />
          </div>
        </div>

        {/* Floating Input Area */}
        <div className="p-3 sm:p-4 pb-[max(0.75rem,env(safe-area-inset-bottom))] bg-gradient-to-t from-slate-950 via-slate-950/95 to-transparent shrink-0">
          <div className="max-w-4xl mx-auto w-full">
            <ChatInput
              value={inputText}
              onChange={setInputText}
              onSend={handleSend}
              isLoading={isSending}
              placeholder={
                backendStatus === 'offline'
                  ? 'Backend offline — ensure backend server is running'
                  : 'Ask anything or describe a capability to autonomously forge...'
              }
              attachments={pendingAttachments}
              onUploadFile={uploadAttachment}
              onRemoveAttachment={removeAttachment}
              isUploading={isUploadingAttachment}
            />
          </div>
        </div>
      </main>
    </div>
  );
};

export default ConversationPage;
